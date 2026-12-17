"""Research workflow: collection -> extraction -> claim extraction -> conflict audit -> verification -> synthesis.

Each stage persists its result and stage status in its own transaction, so a page refresh,
crash or retry never loses completed work. Model failures put the run in FAILED (retryable);
nothing is fabricated to fill the gap.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import timedelta
from typing import Callable

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.agents import auditor as auditor_agent
from app.agents import claim_extractor as extractor_agent
from app.agents import synthesizer as synth_agent
from app.agents.llm import LLMClient
from app.agents.replay import ReplayError, ReplayLLMClient, ReplayFixtureError, load_fixture
from app.agents.prompts import PROMPT_VERSION
from app.agents.runner import CallRecord
from app.connectors.extractor import decode_bytes, extract_html, extract_plain
from app.connectors.fetcher import SafeFetcher
from app.connectors.url_safety import Resolver, default_resolver
from app.core.config import Settings
from app.core.enums import RunStatus, StageName
from app.core.logging import get_logger
from app.core.paths import replay_path
from app.core.text import normalize_text, sha256_hex
from app.db.models import (AgentRun, Battlecard, Competitor, ConflictRecord, EvidenceItem, ExtractedClaim, FounderChallenge,
                           PipelineStage, ResearchProject, SourceChunk, SourceDocument)
from app.db.session import session_scope, utcnow
from app.services.evidence import chunk_text, quote_dedupe_key, scan_for_injection
from app.validation.audit import validate_audit
from app.validation.battlecard import validate_battlecard
from app.validation.claims import ClaimContext, ClaimInput, validate_claim
from app.validation.types import ChunkRecord, ClaimView, SourceRecord
from app.workflows import common

log = get_logger("pipeline")
USABLE_FETCH = ("SUCCESS", "PARTIAL")


@dataclass
class Deps:
    settings: Settings
    llm: Callable[[], LLMClient]
    fetcher: Callable[[], SafeFetcher]
    resolver: Resolver = default_resolver


def resolve_llm(deps: Deps, run_id: str, seek: str | None = None) -> LLMClient:
    """The model client for a project. REPLAY projects get a ReplayLLMClient built from their fixture and can never reach a model;
    LIVE projects get the configured client. There is no path from one to the other."""
    with session_scope() as db:
        run = db.get(ResearchProject, run_id)
        mode, snap, rid, sha = run.inference_mode, run.snapshot_id, run.replay_id, (run.replay_json or {}).get("content_sha256")
    if mode != "REPLAY":
        return deps.llm()
    fx = load_fixture(replay_path(deps.settings, snap or "", rid or ""))
    if fx.content_sha256 != sha:
        raise ReplayFixtureError("The replay fixture changed after this project was created. Create a new project to replay it.")
    client = ReplayLLMClient(fx)
    if seek:
        client.seek(seek)
    return client


def _watch_retries(llm: LLMClient, run_id: str) -> None:
    """Expose 'the model call is backing off and will retry' to the UI while it is happening (cleared when the call returns)."""
    if not hasattr(llm, "on_retry"):
        return

    def report(info: dict | None) -> None:
        try:
            with session_scope() as db:
                db.get(ResearchProject, run_id).retry_state_json = info
        except Exception:  # aqg: top-level boundary - retry visibility must never break inference
            log.warning("retry_state_not_saved", extra={"run_id": run_id})
    llm.on_retry = report  # type: ignore[attr-defined]


def _note_replay_usage(run_id: str, llm: LLMClient) -> None:
    if not getattr(llm, "is_replay", False):
        return
    with session_scope() as db:
        run = db.get(ResearchProject, run_id)
        meta = dict(run.replay_json or {})
        meta["consumed_calls"] = sorted(set(meta.get("consumed_calls", [])) | set(llm.consumed))
        meta["unused_calls"] = [{"seq": c.seq, "label": c.label} for c in llm.unused_calls]
        run.replay_json = meta


class PipelineError(Exception):
    def __init__(self, stage: StageName, message: str, category: str = "PIPELINE_ERROR"):
        super().__init__(message)
        self.stage, self.message, self.category = stage, message, category


# ---------------------------------------------------------------------------- helpers
def founder_context(run: ResearchProject) -> str:
    return extractor_agent.founder_block(run.product_name, run.product_description, run.target_customer, run.positioning_hypothesis)


def founder_text(run: ResearchProject, challenges: list[FounderChallenge]) -> str:
    """Everything the founder has said about THEIR OWN product (basis for verbatim founder_fact checks)."""
    parts = [run.product_name, run.product_description, run.target_customer, run.positioning_hypothesis]
    parts += [c.text for c in challenges if c.text]
    return "\n".join(parts)


def is_stale(src: SourceDocument, settings: Settings) -> bool:
    return bool(src.published_at and (utcnow() - src.published_at) > timedelta(days=settings.outdated_after_days))


def usable_sources(db: Session, run_id: str) -> list[SourceDocument]:
    q = select(SourceDocument).where(SourceDocument.run_id == run_id, SourceDocument.fetch_status.in_(USABLE_FETCH),
                                     SourceDocument.duplicate_of_source_id.is_(None), SourceDocument.extracted_text != "")
    return list(db.scalars(q.order_by(SourceDocument.collected_at, SourceDocument.submitted_url, SourceDocument.id)))


def _parse_dt(value: str | None):
    from datetime import datetime, timezone
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        return None


def _save_agent_run(db: Session, run_id: str, revision: int, rec: CallRecord, replayed: bool = False) -> None:
    now = utcnow()
    db.add(AgentRun(run_id=run_id, revision=revision, agent_name=rec.agent_name, batch_label=rec.label, model_name=rec.model,
                    provider=rec.provider, started_at=now - timedelta(milliseconds=rec.duration_ms), completed_at=now,
                    duration_ms=rec.duration_ms, prompt_tokens=rec.prompt_tokens, completion_tokens=rec.completion_tokens,
                    token_source=rec.token_source, attempts=rec.attempts, status=rec.status, error_category=rec.error_category,
                    error_message=rec.error_message, raw_output=(rec.raw_output or "")[:20000], replayed=replayed, retries=rec.retries,
                    recorded_at=_parse_dt(rec.recorded_at)))


def _usable_claims(db: Session, run_id: str) -> list[ExtractedClaim]:
    q = select(ExtractedClaim).where(ExtractedClaim.run_id == run_id, ExtractedClaim.validation_status == "VALID",
                                     ExtractedClaim.review_status.notin_(["EXCLUDED", "DUPLICATE", "CONTEXT_MISMATCH"]))
    return list(db.scalars(q.order_by(ExtractedClaim.ordinal, ExtractedClaim.created_at, ExtractedClaim.id)))


def _prompt_claims(db: Session, claims: list[ExtractedClaim], labels: dict[str, str] | None = None) -> tuple[list[auditor_agent.PromptClaim], dict[str, str]]:
    alias_to_id = {f"C{i}": c.id for i, c in enumerate(claims, 1)}
    id_to_alias = {v: k for k, v in alias_to_id.items()}
    src_ids = {c.source_id for c in claims if c.source_id}
    srcs = {s.id: s for s in db.scalars(select(SourceDocument).where(SourceDocument.id.in_(src_ids)))} if src_ids else {}
    comps = {c.id: c.name for c in db.scalars(select(Competitor))}
    out = []
    for c in claims:
        s = srcs.get(c.source_id)
        ev = db.get(EvidenceItem, c.evidence_item_id) if c.evidence_item_id else None
        out.append(auditor_agent.PromptClaim(
            alias=id_to_alias[c.id], claim_id=c.id, category=c.claim_category, status=(labels or {}).get(c.id, c.epistemic_status),
            competitor=comps.get(c.competitor_id or "", "competitor"), source_title=(s.page_title if s else None) or "untitled",
            source_type=s.source_type if s else "OTHER", retrieved=s.collected_at.date().isoformat() if s and s.collected_at else "unknown",
            published=s.published_at.date().isoformat() if s and s.published_at else None, stale=c.source_stale,
            claim_text=c.claim_text, quote=ev.quote if ev else c.submitted_quote, review_status=c.review_status))
    return out, alias_to_id


def _claim_views(db: Session, claims: list[ExtractedClaim]) -> dict[str, ClaimView]:
    views = {}
    for c in claims:
        ev = db.get(EvidenceItem, c.evidence_item_id) if c.evidence_item_id else None
        views[c.id] = ClaimView(c.id, c.competitor_id, c.epistemic_status, c.validation_status, c.review_status,
                                c.claim_text, ev.quote if ev else "", c.source_stale)
    return views


def _challenge_dicts(db: Session, run_id: str, id_to_alias: dict[str, str]) -> list[dict]:
    rows = db.scalars(select(FounderChallenge).where(FounderChallenge.run_id == run_id).order_by(FounderChallenge.created_at))
    return [{"kind": c.kind, "text": c.text, "claim_alias": id_to_alias.get(c.claim_id or "")} for c in rows if c.text or c.claim_id]


def canonical_hash(content: dict) -> str:
    return hashlib.sha256(json.dumps(content, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------- collection
def collect_sources(db: Session, run: ResearchProject, deps: Deps) -> tuple[int, int]:
    """Fetch every pending/failed LIVE_FETCH source. Returns (usable, failed)."""
    fetcher = deps.fetcher()
    todo = list(db.scalars(select(SourceDocument).where(SourceDocument.run_id == run.id, SourceDocument.origin == "LIVE_FETCH",
                                                        SourceDocument.fetch_status.in_(["PENDING", "FAILED"])).order_by(SourceDocument.id)))
    for src in todo:
        res = fetcher.fetch(src.submitted_url or "")
        src.fetch_duration_ms = res.fetched_at_monotonic_ms
        src.robots_status = res.robots
        src.http_status = res.status_code
        src.collected_at = utcnow()
        if not res.ok:
            src.fetch_status, src.failure_category, src.failure_reason = "FAILED", res.failure_category, res.failure_reason
            src.final_url = res.final_url
        else:
            text = decode_bytes(res.body, res.charset)
            page = extract_plain(text) if res.content_type == "text/plain" else extract_html(text, res.final_url)
            src.final_url, src.page_title, src.extractor = res.final_url, page.title, page.extractor
            src.published_at, src.published_at_source = page.published_at, page.published_source
            src.extracted_text = page.text
            src.content_hash = sha256_hex(page.text)
            src.injection_flags_json = scan_for_injection(page.text)
            if page.low_content:
                src.fetch_status, src.failure_category = "PARTIAL", "NO_READABLE_TEXT"
                src.failure_reason = ("Very little readable text was extracted (the page may need JavaScript, or be mostly images). "
                                      "Paste the page text manually to add it as evidence.")
            else:
                src.fetch_status, src.failure_category, src.failure_reason = "SUCCESS", None, None
        db.commit()
    all_src = list(db.scalars(select(SourceDocument).where(SourceDocument.run_id == run.id)))
    return (sum(1 for s in all_src if s.fetch_status in USABLE_FETCH and s.extracted_text),
            sum(1 for s in all_src if s.fetch_status == "FAILED"))


def build_evidence_base(db: Session, run: ResearchProject, settings: Settings) -> dict:
    """Chunk usable sources, mark duplicate sources, scan for injection text. Idempotent."""
    seen: dict[str, str] = {}
    sources = list(db.scalars(select(SourceDocument).where(SourceDocument.run_id == run.id, SourceDocument.fetch_status.in_(USABLE_FETCH))
                              .order_by(SourceDocument.collected_at, SourceDocument.submitted_url, SourceDocument.id)))
    dupes = 0
    for s in sources:
        if not s.extracted_text:
            continue
        key = s.content_hash or sha256_hex(s.extracted_text)
        if key in seen:
            s.duplicate_of_source_id = seen[key]
            dupes += 1
            continue
        seen[key] = s.id
        if not s.injection_flags_json:
            s.injection_flags_json = scan_for_injection(s.extracted_text)
        have = db.scalar(select(SourceChunk.id).where(SourceChunk.source_id == s.id).limit(1))
        if have is None:
            for ch in chunk_text(s.extracted_text, settings.chunk_target_chars):
                db.add(SourceChunk(source_id=s.id, run_id=run.id, chunk_index=ch.index, text=ch.text, char_start=ch.start, char_end=ch.end))
    db.commit()
    return {"sources": len(seen), "duplicate_sources": dupes}


def coverage_from(totals: dict) -> dict:
    """What the analysis actually covered. COMPLETE only if every chunk of every usable source was analysed successfully."""
    reasons = []
    if totals["chunks_failed"]:
        reasons.append(f"{totals['chunks_failed']} chunk(s) in {totals['batches_failed']} failed model call(s) were not analysed")
    if totals["chunks_not_analyzed"]:
        reasons.append(f"{totals['chunks_not_analyzed']} chunk(s) were left out by the per-project analysis budget")
    return {"status": "PARTIAL" if reasons else "COMPLETE", "reasons": reasons, "chunks_total": totals["chunks_total"],
            "chunks_selected": totals["chunks_analyzed"], "chunks_analysed_ok": totals["chunks_ok"], "chunks_failed": totals["chunks_failed"],
            "chunks_skipped_budget": totals["chunks_not_analyzed"], "batches_total": totals["batches"], "batches_ok": totals["batches_ok"],
            "batches_failed": totals["batches_failed"], "failed_batches": totals["failed_batches"], "retries": totals["retries"],
            "skipped_chunks": totals.get("skipped_aliases", [])}


# ------------------------------------------------------------------- claim extraction
def extract_claims(db: Session, run: ResearchProject, deps: Deps, llm: LLMClient, revision: int) -> dict:
    s = deps.settings
    sources = usable_sources(db, run.id)
    comp_names = {c.id: c.name for c in db.scalars(select(Competitor).where(Competitor.run_id == run.id))}
    src_alias = {src.id: f"SRC{i}" for i, src in enumerate(sources, 1)}
    chunks_by_src = {src.id: list(db.scalars(select(SourceChunk).where(SourceChunk.source_id == src.id).order_by(SourceChunk.chunk_index))) for src in sources}
    prompt_chunks: list[extractor_agent.PromptChunk] = []
    alias_to_chunk: dict[str, str] = {}
    for src in sources:
        for ch in chunks_by_src[src.id]:
            alias = f"{src_alias[src.id]}.C{ch.chunk_index}"
            alias_to_chunk[alias] = ch.id
            prompt_chunks.append(extractor_agent.PromptChunk(
                alias=alias, source_alias=src_alias[src.id], chunk_id=ch.id, source_id=src.id,
                competitor=comp_names.get(src.competitor_id or "", "competitor"), source_type=src.source_type,
                url=src.final_url or src.submitted_url or "(manually supplied text)", title=src.page_title or "untitled",
                collected=src.collected_at.date().isoformat() if src.collected_at else "unknown", text=ch.text, char_start=ch.char_start))
    # A replay must select and batch chunks exactly as the recording did, or its recorded responses cannot match the calls.
    # The recording therefore carries the analysis limits it ran with; live runs always use the configured ones.
    per_run, per_call = s.analysis_max_chars_per_run, s.analysis_max_chars_per_call
    if getattr(llm, "is_replay", False):
        rec = llm.fixture.recorded_with.parameters  # type: ignore[attr-defined]
        per_run, per_call = int(rec.get("analysis_max_chars_per_run", per_run)), int(rec.get("analysis_max_chars_per_call", per_call))
    per_source = max(s.chunk_target_chars, per_run // max(1, len(sources)))
    chosen, skipped = extractor_agent.select_chunks(prompt_chunks, per_source)
    batches = extractor_agent.make_batches(chosen, per_call)

    ctx = ClaimContext(
        run_id=run.id,
        sources={src.id: SourceRecord(src.id, run.id, src.extracted_text, src.competitor_id, is_stale(src, s)) for src in sources},
        chunks={ch.id: ChunkRecord(ch.id, ch.source_id, run.id, ch.char_start, ch.char_end) for lst in chunks_by_src.values() for ch in lst},
        source_alias_map={v: k for k, v in src_alias.items()}, chunk_alias_map=alias_to_chunk, min_quote_chars=s.min_quote_chars)
    founder = founder_context(run)
    src_by_id = {src.id: src for src in sources}
    # Replay of a run whose claim order is recorded: claim k takes the position it had when the original auditor was prompted.
    rec_order = getattr(llm, "claim_order", None)
    position = {k: i for i, k in enumerate(rec_order, 1)} if rec_order else None
    existing_keys: dict[tuple[str, str], str] = {}
    totals = {"batches": len(batches), "batches_failed": 0, "claims_proposed": 0, "claims_valid": 0, "claims_quarantined": 0,
              "claims_duplicate": 0, "chunks_total": len(prompt_chunks), "chunks_analyzed": len(chosen), "chunks_not_analyzed": len(skipped),
              "chunks_ok": 0, "chunks_failed": 0, "batches_ok": 0, "retries": 0, "failed_batches": [], "skipped_aliases": [c.alias for c in skipped]}
    last_error: str | None = None
    for i, batch in enumerate(batches, 1):
        parsed, rec = extractor_agent.extract_batch(llm, founder, batch, f"batch-{i}/{len(batches)}")
        _save_agent_run(db, run.id, revision, rec, replayed=bool(getattr(llm, "is_replay", False)))
        totals["retries"] += rec.retries
        if parsed is None:
            totals["batches_failed"] += 1
            totals["chunks_failed"] += len(batch)
            totals["failed_batches"].append({"batch": f"{i}/{len(batches)}", "chunks": [c.alias for c in batch], "error": rec.error_category})
            last_error = f"{rec.error_category}: {rec.error_message}"
            db.commit()
            if rec.error_category in ("OLLAMA_UNREACHABLE", "MODEL_NOT_FOUND"):
                break  # no point trying further batches
            continue
        totals["batches_ok"] += 1
        totals["chunks_ok"] += len(batch)
        for item in parsed.claims:
            totals["claims_proposed"] += 1
            check = validate_claim(ClaimInput(item.claim_text, item.claim_category, item.source_id, item.source_chunk_id,
                                              item.exact_quote, item.epistemic_status), ctx)
            src = src_by_id.get(check.source_id or "")
            claim = ExtractedClaim(run_id=run.id, revision_created=revision, ordinal=(position.get(totals["claims_proposed"], 100000 + totals["claims_proposed"]) if position else totals["claims_proposed"]), competitor_id=src.competitor_id if src else None,
                                   source_id=check.source_id, chunk_id=check.chunk_id, cited_source_ref=item.source_id[:100],
                                   claim_text=item.claim_text, claim_category=item.claim_category, agent_epistemic_status=item.epistemic_status,
                                   epistemic_status=check.epistemic_status or item.epistemic_status, submitted_quote=item.exact_quote,
                                   interpretation=item.interpretation, confidence_label=item.confidence_label,
                                   confidence_rationale=item.confidence_rationale, validation_status=check.validation_status,
                                   validation_reason=" ".join(([check.reason] if check.reason else []) + check.notes) or None,
                                   source_stale=bool(src and is_stale(src, s)))
            if check.valid:
                totals["claims_valid"] += 1
                key = quote_dedupe_key(check.matched_text or "")
                ev = db.scalar(select(EvidenceItem).where(EvidenceItem.run_id == run.id, EvidenceItem.source_id == check.source_id,
                                                          EvidenceItem.char_start == check.start, EvidenceItem.char_end == check.end))
                if ev is None:
                    dup_of = db.scalar(select(EvidenceItem.id).where(EvidenceItem.run_id == run.id, EvidenceItem.quote_key == key).limit(1))
                    ev = EvidenceItem(run_id=run.id, source_id=check.source_id, chunk_id=check.chunk_id, quote=check.matched_text,
                                      char_start=check.start, char_end=check.end, quote_key=key, duplicate_of_id=dup_of)
                    db.add(ev)
                    db.flush()
                claim.evidence_item_id = ev.id
                dkey = (key, normalize_text(item.claim_text).lower())
                if dkey in existing_keys:
                    claim.review_status, claim.duplicate_of_claim_id = "DUPLICATE", existing_keys[dkey]
                    totals["claims_duplicate"] += 1
                    db.add(claim)
                    db.flush()
                    continue
                db.add(claim)
                db.flush()
                existing_keys[dkey] = claim.id
                continue
            totals["claims_quarantined"] += 1
            db.add(claim)
            db.flush()
        common.record(db, run.id, "MISSING_INFORMATION", {"batch": i, "items": parsed.missing_information}, revision=revision)
        db.commit()
    if totals["batches"] and totals["batches_failed"] == totals["batches"]:
        raise PipelineError(StageName.CLAIM_EXTRACTION, last_error or "Claim extraction failed.", "MODEL_FAILURE")
    if totals["claims_valid"] - totals["claims_duplicate"] <= 0:
        raise PipelineError(StageName.CLAIM_EXTRACTION, "No claim with a verifiable source quotation could be extracted. "
                            f"({totals['claims_proposed']} proposed, {totals['claims_quarantined']} quarantined.) Add clearer sources or paste text manually.",
                            "NO_VALID_CLAIMS")
    totals["last_error"] = last_error
    return totals


# ----------------------------------------------------------- audit / verification / synthesis
def run_conflict_analysis(db: Session, run: ResearchProject, llm: LLMClient, revision: int) -> dict:
    claims = _usable_claims(db, run.id)
    if not claims:
        raise PipelineError(StageName.CONFLICT_ANALYSIS, "No validated, non-excluded claims remain to analyse.", "NO_VALID_CLAIMS")
    prompt_claims, alias_to_id = _prompt_claims(db, claims)
    id_to_alias = {v: k for k, v in alias_to_id.items()}
    challenges = _challenge_dicts(db, run.id, id_to_alias)
    parsed, rec = auditor_agent.audit(llm, founder_context(run), prompt_claims, challenges, revision)
    _save_agent_run(db, run.id, revision, rec, replayed=bool(getattr(llm, "is_replay", False)))
    db.commit()
    if parsed is None:
        raise PipelineError(StageName.CONFLICT_ANALYSIS, f"{rec.error_category}: {rec.error_message}", "MODEL_FAILURE")
    return {"parsed": parsed, "alias_to_id": alias_to_id}


def run_verification(db: Session, run: ResearchProject, revision: int, parsed, alias_to_id: dict[str, str]) -> dict:
    claims = _usable_claims(db, run.id)
    views = _claim_views(db, claims)
    result = validate_audit(parsed, alias_to_id, views)
    db.execute(delete(ConflictRecord).where(ConflictRecord.run_id == run.id, ConflictRecord.revision == revision))
    for c in result.conflicts:
        db.add(ConflictRecord(run_id=run.id, revision=revision, title=c["title"][:300], claim_ids_json=c["claim_ids"],
                              why_they_conflict=c["why_they_conflict"], what_can_be_concluded=c["what_can_be_concluded"],
                              what_remains_unknown=c["what_remains_unknown"], validation_status=c["validation_status"],
                              validation_reason=c["validation_reason"], resolution_status="UNRESOLVED"))
    db.commit()
    return {"analysis": result.as_analysis(), "rejected": result.rejected,
            "valid_conflicts": sum(1 for c in result.conflicts if c["validation_status"] == "VALID"),
            "quarantined_conflicts": sum(1 for c in result.conflicts if c["validation_status"] != "VALID")}


def run_synthesis(db: Session, run: ResearchProject, llm: LLMClient, revision: int, analysis: dict, rejected: list, trigger: str,
                  challenge: FounderChallenge | None) -> Battlecard:
    claims = _usable_claims(db, run.id)
    labels = {cid: v["label"] for cid, v in analysis["claim_labels"].items()}
    prompt_claims, alias_to_id = _prompt_claims(db, claims, labels)
    id_to_alias = {v: k for k, v in alias_to_id.items()}
    challenges = _challenge_dicts(db, run.id, id_to_alias)

    def to_alias(ids):  # the model only ever sees C-numbers, never UUIDs
        return [id_to_alias[i] for i in ids if i in id_to_alias]
    summary = {"conflicts": [{**c, "claim_ids": to_alias(c["claim_ids"])} for c in analysis["conflicts"]],
               "conditions_and_traps": [{**c, "claim_ids": to_alias(c["claim_ids"])} for c in analysis["conditions_and_traps"]],
               "hypothesis_assessment": [{k: (to_alias(v) if k == "claim_ids" else v) for k, v in h.items() if k != "validator_note"}
                                         for h in analysis["hypothesis_assessment"]],
               "research_gaps": analysis["research_gaps"]}
    prev = db.scalar(select(Battlecard).where(Battlecard.run_id == run.id, Battlecard.revision == revision - 1))
    prev_summary = None
    if prev:
        pc = prev.content_json
        prev_summary = json.dumps({"executive_summary": pc.get("executive_summary"),
                                   "where_we_can_differentiate": [d["recommendation"] for d in pc.get("where_we_can_differentiate", [])],
                                   "where_competitor_may_be_stronger": [d["observation"] for d in pc.get("where_competitor_may_be_stronger", [])]},
                                  ensure_ascii=False)
    parsed, rec = synth_agent.synthesize(llm, founder_context(run), prompt_claims, summary, challenges, prev_summary, revision)
    _save_agent_run(db, run.id, revision, rec, replayed=bool(getattr(llm, "is_replay", False)))
    db.commit()
    if parsed is None:
        raise PipelineError(StageName.BATTLECARD_SYNTHESIS, f"{rec.error_category}: {rec.error_message}", "MODEL_FAILURE")
    all_challenges = list(db.scalars(select(FounderChallenge).where(FounderChallenge.run_id == run.id)))
    views = _claim_views(db, claims)
    content, report = validate_battlecard(parsed, alias_to_id, views, founder_text(run, all_challenges), analysis["claim_labels"])
    content["claim_index"] = [c.id for c in claims]
    report["auditor_rejections"] = rejected
    report["prompt_version"] = PROMPT_VERSION
    db.execute(delete(Battlecard).where(Battlecard.run_id == run.id, Battlecard.revision == revision))
    card = Battlecard(run_id=run.id, revision=revision, trigger=trigger, challenge_id=challenge.id if challenge else None,
                      content_json=content, analysis_json=analysis, validation_report_json=report, content_hash=canonical_hash(content))
    db.add(card)
    db.commit()
    return card


# --------------------------------------------------------------------------- orchestrators
def _fail(run_id: str, stage: StageName, revision: int, message: str, category: str) -> None:
    with session_scope() as db:
        run = db.get(ResearchProject, run_id)
        common.stage_fail(db, run_id, revision, stage, message)
        run.failure_reason = f"[{category}] {message}"[:1000]
        run.status = RunStatus.FAILED.value
        common.record(db, run_id, "RUN_FAILED", {"stage": stage.value, "category": category, "message": message[:500]}, revision=revision)


def run_initial_pipeline(run_id: str, deps: Deps) -> None:
    """Background entry point. Resumes from the first incomplete stage."""
    stage = StageName.SOURCE_COLLECTION
    revision = 1
    try:
        with session_scope() as db:
            run = db.get(ResearchProject, run_id)
            revision = run.current_revision or 1
            run.current_revision = revision
            if run.assisted_started_at is None:
                run.assisted_started_at = utcnow()
            run.failure_reason = None
            snapshot = run.mode == "SNAPSHOT"
            common.init_stages(db, run_id, revision, {StageName.SOURCE_COLLECTION: "Snapshot mode: previously captured sources are used; nothing is fetched live."} if snapshot else None)
            done = {s.stage for s in db.scalars(select(PipelineStage).where(PipelineStage.run_id == run_id, PipelineStage.revision == revision))
                    if s.status in ("COMPLETED", "SKIPPED")}
            # (re)start or resume: position the state machine according to the stages already completed
            if StageName.CLAIM_EXTRACTION.value in done:
                run.status = RunStatus.ANALYZING.value
            elif StageName.CONTENT_EXTRACTION.value in done:
                run.status = RunStatus.EVIDENCE_READY.value
            else:
                run.status = RunStatus.COLLECTING.value
            common.record(db, run_id, "PIPELINE_STARTED", {"already_done": sorted(done), "mode": run.mode}, revision=revision)

        # 1-2: collection + content extraction -------------------------------------------------
        if StageName.CONTENT_EXTRACTION.value not in done:
            with session_scope() as db:
                run = db.get(ResearchProject, run_id)
                if StageName.SOURCE_COLLECTION.value not in done:
                    stage = StageName.SOURCE_COLLECTION
                    common.stage_start(db, run_id, revision, stage)
                    t0 = utcnow()
                    usable, failed = collect_sources(db, run, deps)
                    common.add_time_metric(db, run_id, revision, "COLLECTION", t0, utcnow(), f"{usable} usable, {failed} failed")
                    if usable == 0:
                        raise PipelineError(stage, "No source could be collected. Check the failure reasons and add the page text manually.", "NO_USABLE_SOURCES")
                    common.stage_done(db, run_id, revision, stage, f"{usable} source(s) collected, {failed} failed")
                    if failed:
                        common.transition(run, RunStatus.COLLECTION_PARTIAL)
                stage = StageName.CONTENT_EXTRACTION
                common.stage_start(db, run_id, revision, stage)
                info = build_evidence_base(db, run, deps.settings)
                common.stage_done(db, run_id, revision, stage, f"{info['sources']} source(s) chunked; {info['duplicate_sources']} duplicate(s) set aside")
                if run.status in (RunStatus.COLLECTING.value, RunStatus.COLLECTION_PARTIAL.value):
                    common.transition(run, RunStatus.EVIDENCE_READY)

        # 3: claim extraction ------------------------------------------------------------------
        llm = resolve_llm(deps, run_id, None if StageName.CLAIM_EXTRACTION.value not in done else f"CONFLICT_AUDITOR:revision-{revision}")
        _watch_retries(llm, run_id)
        agent_t0 = utcnow()
        if StageName.CLAIM_EXTRACTION.value not in done:
            stage = StageName.CLAIM_EXTRACTION
            info = llm.runtime_info()
            if not info.reachable or not info.model_available:
                raise PipelineError(stage, info.detail or "The local model is not available.", "OLLAMA_UNAVAILABLE")
            with session_scope() as db:
                run = db.get(ResearchProject, run_id)
                if run.status == RunStatus.EVIDENCE_READY.value:
                    common.transition(run, RunStatus.ANALYZING)
                common.stage_start(db, run_id, revision, stage)
                # a retry must not keep partial claims from an earlier failed attempt
                db.execute(delete(ExtractedClaim).where(ExtractedClaim.run_id == run_id, ExtractedClaim.revision_created == revision))
                db.commit()
                totals = extract_claims(db, run, deps, llm, revision)
                cov = coverage_from(totals)
                run.coverage_status, run.coverage_json = cov["status"], cov
                partial = cov["status"] == "PARTIAL"
                common.stage_done(db, run_id, revision, stage,
                                  f"{totals['claims_valid']} with verified quotes, {totals['claims_quarantined']} quarantined, "
                                  f"{totals['claims_duplicate']} duplicate; {totals['chunks_ok']} of {totals['chunks_total']} chunks analysed "
                                  f"in {totals['batches_ok']}/{totals['batches']} successful model call(s)"
                                  + ("; PARTIAL: " + "; ".join(cov["reasons"]) if partial else "")
                                  + (f"; {totals['retries']} transient retry(ies)" if totals["retries"] else ""),
                                  partial=partial)
                common.record(db, run_id, "CLAIMS_EXTRACTED", totals, revision=revision)

        # 4: conflict analysis -----------------------------------------------------------------
        stage = StageName.CONFLICT_ANALYSIS
        with session_scope() as db:
            run = db.get(ResearchProject, run_id)
            common.stage_start(db, run_id, revision, stage)
            state = run_conflict_analysis(db, run, llm, revision)
            common.stage_done(db, run_id, revision, stage, "Auditor output received; deterministic verification follows")

        # 5: verification ----------------------------------------------------------------------
        stage = StageName.VERIFICATION
        with session_scope() as db:
            run = db.get(ResearchProject, run_id)
            common.transition(run, RunStatus.VALIDATING)
            common.stage_start(db, run_id, revision, stage)
            ver = run_verification(db, run, revision, state["parsed"], state["alias_to_id"])
            common.stage_done(db, run_id, revision, stage, f"{ver['valid_conflicts']} conflict(s) verified, {ver['quarantined_conflicts']} quarantined, "
                                                          f"{len(ver['rejected'])} auditor item(s) rejected")

        # 6: synthesis -------------------------------------------------------------------------
        stage = StageName.BATTLECARD_SYNTHESIS
        with session_scope() as db:
            run = db.get(ResearchProject, run_id)
            common.transition(run, RunStatus.ANALYZING)
            common.stage_start(db, run_id, revision, stage)
            card = run_synthesis(db, run, llm, revision, ver["analysis"], ver["rejected"], "INITIAL", None)
            rep = card.validation_report_json
            common.stage_done(db, run_id, revision, stage, f"{rep['kept_items']} item(s) kept, {rep['quarantined_count']} quarantined")
            common.transition(run, RunStatus.VALIDATING)
            common.transition(run, RunStatus.REVIEW_REQUIRED)
            common.add_time_metric(db, run_id, revision, "AGENT_PROCESSING", agent_t0, utcnow(), "claim extraction, audit, verification, synthesis")
            common.record(db, run_id, "BATTLECARD_READY", {"revision": revision, "content_hash": card.content_hash}, revision=revision)
        _note_replay_usage(run_id, llm)
    except ReplayError as exc:
        log.warning("replay_failed", extra={"run_id": run_id, "stage": stage.value, "category": exc.code})
        _fail(run_id, stage, revision, exc.message, exc.code)
    except PipelineError as exc:
        log.warning("pipeline_failed", extra={"run_id": run_id, "stage": exc.stage.value, "category": exc.category})
        _fail(run_id, exc.stage, revision, exc.message, exc.category)
    except Exception:  # aqg: top-level boundary - background job must record failure, never die silently
        log.exception("pipeline_crashed", extra={"run_id": run_id, "stage": stage.value})
        _fail(run_id, stage, revision, "An unexpected internal error occurred. See server logs.", "INTERNAL_ERROR")


def run_reanalysis(run_id: str, challenge_id: str, deps: Deps) -> None:
    """Revision N+1: re-audit and re-synthesise with founder context; claims and evidence are reused."""
    stage = StageName.CONFLICT_ANALYSIS
    revision = 0
    try:
        with session_scope() as db:
            run = db.get(ResearchProject, run_id)
            ch = db.get(FounderChallenge, challenge_id)
            revision = ch.to_revision
            run.current_revision = revision
            reused = f"Reused from revision {ch.from_revision}"
            common.init_stages(db, run_id, revision, {StageName.SOURCE_COLLECTION: reused, StageName.CONTENT_EXTRACTION: reused,
                                                      StageName.CLAIM_EXTRACTION: reused})
            if run.status != RunStatus.ANALYZING.value:
                common.transition(run, RunStatus.ANALYZING)
            run.failure_reason = None
        llm = resolve_llm(deps, run_id, f"CONFLICT_AUDITOR:revision-{revision}")
        _watch_retries(llm, run_id)
        t0 = utcnow()
        info = llm.runtime_info()
        if not info.reachable or not info.model_available:
            raise PipelineError(stage, info.detail or "The local model is not available.", "OLLAMA_UNAVAILABLE")
        with session_scope() as db:
            run = db.get(ResearchProject, run_id)
            common.stage_start(db, run_id, revision, stage)
            state = run_conflict_analysis(db, run, llm, revision)
            common.stage_done(db, run_id, revision, stage)
        stage = StageName.VERIFICATION
        with session_scope() as db:
            run = db.get(ResearchProject, run_id)
            common.transition(run, RunStatus.VALIDATING)
            common.stage_start(db, run_id, revision, stage)
            ver = run_verification(db, run, revision, state["parsed"], state["alias_to_id"])
            common.stage_done(db, run_id, revision, stage, f"{ver['valid_conflicts']} conflict(s) verified, {ver['quarantined_conflicts']} quarantined")
        stage = StageName.BATTLECARD_SYNTHESIS
        with session_scope() as db:
            run = db.get(ResearchProject, run_id)
            ch = db.get(FounderChallenge, challenge_id)
            common.transition(run, RunStatus.ANALYZING)
            common.stage_start(db, run_id, revision, stage)
            card = run_synthesis(db, run, llm, revision, ver["analysis"], ver["rejected"], "CHALLENGE", ch)
            rep = card.validation_report_json
            common.stage_done(db, run_id, revision, stage, f"{rep['kept_items']} item(s) kept, {rep['quarantined_count']} quarantined")
            ch.status, ch.applied_at = "APPLIED", utcnow()
            ch.resolution_summary = f"Re-analysed as revision {revision}; {rep['kept_items']} item(s) kept, {rep['quarantined_count']} quarantined."
            run.analysis_stale = False
            common.transition(run, RunStatus.VALIDATING)
            common.transition(run, RunStatus.REVIEW_REQUIRED)
            common.add_time_metric(db, run_id, revision, "AGENT_PROCESSING", t0, utcnow(), "challenge re-analysis")
            common.record(db, run_id, "REVISION_READY", {"revision": revision, "challenge_id": challenge_id, "content_hash": card.content_hash}, revision=revision)
        _note_replay_usage(run_id, llm)
    except ReplayError as exc:
        log.warning("replay_failed", extra={"run_id": run_id, "stage": stage.value, "category": exc.code})
        _mark_challenge_failed(challenge_id, exc.message)
        _fail(run_id, stage, revision, exc.message, exc.code)
    except PipelineError as exc:
        log.warning("reanalysis_failed", extra={"run_id": run_id, "stage": exc.stage.value, "category": exc.category})
        _mark_challenge_failed(challenge_id, exc.message)
        _fail(run_id, exc.stage, revision, exc.message, exc.category)
    except Exception:  # aqg: top-level boundary - background job must record failure, never die silently
        log.exception("reanalysis_crashed", extra={"run_id": run_id})
        _mark_challenge_failed(challenge_id, "Unexpected internal error.")
        _fail(run_id, stage, revision, "An unexpected internal error occurred. See server logs.", "INTERNAL_ERROR")


def _mark_challenge_failed(challenge_id: str, message: str) -> None:
    with session_scope() as db:
        ch = db.get(FounderChallenge, challenge_id)
        if ch:
            ch.status, ch.resolution_summary = "FAILED", message[:500]
