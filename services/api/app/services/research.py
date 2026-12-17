"""Commands: create research, add manual sources, claim review, challenge, approval, timing inputs."""
from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.connectors.extractor import decode_bytes, extract_html, extract_plain
from app.connectors.url_safety import UnsafeURLError, validate_public_url
from app.core.config import Settings
from app.core.enums import RunStatus
from app.core.errors import ApiError
from app.core.text import normalize_text, sha256_hex
from app.db.models import (ApprovalRecord, Battlecard, Competitor, ExtractedClaim, FounderChallenge, ResearchProject, SourceDocument)
from app.db.session import utcnow
from app.schemas import ApproveIn, ChallengeIn, PasteSourceIn, ReviewIn, RunCreate
from app.services.evidence import scan_for_injection
from app.validation.battlecard import all_cited_claim_ids
from app.workflows import common
from app.workflows.pipeline import Deps, canonical_hash  # noqa: F401

NOT_EXCLUDING = ("ACCEPTED", "UNVERIFIED", "PENDING", "CHALLENGED")


# ------------------------------------------------------------------------------ helpers
def get_run(db: Session, run_id: str) -> ResearchProject:
    run = db.get(ResearchProject, run_id)
    if run is None:
        raise ApiError(404, "RESEARCH_NOT_FOUND", "Research project not found.")
    return run


def check_url(url: str, deps: Deps) -> None:
    try:
        validate_public_url(url, allowed_ports=deps.settings.allowed_ports, resolver=deps.resolver)
    except UnsafeURLError as exc:
        raise ApiError(422, exc.code, exc.message, {"url": url[:300]}) from None


from app.core.paths import fixtures_root  # noqa: E402,F401  (re-exported for callers)


# ----------------------------------------------------------------------------- create run
def create_run(db: Session, body: RunCreate, deps: Deps) -> ResearchProject:
    s = deps.settings
    run = ResearchProject(product_name=body.product_name, product_description=body.product_description, target_customer=body.target_customer,
                          positioning_hypothesis=body.positioning_hypothesis, scope_json=body.scope, mode=body.mode,
                          manual_baseline_seconds=body.manual_baseline_seconds,
                          baseline_kind=(body.baseline_kind or ("ESTIMATED" if body.manual_baseline_seconds else None)))
    if body.inference_mode == "REPLAY" and body.mode != "SNAPSHOT":
        raise ApiError(422, "REPLAY_REQUIRES_SNAPSHOT", "Replay of recorded model output needs a captured snapshot as its input. Choose SNAPSHOT sources.")
    if body.inference_mode == "LIVE" and body.replay_id:
        raise ApiError(422, "REPLAY_ID_WITH_LIVE", "A replay was selected but inference mode is LIVE. Choose REPLAY or remove the replay.")
    if body.mode == "SNAPSHOT":
        return _create_snapshot_run(db, run, body, s)
    if not body.competitors or not any(c.sources for c in body.competitors):
        raise ApiError(422, "NO_COMPETITOR_URL", "Add at least one competitor URL (or switch to snapshot mode).")
    if len(body.competitors) > s.max_competitors:
        raise ApiError(422, "TOO_MANY_COMPETITORS", f"At most {s.max_competitors} competitors per research project.")
    seen: set[str] = set()
    problems: list[dict] = []
    for comp in body.competitors:
        for src in comp.sources:
            key = src.url.strip().lower().rstrip("/")
            if key in seen:
                problems.append({"url": src.url, "code": "DUPLICATE_URL", "message": "This URL was entered twice."})
            seen.add(key)
            if src.source_type not in body.scope:
                problems.append({"url": src.url, "code": "OUT_OF_SCOPE", "message": f"Source type {src.source_type} is not in the selected research scope."})
            try:
                validate_public_url(src.url, allowed_ports=s.allowed_ports, resolver=deps.resolver)
            except UnsafeURLError as exc:
                problems.append({"url": src.url, "code": exc.code, "message": exc.message})
    if problems:
        raise ApiError(422, "INVALID_SOURCE_URLS", "Some competitor URLs cannot be used.", {"problems": problems})
    db.add(run)
    db.flush()
    for idx, comp in enumerate(body.competitors, 1):
        if not comp.sources:
            continue
        c = Competitor(run_id=run.id, name=comp.name.strip() or f"Competitor {idx}")
        db.add(c)
        db.flush()
        for src in comp.sources:
            db.add(SourceDocument(run_id=run.id, competitor_id=c.id, submitted_url=src.url.strip(), source_type=src.source_type,
                                  origin="LIVE_FETCH", fetch_status="PENDING"))
    common.record(db, run.id, "RESEARCH_CREATED", {"mode": "LIVE", "competitors": len(body.competitors)}, actor="FOUNDER")
    db.commit()
    return run


