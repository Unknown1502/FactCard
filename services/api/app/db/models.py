"""Relational model. Timestamps are UTC; ids are UUID4 strings."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import JSON, Boolean, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base, UTCDateTime, utcnow


def new_id() -> str:
    return str(uuid.uuid4())


def _pk() -> Mapped[str]:
    return mapped_column(String(36), primary_key=True, default=new_id)


def _fk(table: str, nullable: bool = False, ondelete: str = "CASCADE") -> Mapped[str]:
    return mapped_column(String(36), ForeignKey(f"{table}.id", ondelete=ondelete), nullable=nullable, index=True)


class ResearchProject(Base):
    __tablename__ = "research_runs"
    id: Mapped[str] = _pk()
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)
    status: Mapped[str] = mapped_column(String(32), default="CREATED", index=True)
    mode: Mapped[str] = mapped_column(String(16), default="LIVE")
    product_name: Mapped[str] = mapped_column(String(200))
    product_description: Mapped[str] = mapped_column(Text)
    target_customer: Mapped[str] = mapped_column(Text)
    positioning_hypothesis: Mapped[str] = mapped_column(Text)
    scope_json: Mapped[list] = mapped_column(JSON, default=list)
    snapshot_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    # how the *model output* was produced: LIVE (a model ran for this project) or REPLAY (recorded output re-fed through the pipeline)
    inference_mode: Mapped[str] = mapped_column(String(8), default="LIVE", server_default="LIVE")
    replay_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    replay_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)  # fixture identity/origin + unused-call report
    # how much of the evidence the analysis actually covered: COMPLETE | PARTIAL (null until extraction has finished)
    coverage_status: Mapped[str | None] = mapped_column(String(10), nullable=True)
    coverage_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    retry_state_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)  # set only while a model call is backing off
    current_revision: Mapped[int] = mapped_column(Integer, default=0)
    analysis_stale: Mapped[bool] = mapped_column(Boolean, default=False)
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    # --- time measurement ---
    manual_baseline_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    baseline_kind: Mapped[str | None] = mapped_column(String(16), nullable=True)
    baseline_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    assisted_started_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    assisted_completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    human_review_started_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    human_review_completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    review_active_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    last_heartbeat_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    approved_by_label: Mapped[str | None] = mapped_column(String(120), nullable=True)

    competitors: Mapped[list["Competitor"]] = relationship(back_populates="run", cascade="all, delete-orphan")


class Competitor(Base):
    __tablename__ = "competitors"
    id: Mapped[str] = _pk()
    run_id: Mapped[str] = _fk("research_runs")
    name: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    run: Mapped[ResearchProject] = relationship(back_populates="competitors")


class SourceDocument(Base):
    __tablename__ = "sources"
    id: Mapped[str] = _pk()
    run_id: Mapped[str] = _fk("research_runs")
    competitor_id: Mapped[str | None] = _fk("competitors", nullable=True, ondelete="SET NULL")
    submitted_url: Mapped[str | None] = mapped_column(String(2100), nullable=True)
    final_url: Mapped[str | None] = mapped_column(String(2100), nullable=True)
    page_title: Mapped[str | None] = mapped_column(String(500), nullable=True)
    source_type: Mapped[str] = mapped_column(String(16), default="OTHER")
    origin: Mapped[str] = mapped_column(String(16), default="LIVE_FETCH")
    collected_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    published_at_source: Mapped[str | None] = mapped_column(String(60), nullable=True)
    http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    extracted_text: Mapped[str] = mapped_column(Text, default="")
    extractor: Mapped[str | None] = mapped_column(String(30), nullable=True)
    fetch_status: Mapped[str] = mapped_column(String(12), default="PENDING")
    failure_category: Mapped[str | None] = mapped_column(String(40), nullable=True)
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    robots_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    injection_flags_json: Mapped[list] = mapped_column(JSON, default=list)
    duplicate_of_source_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    snapshot_original_collected_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    snapshot_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    fetch_duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)


class SourceChunk(Base):
    __tablename__ = "source_chunks"
    __table_args__ = (UniqueConstraint("source_id", "chunk_index"),)
    id: Mapped[str] = _pk()
    source_id: Mapped[str] = _fk("sources")
    run_id: Mapped[str] = _fk("research_runs")
    chunk_index: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    char_start: Mapped[int] = mapped_column(Integer)
    char_end: Mapped[int] = mapped_column(Integer)


class EvidenceItem(Base):
    """A verified, located excerpt of a stored source. Created only after quote validation."""
    __tablename__ = "evidence_items"
    __table_args__ = (UniqueConstraint("run_id", "source_id", "char_start", "char_end"),
                      Index("ix_evidence_quote_key", "run_id", "quote_key"))
    id: Mapped[str] = _pk()
    run_id: Mapped[str] = _fk("research_runs")
    source_id: Mapped[str] = _fk("sources")
    chunk_id: Mapped[str | None] = _fk("source_chunks", nullable=True, ondelete="SET NULL")
    quote: Mapped[str] = mapped_column(Text)  # slice of the stored source text (never the model's wording)
    char_start: Mapped[int] = mapped_column(Integer)
    char_end: Mapped[int] = mapped_column(Integer)
    quote_key: Mapped[str] = mapped_column(String(64))
    duplicate_of_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class ExtractedClaim(Base):
    __tablename__ = "claims"
    id: Mapped[str] = _pk()
    run_id: Mapped[str] = _fk("research_runs")
    revision_created: Mapped[int] = mapped_column(Integer, default=1)
    # creation order within the project. The clock is too coarse to order rows (Windows ticks ~15 ms), and uuids are random,
    # so alias numbering (C1..Cn) and evidence numbering (E#) would otherwise differ between otherwise identical runs.
    ordinal: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    competitor_id: Mapped[str | None] = _fk("competitors", nullable=True, ondelete="SET NULL")
    source_id: Mapped[str | None] = _fk("sources", nullable=True, ondelete="SET NULL")
    chunk_id: Mapped[str | None] = _fk("source_chunks", nullable=True, ondelete="SET NULL")
    evidence_item_id: Mapped[str | None] = _fk("evidence_items", nullable=True, ondelete="SET NULL")
    cited_source_ref: Mapped[str | None] = mapped_column(String(100), nullable=True)
    claim_text: Mapped[str] = mapped_column(Text)
    claim_category: Mapped[str] = mapped_column(String(20), default="OTHER")
    epistemic_status: Mapped[str] = mapped_column(String(30), default="SOURCE_STATED")
    agent_epistemic_status: Mapped[str] = mapped_column(String(30), default="SOURCE_STATED")
    submitted_quote: Mapped[str] = mapped_column(Text, default="")
    interpretation: Mapped[str] = mapped_column(Text, default="")
    confidence_label: Mapped[str] = mapped_column(String(8), default="LOW")
    confidence_rationale: Mapped[str] = mapped_column(Text, default="")
    validation_status: Mapped[str] = mapped_column(String(20), default="QUARANTINED", index=True)
    validation_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    review_status: Mapped[str] = mapped_column(String(20), default="PENDING")
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    duplicate_of_claim_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    source_stale: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class ConflictRecord(Base):
    __tablename__ = "conflicts"
    id: Mapped[str] = _pk()
    run_id: Mapped[str] = _fk("research_runs")
    revision: Mapped[int] = mapped_column(Integer, default=1)
    title: Mapped[str] = mapped_column(String(300))
    claim_ids_json: Mapped[list] = mapped_column(JSON, default=list)
    why_they_conflict: Mapped[str] = mapped_column(Text, default="")
    what_can_be_concluded: Mapped[str] = mapped_column(Text, default="")
    what_remains_unknown: Mapped[str] = mapped_column(Text, default="")
    validation_status: Mapped[str] = mapped_column(String(20), default="VALID")
    validation_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolution_status: Mapped[str] = mapped_column(String(30), default="UNRESOLVED")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class AgentRun(Base):
    __tablename__ = "agent_runs"
    id: Mapped[str] = _pk()
    run_id: Mapped[str] = _fk("research_runs")
    revision: Mapped[int] = mapped_column(Integer, default=1)
    agent_name: Mapped[str] = mapped_column(String(30))
    batch_label: Mapped[str | None] = mapped_column(String(100), nullable=True)
    model_name: Mapped[str] = mapped_column(String(100))
    provider: Mapped[str] = mapped_column(String(40), default="ollama_local")
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    prompt_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    completion_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    token_source: Mapped[str] = mapped_column(String(24), default="UNAVAILABLE")
    attempts: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(16), default="RUNNING")
    error_category: Mapped[str | None] = mapped_column(String(40), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    retries: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # transient-error retries inside this call
    recorded_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)  # original timestamp of a replayed call
    raw_output: Mapped[str | None] = mapped_column(Text, nullable=True)
    replayed: Mapped[bool] = mapped_column(Boolean, default=False)


class FounderChallenge(Base):
    __tablename__ = "challenges"
    id: Mapped[str] = _pk()
    run_id: Mapped[str] = _fk("research_runs")
    claim_id: Mapped[str | None] = _fk("claims", nullable=True, ondelete="SET NULL")
    kind: Mapped[str] = mapped_column(String(30), default="NATURAL_LANGUAGE")
    text: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    from_revision: Mapped[int] = mapped_column(Integer)
    to_revision: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(12), default="PENDING")
    resolution_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    applied_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class ApprovalRecord(Base):
    __tablename__ = "approvals"
    id: Mapped[str] = _pk()
    run_id: Mapped[str] = _fk("research_runs")
    revision: Mapped[int] = mapped_column(Integer)
    decision: Mapped[str] = mapped_column(String(10))
    note: Mapped[str] = mapped_column(Text, default="")
    approver_label: Mapped[str] = mapped_column(String(120), default="Founder")
    confirmations_json: Mapped[dict] = mapped_column(JSON, default=dict)
    battlecard_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    invalidated_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    invalidated_reason: Mapped[str | None] = mapped_column(Text, nullable=True)


class Battlecard(Base):
    __tablename__ = "battlecards"
    __table_args__ = (UniqueConstraint("run_id", "revision"),)
    id: Mapped[str] = _pk()
    run_id: Mapped[str] = _fk("research_runs")
    revision: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    trigger: Mapped[str] = mapped_column(String(20), default="INITIAL")
    challenge_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    content_json: Mapped[dict] = mapped_column(JSON, default=dict)
    analysis_json: Mapped[dict] = mapped_column(JSON, default=dict)
    validation_report_json: Mapped[dict] = mapped_column(JSON, default=dict)
    content_hash: Mapped[str] = mapped_column(String(64), default="")


class TimeMetric(Base):
    __tablename__ = "time_metrics"
    id: Mapped[str] = _pk()
    run_id: Mapped[str] = _fk("research_runs")
    revision: Mapped[int] = mapped_column(Integer, default=1)
    kind: Mapped[str] = mapped_column(String(24))  # COLLECTION | AGENT_PROCESSING | HUMAN_REVIEW
    started_at: Mapped[datetime] = mapped_column(UTCDateTime)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    duration_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    note: Mapped[str | None] = mapped_column(String(300), nullable=True)


class PipelineStage(Base):
    __tablename__ = "pipeline_stages"
    __table_args__ = (UniqueConstraint("run_id", "revision", "stage"),)
    id: Mapped[str] = _pk()
    run_id: Mapped[str] = _fk("research_runs")
    revision: Mapped[int] = mapped_column(Integer, default=1)
    stage: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(12), default="PENDING")
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)


class AuditEvent(Base):
    __tablename__ = "audit_events"
    id: Mapped[str] = _pk()
    run_id: Mapped[str] = _fk("research_runs")
    revision: Mapped[int] = mapped_column(Integer, default=0)
    event_type: Mapped[str] = mapped_column(String(40), index=True)
    actor: Mapped[str] = mapped_column(String(12), default="SYSTEM")
    payload_json: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class SchemaMigration(Base):
    __tablename__ = "schema_migrations"
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    applied_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    description: Mapped[str] = mapped_column(String(200), default="")
