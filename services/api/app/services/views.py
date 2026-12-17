"""Read models (serialisation) for the API."""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.enums import STAGE_ORDER
from app.db.models import (AgentRun, ApprovalRecord, AuditEvent, Battlecard, Competitor, ConflictRecord, EvidenceItem, ExtractedClaim,
                           FounderChallenge, PipelineStage, ResearchProject, SourceChunk, SourceDocument)
from app.workflows.pipeline import is_stale
from app.core.config import Settings


def source_dict(src: SourceDocument, settings: Settings | None = None, include_text: bool = False) -> dict:
    d = {"id": src.id, "competitor_id": src.competitor_id, "submitted_url": src.submitted_url, "final_url": src.final_url,
         "page_title": src.page_title, "source_type": src.source_type, "origin": src.origin,
         "origin_label": {"LIVE_FETCH": "Live fetch", "MANUAL_PASTE": "Pasted by founder (not fetched)", "UPLOAD": "Uploaded by founder (not fetched)",
                          "SNAPSHOT": "Captured snapshot (not a live fetch)"}.get(src.origin, src.origin),
         "collected_at": src.collected_at, "published_at": src.published_at, "published_at_source": src.published_at_source,
         "http_status": src.http_status, "content_hash": src.content_hash, "fetch_status": src.fetch_status,
         "failure_category": src.failure_category, "failure_reason": src.failure_reason, "robots_status": src.robots_status,
         "text_length": len(src.extracted_text or ""), "extractor": src.extractor, "duplicate_of_source_id": src.duplicate_of_source_id,
         "injection_flags": src.injection_flags_json or [], "snapshot_note": src.snapshot_note,
         "snapshot_original_collected_at": src.snapshot_original_collected_at, "fetch_duration_ms": src.fetch_duration_ms,
         "stale": bool(settings and is_stale(src, settings)),
         "manual_fallback_available": src.fetch_status in ("FAILED", "PARTIAL")}
    if include_text:
        d["extracted_text"] = src.extracted_text
    return d


def evidence_cards(db: Session, run_id: str, settings: Settings, *, revision: int | None = None, include_quarantined: bool = True) -> list[dict]:
    claims = list(db.scalars(select(ExtractedClaim).where(ExtractedClaim.run_id == run_id).order_by(ExtractedClaim.ordinal, ExtractedClaim.created_at, ExtractedClaim.id)))
    srcs = {s.id: s for s in db.scalars(select(SourceDocument).where(SourceDocument.run_id == run_id))}
    evs = {e.id: e for e in db.scalars(select(EvidenceItem).where(EvidenceItem.run_id == run_id))}
    comps = {c.id: c.name for c in db.scalars(select(Competitor).where(Competitor.run_id == run_id))}
    run = db.get(ResearchProject, run_id)
    card = db.scalar(select(Battlecard).where(Battlecard.run_id == run_id, Battlecard.revision == (revision or run.current_revision)))
    labels = (card.analysis_json or {}).get("claim_labels", {}) if card else {}
    cards = []
    for i, c in enumerate(claims, 1):
        if not include_quarantined and c.validation_status != "VALID":
            continue
        ev, s = evs.get(c.evidence_item_id or ""), srcs.get(c.source_id or "")
        audited = labels.get(c.id)
        cards.append({
            "id": c.id, "ref": f"E{i}", "competitor_id": c.competitor_id, "competitor_name": comps.get(c.competitor_id or "", None),
            "claim_text": c.claim_text, "claim_category": c.claim_category, "epistemic_status": c.epistemic_status,
            "agent_epistemic_status": c.agent_epistemic_status, "audited_label": audited["label"] if audited else None,
            "audited_reason": audited["reason"] if audited else None,
            "quote": ev.quote if ev else None, "submitted_quote": c.submitted_quote if not ev else None,
            "char_start": ev.char_start if ev else None, "char_end": ev.char_end if ev else None,
            "interpretation": c.interpretation, "confidence_label": c.confidence_label, "confidence_rationale": c.confidence_rationale,
            "validation_status": c.validation_status, "validation_reason": c.validation_reason,
            "review_status": c.review_status, "review_note": c.review_note, "duplicate_of_claim_id": c.duplicate_of_claim_id,
            "source_stale": c.source_stale, "revision_created": c.revision_created,
            "source": source_dict(s, settings) if s else None,
            "duplicate_evidence": bool(ev and ev.duplicate_of_id)})
    return cards