def _create_snapshot_run(db: Session, run: ResearchProject, body: RunCreate, s: Settings) -> ResearchProject:
    if not body.snapshot_id:
        raise ApiError(422, "SNAPSHOT_REQUIRED", "Choose a snapshot to replay.")
    manifest = load_snapshot_manifest(s, body.snapshot_id)
    run.snapshot_id = manifest["id"]
    run.inference_mode = body.inference_mode
    if body.inference_mode == "REPLAY":
        fx = _load_verified_replay(s, manifest, body)
        run.replay_id = fx.replay_id
        run.replay_json = {"replay_id": fx.replay_id, "title": fx.title, "content_sha256": fx.content_sha256, "origin": fx.origin.model_dump(),
                           "recorded_with": fx.recorded_with.model_dump(), "calls": len(fx.calls), "partial": fx.partial, "coverage": fx.coverage}
    db.add(run)
    db.flush()
    comp = Competitor(run_id=run.id, name=manifest["competitor_name"])
    db.add(comp)
    db.flush()
    root = fixtures_root(s) / manifest["id"]
    from datetime import datetime
    for item in manifest["sources"]:
        text = (root / item["text_file"]).read_text(encoding="utf-8")
        if sha256_hex(text) != item["content_hash"]:
            raise ApiError(500, "SNAPSHOT_CORRUPT", f"Snapshot file {item['text_file']} does not match its recorded hash.")
        captured = datetime.fromisoformat(item["collected_at"].replace("Z", "+00:00"))
        pub = datetime.fromisoformat(item["published_at"].replace("Z", "+00:00")) if item.get("published_at") else None
        db.add(SourceDocument(run_id=run.id, competitor_id=comp.id, submitted_url=item["url"], final_url=item.get("final_url") or item["url"],
                              page_title=item.get("title"), source_type=item["source_type"], origin="SNAPSHOT", collected_at=captured,
                              snapshot_original_collected_at=captured, published_at=pub, published_at_source=item.get("published_at_source"),
                              http_status=item.get("http_status"), content_hash=item["content_hash"], extracted_text=text,
                              extractor=item.get("extractor"), fetch_status="SUCCESS", injection_flags_json=scan_for_injection(text),
                              snapshot_note=f"Captured {item['collected_at']} by {manifest.get('captured_with', 'FactCard collector')}. Not a live fetch."))
    common.record(db, run.id, "RESEARCH_CREATED", {"mode": "SNAPSHOT", "snapshot_id": manifest["id"]}, actor="FOUNDER")
    db.commit()
    return run


def replay_path(s: Settings, snapshot_id: str, replay_id: str) -> Path:
    for part in (snapshot_id, replay_id):
        if not part or not part.replace("-", "").replace("_", "").replace(".", "").isalnum() or ".." in part:
            raise ApiError(422, "REPLAY_NOT_FOUND", "Unknown replay.")
    from app.core.paths import replay_path as _rp
    return _rp(s, snapshot_id, replay_id)


