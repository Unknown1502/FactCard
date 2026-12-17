"""Shared workflow helpers: audit trail, stage tracking, time metrics, state transitions."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.enums import STAGE_ORDER, RunStatus, StageName, StageStatus
from app.db.models import AuditEvent, PipelineStage, ResearchProject, TimeMetric
from app.db.session import utcnow

# Allowed state-machine transitions (docs/ARCHITECTURE.md). Anything else raises.
TRANSITIONS: dict[str, set[str]] = {
    RunStatus.CREATED: {RunStatus.COLLECTING, RunStatus.FAILED},
    RunStatus.COLLECTING: {RunStatus.COLLECTION_PARTIAL, RunStatus.EVIDENCE_READY, RunStatus.FAILED},
    RunStatus.COLLECTION_PARTIAL: {RunStatus.EVIDENCE_READY, RunStatus.FAILED},
    RunStatus.EVIDENCE_READY: {RunStatus.ANALYZING, RunStatus.FAILED},
    RunStatus.ANALYZING: {RunStatus.VALIDATING, RunStatus.FAILED},
    RunStatus.VALIDATING: {RunStatus.ANALYZING, RunStatus.REVIEW_REQUIRED, RunStatus.FAILED},
    RunStatus.REVIEW_REQUIRED: {RunStatus.CHALLENGE_PENDING, RunStatus.APPROVED, RunStatus.REJECTED},
    RunStatus.CHALLENGE_PENDING: {RunStatus.ANALYZING, RunStatus.FAILED},
    RunStatus.APPROVED: {RunStatus.REVIEW_REQUIRED, RunStatus.CHALLENGE_PENDING},
    RunStatus.REJECTED: {RunStatus.CHALLENGE_PENDING, RunStatus.COLLECTING},
    RunStatus.FAILED: {RunStatus.COLLECTING, RunStatus.CHALLENGE_PENDING, RunStatus.ANALYZING},
}


class InvalidTransition(Exception):
    pass


def transition(run: ResearchProject, new: RunStatus) -> None:
    cur = RunStatus(run.status)
    if new != cur and new not in TRANSITIONS.get(cur, set()):
        raise InvalidTransition(f"Cannot move research from {cur.value} to {new.value}.")
    run.status = new.value
    run.updated_at = utcnow()


def record(db: Session, run_id: str, event_type: str, payload: dict | None = None, *, revision: int = 0, actor: str = "SYSTEM") -> AuditEvent:
    ev = AuditEvent(run_id=run_id, revision=revision, event_type=event_type, actor=actor, payload_json=payload or {})
    db.add(ev)
    return ev


def init_stages(db: Session, run_id: str, revision: int, skipped: dict[StageName, str] | None = None) -> None:
    skipped = skipped or {}
    existing = {s.stage for s in db.scalars(select(PipelineStage).where(PipelineStage.run_id == run_id, PipelineStage.revision == revision))}
    for st in STAGE_ORDER:
        if st.value in existing:
            continue
        if st in skipped:
            db.add(PipelineStage(run_id=run_id, revision=revision, stage=st.value, status=StageStatus.SKIPPED.value, detail=skipped[st]))
        else:
            db.add(PipelineStage(run_id=run_id, revision=revision, stage=st.value, status=StageStatus.PENDING.value))
    db.flush()


def _stage(db: Session, run_id: str, revision: int, stage: StageName) -> PipelineStage:
    row = db.scalar(select(PipelineStage).where(PipelineStage.run_id == run_id, PipelineStage.revision == revision, PipelineStage.stage == stage.value))
    if row is None:
        row = PipelineStage(run_id=run_id, revision=revision, stage=stage.value)
        db.add(row)
    return row


def stage_start(db: Session, run_id: str, revision: int, stage: StageName, detail: str | None = None) -> None:
    row = _stage(db, run_id, revision, stage)
    row.status, row.started_at, row.completed_at, row.error, row.detail = StageStatus.RUNNING.value, utcnow(), None, None, detail
    db.commit()


def stage_done(db: Session, run_id: str, revision: int, stage: StageName, detail: str | None = None, *, partial: bool = False) -> None:
    row = _stage(db, run_id, revision, stage)
    row.status, row.completed_at = (StageStatus.PARTIAL if partial else StageStatus.COMPLETED).value, utcnow()
    if detail is not None:
        row.detail = detail
    db.commit()


def stage_fail(db: Session, run_id: str, revision: int, stage: StageName, error: str) -> None:
    row = _stage(db, run_id, revision, stage)
    row.status, row.completed_at, row.error = StageStatus.FAILED.value, utcnow(), error[:1000]
    db.commit()


def add_time_metric(db: Session, run_id: str, revision: int, kind: str, started: datetime, completed: datetime, note: str | None = None) -> None:
    db.add(TimeMetric(run_id=run_id, revision=revision, kind=kind, started_at=started, completed_at=completed,
                      duration_seconds=max(0.0, (completed - started).total_seconds()), note=note))