def conflicts_view(db: Session, run_id: str, revision: int, settings: Settings) -> list[dict]:
    rows = list(db.scalars(select(ConflictRecord).where(ConflictRecord.run_id == run_id, ConflictRecord.revision == revision).order_by(ConflictRecord.created_at)))
    cards = {c["id"]: c for c in evidence_cards(db, run_id, settings)}
    return [{"id": r.id, "title": r.title, "claims": [cards[i] for i in r.claim_ids_json if i in cards], "why_they_conflict": r.why_they_conflict,
             "what_can_be_concluded": r.what_can_be_concluded, "what_remains_unknown": r.what_remains_unknown,
             "validation_status": r.validation_status, "validation_reason": r.validation_reason, "resolution_status": r.resolution_status}
            for r in rows]


def stages_view(db: Session, run_id: str, revision: int) -> list[dict]:
    rows = {r.stage: r for r in db.scalars(select(PipelineStage).where(PipelineStage.run_id == run_id, PipelineStage.revision == revision))}
    out = []
    for st in STAGE_ORDER:
        r = rows.get(st.value)
        dur = (r.completed_at - r.started_at).total_seconds() if r and r.started_at and r.completed_at else None
        out.append({"stage": st.value, "status": r.status if r else "PENDING", "started_at": r.started_at if r else None,
                    "completed_at": r.completed_at if r else None, "duration_seconds": dur, "detail": r.detail if r else None, "error": r.error if r else None})
    return out


def run_detail(db: Session, run: ResearchProject, settings: Settings, active_job: bool = False) -> dict:
    comps = list(db.scalars(select(Competitor).where(Competitor.run_id == run.id).order_by(Competitor.created_at)))
    srcs = list(db.scalars(select(SourceDocument).where(SourceDocument.run_id == run.id)))
    pending_ch = db.scalar(select(func.count(FounderChallenge.id)).where(FounderChallenge.run_id == run.id, FounderChallenge.status == "PENDING"))
    claims_total = db.scalar(select(func.count(ExtractedClaim.id)).where(ExtractedClaim.run_id == run.id)) or 0
    claims_valid = db.scalar(select(func.count(ExtractedClaim.id)).where(ExtractedClaim.run_id == run.id, ExtractedClaim.validation_status == "VALID")) or 0
    claims_quar = claims_total - claims_valid
    accepted = db.scalar(select(func.count(ExtractedClaim.id)).where(ExtractedClaim.run_id == run.id, ExtractedClaim.review_status == "ACCEPTED")) or 0
    appr = db.scalar(select(ApprovalRecord).where(ApprovalRecord.run_id == run.id, ApprovalRecord.decision == "APPROVED",
                                                  ApprovalRecord.revision == run.current_revision, ApprovalRecord.invalidated_at.is_(None)))
    has_card = db.scalar(select(Battlecard.id).where(Battlecard.run_id == run.id, Battlecard.revision == run.current_revision)) is not None
    return {
        "id": run.id, "status": run.status, "mode": run.mode, "snapshot_id": run.snapshot_id, "created_at": run.created_at, "updated_at": run.updated_at,
        "product_name": run.product_name, "product_description": run.product_description, "target_customer": run.target_customer,
        "positioning_hypothesis": run.positioning_hypothesis, "scope": run.scope_json, "current_revision": run.current_revision,
        "analysis_stale": run.analysis_stale, "failure_reason": run.failure_reason, "job_running": active_job,
        "inference_mode": run.inference_mode, "replay": replay_view(run), "coverage_status": run.coverage_status, "coverage": run.coverage_json,
        "retrying": run.retry_state_json,
        "competitors": [{"id": c.id, "name": c.name} for c in comps],
        "sources": [source_dict(s, settings) for s in srcs],
        "stages": stages_view(db, run.id, max(run.current_revision, 1)),
        "counts": {"sources": len(srcs), "sources_usable": sum(1 for s in srcs if s.fetch_status in ("SUCCESS", "PARTIAL") and s.extracted_text),
                   "sources_failed": sum(1 for s in srcs if s.fetch_status == "FAILED"), "claims": claims_total, "claims_valid": claims_valid,
                   "claims_quarantined": claims_quar, "claims_accepted": accepted, "pending_challenges": pending_ch or 0},
        "has_battlecard": has_card,
        "approval": {"approved": appr is not None, "approved_at": appr.created_at if appr else None, "revision": appr.revision if appr else None,
                     "note": appr.note if appr else None, "approver": appr.approver_label if appr else None},
        "export_unlocked": bool(appr and run.status == "APPROVED" and not run.analysis_stale),
        "baseline": {"seconds": run.manual_baseline_seconds, "kind": run.baseline_kind},
        "review_active_seconds": run.review_active_seconds,
    }