def _load_verified_replay(s: Settings, manifest: dict, body: RunCreate):
    from app.agents.replay import ReplayError, load_fixture, verify_matches_snapshot
    if not body.replay_id:
        raise ApiError(422, "REPLAY_REQUIRED", "Choose a recorded replay to run in REPLAY mode.")
    path = replay_path(s, manifest["id"], body.replay_id)
    if not path.is_file():
        raise ApiError(404, "REPLAY_NOT_FOUND", "Unknown replay for this snapshot.")
    try:
        fx = load_fixture(path)
        verify_matches_snapshot(fx, manifest, {"product_name": body.product_name, "product_description": body.product_description,
                                               "target_customer": body.target_customer, "positioning_hypothesis": body.positioning_hypothesis})
    except ReplayError as exc:
        raise ApiError(422, exc.code, exc.message) from None
    return fx


def list_replays(s: Settings, snapshot_id: str) -> list[dict]:
    from app.agents.replay import ReplayError, load_fixture, summarize
    out = []
    folder = fixtures_root(s) / snapshot_id / "replays"
    for p in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        try:
            out.append(summarize(load_fixture(p)))
        except ReplayError as exc:  # an invalid fixture is reported, never silently offered
            out.append({"id": p.stem, "invalid": True, "error": exc.message})
    return out


def load_snapshot_manifest(s: Settings, snapshot_id: str) -> dict:
    if not snapshot_id.replace("-", "").replace("_", "").isalnum():
        raise ApiError(422, "SNAPSHOT_NOT_FOUND", "Unknown snapshot.")
    path = fixtures_root(s) / snapshot_id / "manifest.json"
    if not path.is_file():
        raise ApiError(404, "SNAPSHOT_NOT_FOUND", "Unknown snapshot.")
    return json.loads(path.read_text(encoding="utf-8"))


def list_snapshots(s: Settings) -> list[dict]:
    root = fixtures_root(s)
    out = []
    if root.is_dir():
        for p in sorted(root.glob("*/manifest.json")):
            try:
                m = json.loads(p.read_text(encoding="utf-8"))
            except ValueError:
                continue
            out.append({"id": m["id"], "title": m.get("title", m["id"]), "competitor_name": m["competitor_name"],
                        "description": m.get("description", ""), "source_count": len(m["sources"]),
                        "captured": sorted(x["collected_at"] for x in m["sources"])[0] if m["sources"] else None,
                        "suggested_founder": m.get("suggested_founder"), "replays": list_replays(s, m["id"])})
    return out


# ----------------------------------------------------------------------- manual sources
def _check_editable(run: ResearchProject) -> None:
    if run.status not in (RunStatus.CREATED.value, RunStatus.FAILED.value) or run.current_revision > 1 \
            or (run.status == RunStatus.FAILED.value and run.current_revision > 1):
        raise ApiError(409, "SOURCES_LOCKED", "Sources can only be added before analysis completes. Start a new research project to add evidence later.")


