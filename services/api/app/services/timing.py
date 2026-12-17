"""Time-saved measurement. Never fabricates a saving: no baseline => no number."""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import AgentRun, ResearchProject, TimeMetric


def _sum(db: Session, run_id: str, kind: str) -> float:
    return float(db.scalar(select(func.coalesce(func.sum(TimeMetric.duration_seconds), 0.0)).where(TimeMetric.run_id == run_id, TimeMetric.kind == kind)) or 0.0)


def time_report(db: Session, run: ResearchProject) -> dict:
    collection = _sum(db, run.id, "COLLECTION")
    agent = _sum(db, run.id, "AGENT_PROCESSING")
    review_active = float(run.review_active_seconds or 0.0)
    complete = run.approved_at is not None and run.human_review_started_at is not None
    assisted_total = collection + agent + review_active
    wall = None
    if run.assisted_started_at and run.assisted_completed_at:
        wall = (run.assisted_completed_at - run.assisted_started_at).total_seconds()
    review_wall = None
    if run.human_review_started_at and run.human_review_completed_at:
        review_wall = (run.human_review_completed_at - run.human_review_started_at).total_seconds()
    llm_ms = int(db.scalar(select(func.coalesce(func.sum(AgentRun.duration_ms), 0)).where(AgentRun.run_id == run.id)) or 0)

    baseline = run.manual_baseline_seconds
    saved = pct = None
    status, message = "NO_BASELINE", "Baseline not recorded"
    if baseline and not complete:
        status, message = "WORKFLOW_INCOMPLETE", "Saving can be calculated once the battlecard is reviewed and approved."
    elif baseline and complete:
        saved = baseline - assisted_total
        pct = round(saved / baseline * 100, 1)
        status = "CALCULATED"
        message = ("Estimated saving (baseline is the founder's estimate, not a timed manual run)." if run.baseline_kind == "ESTIMATED"
                   else "Measured saving (baseline was timed by the founder doing the same task manually).")
    replay = run.inference_mode == "REPLAY"
    if replay:
        # Replayed output costs no model time in this session, so any "saving" would be fabricated. Say so instead.
        saved = pct = None
        status = "REPLAY_NOT_MEASURED"
        message = ("This project replays recorded model output, so model processing time was not spent here and no time saving is calculated. "
                   "The recorded original durations are shown separately.")
    return {
        "inference_mode": run.inference_mode,
        "baseline": {"seconds": baseline, "kind": run.baseline_kind, "note": run.baseline_note,
                     "label": {"MEASURED": "Measured manual baseline", "ESTIMATED": "Estimated manual baseline (not timed)"}.get(run.baseline_kind or "", "Baseline not recorded")},
        "assisted": {"collection_seconds": round(collection, 1), "agent_processing_seconds": round(agent, 1),
                     "model_inference_seconds": round(llm_ms / 1000, 1), "human_review_active_seconds": round(review_active, 1),
                     "human_review_wall_clock_seconds": None if review_wall is None else round(review_wall, 1),
                     "total_seconds": round(assisted_total, 1), "workflow_wall_clock_seconds": None if wall is None else round(wall, 1),
                     "complete": complete,
                     "model_seconds_are_recorded_original": replay,
                     "notes": ["Total = collection + agent processing (includes re-analysis after challenges) + active human review.",
                               "Active review time counts only periods with the review screen open and recent activity; idle gaps are excluded.",
                               "Wall-clock time (including idle waiting) is shown separately and is not used in the saving."]},
        "saving": {"status": status, "message": message, "seconds": None if saved is None else round(saved, 1), "percent": pct,
                   "basis": run.baseline_kind if saved is not None else None},
        "timestamps": {"research_started": run.assisted_started_at, "review_started": run.human_review_started_at,
                       "approved": run.approved_at},
    }