def replay_view(run: ResearchProject) -> dict | None:
    if run.inference_mode != "REPLAY":
        return None
    m = run.replay_json or {}
    o = m.get("origin", {})
    return {"replay_id": run.replay_id, "title": m.get("title"), "origin_kind": o.get("kind"), "input_recorded": o.get("input_recorded"),
            "recorded_at": o.get("recorded_at"), "model": (m.get("recorded_with") or {}).get("model"), "recorded_run_partial": m.get("partial"),
            "calls": m.get("calls"), "consumed_calls": m.get("consumed_calls", []), "unused_calls": m.get("unused_calls", []),
            "synthetic": o.get("kind") == "SYNTHETIC_SCRIPTED",
            "statement": ("SYNTHETIC EXAMPLE: scripted responses on invented pages, replayed for a demonstration. No model ran and this is not real research."
                          if o.get("kind") == "SYNTHETIC_SCRIPTED" else
                          "The model output in this project was recorded earlier and replayed. No model ran for this project.")}


def run_summary(db: Session, run: ResearchProject) -> dict:
    comps = [c.name for c in db.scalars(select(Competitor).where(Competitor.run_id == run.id))]
    return {"id": run.id, "product_name": run.product_name, "status": run.status, "mode": run.mode, "created_at": run.created_at,
            "updated_at": run.updated_at, "current_revision": run.current_revision, "competitor_names": comps,
            "inference_mode": run.inference_mode, "coverage_status": run.coverage_status,
            "synthetic_replay": run.inference_mode == "REPLAY" and ((run.replay_json or {}).get("origin") or {}).get("kind") == "SYNTHETIC_SCRIPTED",
            "source_count": db.scalar(select(func.count(SourceDocument.id)).where(SourceDocument.run_id == run.id)) or 0,
            "claim_count": db.scalar(select(func.count(ExtractedClaim.id)).where(ExtractedClaim.run_id == run.id, ExtractedClaim.validation_status == "VALID")) or 0,
            "approved": run.status == "APPROVED"}


def battlecard_view(card: Battlecard) -> dict:
    return {"id": card.id, "revision": card.revision, "created_at": card.created_at, "trigger": card.trigger, "challenge_id": card.challenge_id,
            "content": card.content_json, "analysis": card.analysis_json, "validation_report": card.validation_report_json, "content_hash": card.content_hash}


_PRIMARY = {"competitor_overview": "statement", "pricing_and_feature_restrictions": "restriction", "competitor_weaknesses": "observation",
            "where_we_can_differentiate": "recommendation", "where_competitor_may_be_stronger": "observation",
            "positioning_opportunities": "statement", "objections": "objection", "do_not_claim": "warning"}