def add_manual_source(db: Session, run: ResearchProject, s: Settings, *, text: str, title: str, url: str | None, source_type: str,
                      competitor_id: str | None, competitor_name: str | None, origin: str, is_html: bool = False) -> SourceDocument:
    _check_editable(run)
    if db.scalar(select(func.count(SourceDocument.id)).where(SourceDocument.run_id == run.id)) >= s.max_competitors * s.max_urls_per_competitor + 10:
        raise ApiError(422, "TOO_MANY_SOURCES", "Source limit reached for this research project.")
    if url:
        try:
            from urllib.parse import urlsplit
            parts = urlsplit(url)
            if parts.scheme not in ("http", "https") or not parts.hostname or parts.username:
                raise ValueError
        except ValueError:
            raise ApiError(422, "INVALID_URL", "The declared origin URL must be an http(s) URL.") from None
    comp = None
    if competitor_id:
        comp = db.get(Competitor, competitor_id)
        if comp is None or comp.run_id != run.id:
            raise ApiError(404, "COMPETITOR_NOT_FOUND", "Competitor not found in this research project.")
    else:
        comp = db.scalar(select(Competitor).where(Competitor.run_id == run.id).order_by(Competitor.created_at))
        if competitor_name or comp is None:
            comp = Competitor(run_id=run.id, name=(competitor_name or "Competitor 1").strip()[:200])
            db.add(comp)
            db.flush()
    page = extract_html(text, url) if is_html else extract_plain(text)
    cleaned = page.text
    if len(normalize_text(cleaned)) < 40:
        raise ApiError(422, "TEXT_TOO_SHORT", "Not enough readable text was supplied.")
    src = SourceDocument(run_id=run.id, competitor_id=comp.id, submitted_url=url, final_url=None, page_title=(title or page.title or "Manually supplied text")[:500],
                         source_type=source_type, origin=origin, collected_at=utcnow(), published_at=page.published_at,
                         published_at_source=page.published_source, content_hash=sha256_hex(cleaned), extracted_text=cleaned,
                         extractor=page.extractor, fetch_status="SUCCESS", injection_flags_json=scan_for_injection(cleaned),
                         snapshot_note=("User-supplied text. Not fetched by FactCard; origin URL (if any) is user-declared and unverified."))
    db.add(src)
    common.record(db, run.id, "SOURCE_ADDED_MANUALLY", {"origin": origin, "chars": len(cleaned), "declared_url": url}, actor="FOUNDER")
    db.commit()
    return src


def decode_upload(filename: str, data: bytes, s: Settings) -> tuple[str, bool]:
    name = (filename or "").lower()
    if len(data) > s.max_upload_bytes:
        raise ApiError(413, "UPLOAD_TOO_LARGE", f"Files are limited to {s.max_upload_bytes // 1000} KB.")
    ext = name.rsplit(".", 1)[-1] if "." in name else ""
    if ext not in ("txt", "md", "html", "htm"):
        raise ApiError(415, "UNSUPPORTED_FILE_TYPE", "Only .txt, .md, .html and .htm files are accepted.")
    if b"\x00" in data[:4096]:
        raise ApiError(415, "UNSUPPORTED_FILE_TYPE", "The file looks binary, not text.")
    return decode_bytes(data, None), ext in ("html", "htm")


# ------------------------------------------------------------------------- claim review
def set_claim_review(db: Session, run: ResearchProject, claim_id: str, body: ReviewIn) -> ExtractedClaim:
    claim = db.get(ExtractedClaim, claim_id)
    if claim is None or claim.run_id != run.id:
        raise ApiError(404, "CLAIM_NOT_FOUND", "Claim not found in this research project.")
    if run.status not in (RunStatus.REVIEW_REQUIRED.value, RunStatus.APPROVED.value):
        raise ApiError(409, "REVIEW_NOT_OPEN", "Claims can be reviewed once the analysis has finished.")
    if claim.validation_status != "VALID":
        raise ApiError(409, "CLAIM_QUARANTINED", "A quarantined claim has no verified quotation and cannot be accepted or reviewed.")
    before = claim.review_status
    was_usable = before not in ("EXCLUDED", "DUPLICATE", "CONTEXT_MISMATCH")
    now_usable = body.review_status not in ("EXCLUDED", "DUPLICATE", "CONTEXT_MISMATCH")
    claim.review_status, claim.review_note, claim.reviewed_at = body.review_status, body.review_note or None, utcnow()
    invalidated = False
    if was_usable != now_usable:
        run.analysis_stale = True
    if run.status == RunStatus.APPROVED.value and before != body.review_status:
        invalidated = invalidate_approvals(db, run, "A claim review decision changed after approval.")
        common.transition(run, RunStatus.REVIEW_REQUIRED)
    common.record(db, run.id, "CLAIM_REVIEWED", {"claim_id": claim.id, "from": before, "to": body.review_status, "note": body.review_note,
                                                 "analysis_stale": run.analysis_stale, "approval_invalidated": invalidated},
                  revision=run.current_revision, actor="FOUNDER")
    db.commit()
    return claim


def invalidate_approvals(db: Session, run: ResearchProject, reason: str) -> bool:
    rows = list(db.scalars(select(ApprovalRecord).where(ApprovalRecord.run_id == run.id, ApprovalRecord.decision == "APPROVED",
                                                        ApprovalRecord.invalidated_at.is_(None))))
    for r in rows:
        r.invalidated_at, r.invalidated_reason = utcnow(), reason
    if rows:
        run.approved_at = None
        run.assisted_completed_at = None
        run.human_review_completed_at = None
        common.record(db, run.id, "APPROVAL_INVALIDATED", {"reason": reason, "count": len(rows)}, revision=run.current_revision)
    return bool(rows)


# ---------------------------------------------------------------------------- challenges
def ensure_challenge_possible_in_replay(run: ResearchProject, s: Settings) -> None:
    """A replayed project has no model to ask. A challenge is allowed only if the fixture recorded that revision's calls."""
    if run.inference_mode != "REPLAY":
        return
    from app.agents.replay import ReplayError, load_fixture
    from app.core.paths import replay_path as _rp
    nxt = run.current_revision + 1
    try:
        fx = load_fixture(_rp(s, run.snapshot_id or "", run.replay_id or ""))
    except ReplayError as exc:
        raise ApiError(409, exc.code, exc.message) from None
    labels = {c.label for c in fx.calls}
    if f"CONFLICT_AUDITOR:revision-{nxt}" not in labels or f"BATTLECARD_SYNTHESIZER:revision-{nxt}" not in labels:
        raise ApiError(409, "REPLAY_HAS_NO_RESPONSE_FOR_CHALLENGE",
                       f"This project replays recorded model output, and the recording contains no analysis for revision {nxt}. "
                       "A challenge needs a model: create a LIVE project (local Ollama) to challenge the analysis. FactCard does not fall back to live inference silently.")


def create_challenge(db: Session, run: ResearchProject, body: ChallengeIn) -> FounderChallenge:
    if run.status not in (RunStatus.REVIEW_REQUIRED.value, RunStatus.APPROVED.value, RunStatus.REJECTED.value, RunStatus.FAILED.value):
        raise ApiError(409, "CHALLENGE_NOT_ALLOWED", f"A challenge cannot be submitted while the research is {run.status}.")
    if run.status == RunStatus.FAILED.value and not db.scalar(select(Battlecard.id).where(Battlecard.run_id == run.id).limit(1)):
        raise ApiError(409, "CHALLENGE_NOT_ALLOWED", "There is no analysis to challenge yet. Re-run the research instead.")
    if body.kind != "APPLY_REVIEW" and not body.challenge_text and body.kind != "CONTEXT_MISMATCH":
        raise ApiError(422, "CHALLENGE_TEXT_REQUIRED", "Describe what is wrong or missing so the analysis can be re-evaluated.")
    claim = None
    if body.claim_id:
        claim = db.get(ExtractedClaim, body.claim_id)
        if claim is None or claim.run_id != run.id:
            raise ApiError(404, "CLAIM_NOT_FOUND", "Claim not found in this research project.")
    original = db.scalar(select(Battlecard).where(Battlecard.run_id == run.id, Battlecard.revision == run.current_revision))
    if original is None:
        raise ApiError(409, "CHALLENGE_NOT_ALLOWED", "There is no analysis revision to challenge yet.")
    from_rev = run.current_revision
    ch = FounderChallenge(run_id=run.id, claim_id=claim.id if claim else None, kind=body.kind, text=body.challenge_text,
                          from_revision=from_rev, to_revision=from_rev + 1, status="PENDING")
    db.add(ch)
    db.flush()
    if claim:
        if body.kind == "CONTEXT_MISMATCH":
            if claim.review_status not in ("EXCLUDED", "DUPLICATE", "CONTEXT_MISMATCH"):
                run.analysis_stale = True
            claim.review_status, claim.reviewed_at = "CONTEXT_MISMATCH", utcnow()
        elif body.kind == "CHALLENGE_INTERPRETATION" and claim.review_status not in ("EXCLUDED", "DUPLICATE", "CONTEXT_MISMATCH"):
            claim.review_status, claim.reviewed_at = "CHALLENGED", utcnow()
        claim.review_note = body.challenge_text or claim.review_note
    invalidated = invalidate_approvals(db, run, f"Superseded by founder challenge ({body.kind}).")
    common.record(db, run.id, "CHALLENGE_SUBMITTED", {"challenge_id": ch.id, "kind": body.kind, "claim_id": ch.claim_id, "text": body.challenge_text,
                                                      "original_revision": from_rev, "original_battlecard_hash": original.content_hash,
                                                      "approval_invalidated": invalidated}, revision=from_rev, actor="FOUNDER")
    run.status = RunStatus.CHALLENGE_PENDING.value
    common.transition(run, RunStatus.ANALYZING)
    db.commit()
    return ch