def diff_battlecards(old: dict, new: dict) -> dict:
    sections = {}
    for sec, key in _PRIMARY.items():
        a = {i[key] for i in old.get(sec, [])}
        b = {i[key] for i in new.get(sec, [])}
        sections[sec] = {"added": sorted(b - a), "removed": sorted(a - b), "unchanged": len(a & b)}
    for sec in ("discovery_questions", "unresolved_questions"):
        a, b = set(old.get(sec, [])), set(new.get(sec, []))
        sections[sec] = {"added": sorted(b - a), "removed": sorted(a - b), "unchanged": len(a & b)}
    return {"executive_summary_changed": old.get("executive_summary") != new.get("executive_summary"),
            "old_executive_summary": old.get("executive_summary"), "new_executive_summary": new.get("executive_summary"),
            "sections": sections, "changed": any(v["added"] or v["removed"] for v in sections.values()) or old.get("executive_summary") != new.get("executive_summary")}


def history_view(db: Session, run: ResearchProject) -> dict:
    events = list(db.scalars(select(AuditEvent).where(AuditEvent.run_id == run.id).order_by(AuditEvent.created_at, AuditEvent.id)))
    cards = list(db.scalars(select(Battlecard).where(Battlecard.run_id == run.id).order_by(Battlecard.revision)))
    challenges = list(db.scalars(select(FounderChallenge).where(FounderChallenge.run_id == run.id).order_by(FounderChallenge.created_at)))
    approvals = list(db.scalars(select(ApprovalRecord).where(ApprovalRecord.run_id == run.id).order_by(ApprovalRecord.created_at)))
    return {
        "events": [{"id": e.id, "type": e.event_type, "actor": e.actor, "revision": e.revision, "payload": e.payload_json, "created_at": e.created_at} for e in events],
        "revisions": [{"revision": c.revision, "created_at": c.created_at, "trigger": c.trigger, "challenge_id": c.challenge_id, "content_hash": c.content_hash,
                       "executive_summary": c.content_json.get("executive_summary")} for c in cards],
        "challenges": [{"id": c.id, "kind": c.kind, "text": c.text, "claim_id": c.claim_id, "from_revision": c.from_revision, "to_revision": c.to_revision,
                        "status": c.status, "resolution_summary": c.resolution_summary, "created_at": c.created_at, "applied_at": c.applied_at} for c in challenges],
        "approvals": [{"id": a.id, "revision": a.revision, "decision": a.decision, "note": a.note, "created_at": a.created_at,
                       "valid": a.invalidated_at is None and a.decision == "APPROVED", "invalidated_at": a.invalidated_at, "invalidated_reason": a.invalidated_reason}
                      for a in approvals]}


def ai_usage(db: Session, run_id: str) -> dict:
    rows = list(db.scalars(select(AgentRun).where(AgentRun.run_id == run_id).order_by(AgentRun.started_at)))
    by_agent: dict[str, dict] = {}
    for r in rows:
        a = by_agent.setdefault(r.agent_name, {"calls": 0, "failed_calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "tokens_reported_calls": 0, "duration_ms": 0})
        a["calls"] += 1
        a["failed_calls"] += r.status != "SUCCESS"
        a["duration_ms"] += r.duration_ms or 0
        if r.token_source == "RUNTIME_REPORTED":
            a["prompt_tokens"] += r.prompt_tokens or 0
            a["completion_tokens"] += r.completion_tokens or 0
            a["tokens_reported_calls"] += 1
    return {"total_calls": len(rows), "replayed_calls": sum(1 for r in rows if r.replayed),
            "models": sorted({r.model_name for r in rows}), "by_agent": by_agent,
            "token_note": "Token counts are exactly what the local runtime reported for each call; calls without reported counts are excluded from totals.",
            "calls": [{"agent": r.agent_name, "label": r.batch_label, "revision": r.revision, "status": r.status, "attempts": r.attempts,
                       "duration_ms": r.duration_ms, "prompt_tokens": r.prompt_tokens, "completion_tokens": r.completion_tokens,
                       "token_source": r.token_source, "error_category": r.error_category, "replayed": r.replayed} for r in rows]}