# ----------------------------------------------------------------------------- approval
def approve(db: Session, run: ResearchProject, body: ApproveIn) -> ApprovalRecord:
    if run.status != RunStatus.REVIEW_REQUIRED.value:
        raise ApiError(409, "APPROVAL_NOT_ALLOWED", f"Approval requires a finished analysis awaiting review (status is {run.status}).")
    if run.analysis_stale:
        raise ApiError(409, "ANALYSIS_STALE", "Your review decisions changed which evidence is included. Re-run the analysis before approving.")
    pending = db.scalar(select(func.count(FounderChallenge.id)).where(FounderChallenge.run_id == run.id, FounderChallenge.status == "PENDING"))
    if pending:
        raise ApiError(409, "CHALLENGE_PENDING", "A challenge is still being re-analysed.")
    card = db.scalar(select(Battlecard).where(Battlecard.run_id == run.id, Battlecard.revision == run.current_revision))
    if card is None:
        raise ApiError(409, "NO_BATTLECARD", "There is no battlecard for the current revision.")
    if canonical_hash(card.content_json) != card.content_hash:
        raise ApiError(409, "BATTLECARD_TAMPERED", "The stored battlecard does not match its recorded hash.")
    if run.coverage_status == "PARTIAL" and not body.acknowledge_partial_coverage:
        cov = run.coverage_json or {}
        raise ApiError(409, "PARTIAL_COVERAGE_NOT_ACKNOWLEDGED",
                       "The analysis is PARTIAL: " + "; ".join(cov.get("reasons", ["not all evidence was analysed"])) + ". Confirm that you accept this before approving.",
                       {"coverage": cov})
    missing = [k for k in ("reviewed_key_claims", "reviewed_uncertainty", "reviewed_positioning") if not getattr(body, k)]
    if missing:
        raise ApiError(409, "REVIEW_CHECKLIST_INCOMPLETE", "Confirm that you reviewed the key claims, the uncertainty and the positioning.", {"missing": missing})
    cited = all_cited_claim_ids(card.content_json)
    rows = list(db.scalars(select(ExtractedClaim).where(ExtractedClaim.id.in_(cited)))) if cited else []
    unaccepted = [c.id for c in rows if c.review_status != "ACCEPTED"]
    if unaccepted:
        raise ApiError(409, "CLAIMS_NOT_REVIEWED", f"{len(unaccepted)} claim(s) used in the battlecard have not been accepted by the founder.",
                       {"claim_ids": unaccepted})
    now = utcnow()
    rec = ApprovalRecord(run_id=run.id, revision=run.current_revision, decision="APPROVED", note=body.approval_note,
                         approver_label=body.approver_label or "Founder", battlecard_hash=card.content_hash,
                         confirmations_json={"reviewed_key_claims": True, "reviewed_uncertainty": True, "reviewed_positioning": True,
                                             "claims_accepted": len(rows), "partial_coverage_acknowledged": run.coverage_status == "PARTIAL"})
    db.add(rec)
    run.status, run.approved_at, run.approved_by_label = RunStatus.APPROVED.value, now, rec.approver_label
    run.human_review_completed_at, run.assisted_completed_at = now, now
    common.add_time_metric(db, run.id, run.current_revision, "HUMAN_REVIEW", run.human_review_started_at or now, now,
                           f"active {round(run.review_active_seconds or 0)}s (heartbeat-measured)")
    common.record(db, run.id, "APPROVED", {"revision": run.current_revision, "note": body.approval_note, "battlecard_hash": card.content_hash},
                  revision=run.current_revision, actor="FOUNDER")
    db.commit()
    return rec


def reject(db: Session, run: ResearchProject, reason: str) -> ApprovalRecord:
    if run.status not in (RunStatus.REVIEW_REQUIRED.value, RunStatus.APPROVED.value):
        raise ApiError(409, "REJECT_NOT_ALLOWED", f"Nothing to reject while the research is {run.status}.")
    invalidate_approvals(db, run, "Founder rejected the battlecard.")
    rec = ApprovalRecord(run_id=run.id, revision=run.current_revision, decision="REJECTED", note=reason, confirmations_json={})
    db.add(rec)
    run.status = RunStatus.REJECTED.value
    common.record(db, run.id, "REJECTED", {"revision": run.current_revision, "reason": reason}, revision=run.current_revision, actor="FOUNDER")
    db.commit()
    return rec


def exportable(db: Session, run: ResearchProject) -> tuple[Battlecard, ApprovalRecord]:
    """The backend export gate. Raises ApiError(403) unless the CURRENT revision is validly approved."""
    def deny(msg: str, code: str = "EXPORT_LOCKED"):
        raise ApiError(403, code, msg)
    if run.status != RunStatus.APPROVED.value:
        deny(f"Export is locked: the battlecard has not been approved (status is {run.status}).")
    if run.analysis_stale:
        deny("Export is locked: review decisions changed after the analysis. Re-run and re-approve.")
    appr = db.scalar(select(ApprovalRecord).where(ApprovalRecord.run_id == run.id, ApprovalRecord.decision == "APPROVED",
                                                  ApprovalRecord.revision == run.current_revision, ApprovalRecord.invalidated_at.is_(None))
                     .order_by(ApprovalRecord.created_at.desc()))
    if appr is None:
        deny("Export is locked: no valid approval exists for the current revision.")
    card = db.scalar(select(Battlecard).where(Battlecard.run_id == run.id, Battlecard.revision == run.current_revision))
    if card is None or card.content_hash != appr.battlecard_hash or canonical_hash(card.content_json) != card.content_hash:
        deny("Export is locked: the battlecard changed after it was approved.")
    return card, appr


# ------------------------------------------------------------------------ time inputs
def heartbeat(db: Session, run: ResearchProject, cap: int) -> dict:
    if run.status != RunStatus.REVIEW_REQUIRED.value:
        return {"counted": False, "review_active_seconds": run.review_active_seconds}
    now = utcnow()
    if run.human_review_started_at is None:
        run.human_review_started_at = now
    if run.last_heartbeat_at is not None:
        delta = (now - run.last_heartbeat_at).total_seconds()
        run.review_active_seconds = (run.review_active_seconds or 0) + max(0.0, min(delta, float(cap)))
    run.last_heartbeat_at = now
    db.commit()
    return {"counted": True, "review_active_seconds": run.review_active_seconds}
