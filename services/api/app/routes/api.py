"""HTTP API (prefix /api/v1). Route handlers are thin; rules live in app.services / app.workflows."""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.db.models import AgentRun, Battlecard, ConflictRecord, ExtractedClaim, ResearchProject, SourceDocument
from app.db.session import get_db, utcnow
from app.schemas import (ApproveIn, BaselineIn, ChallengeIn, ExportIn, PasteSourceIn, RejectIn, ReviewIn, RunCreate, UrlCheckIn)
from app.services import export as export_svc
from app.services import research as svc
from app.services import views
from app.services.timing import time_report
from app.workflows import common
from app.workflows.jobs import JobRunner
from app.workflows.pipeline import Deps, run_initial_pipeline, run_reanalysis

router = APIRouter(prefix="/api/v1")


def deps_of(request: Request) -> Deps:
    return request.app.state.deps


def jobs_of(request: Request) -> JobRunner:
    return request.app.state.jobs


def _run(db: Session, run_id: str) -> ResearchProject:
    return svc.get_run(db, run_id)


# ------------------------------------------------------------------------------ meta
@router.get("/health")
def health():
    return {"status": "ok", "time": utcnow()}


@router.get("/runtime")
def runtime(request: Request):
    d = deps_of(request)
    info = d.llm().runtime_info()
    return {"app_mode_default": d.settings.app_mode, "provider": "ollama_local", "model": info.model, "ollama_reachable": info.reachable,
            "model_available": info.model_available, "ollama_version": info.ollama_version, "model_digest": info.model_digest,
            "model_license": info.model_license, "parameter_size": info.parameter_size, "quantization": info.quantization,
            "detail": info.detail, "hosted_inference_used": False,
            "setup_hint": None if info.reachable and info.model_available else
            f"Install Ollama, then run: ollama pull {info.model}",
            "snapshots": svc.list_snapshots(d.settings)}


@router.post("/urls/check")
def check_url(body: UrlCheckIn, request: Request):
    svc.check_url(body.url, deps_of(request))
    return {"ok": True}


# --------------------------------------------------------------------- research runs
@router.post("/research-runs", status_code=201)
def create_run(body: RunCreate, request: Request, db: Session = Depends(get_db)):
    run = svc.create_run(db, body, deps_of(request))
    return {"research_run_id": run.id, "status": run.status}


@router.get("/research-runs")
def list_runs(db: Session = Depends(get_db)):
    runs = db.scalars(select(ResearchProject).order_by(ResearchProject.created_at.desc()).limit(200))
    items = [views.run_summary(db, r) for r in runs]
    return {"items": items, "metrics": {
        "total": len(items), "awaiting_review": sum(1 for i in items if i["status"] == "REVIEW_REQUIRED"),
        "approved": sum(1 for i in items if i["status"] == "APPROVED"), "failed": sum(1 for i in items if i["status"] == "FAILED"),
        "in_progress": sum(1 for i in items if i["status"] in ("COLLECTING", "COLLECTION_PARTIAL", "EVIDENCE_READY", "ANALYZING", "VALIDATING", "CHALLENGE_PENDING"))}}


@router.get("/research-runs/{run_id}")
def get_run(run_id: str, request: Request, db: Session = Depends(get_db)):
    return views.run_detail(db, _run(db, run_id), deps_of(request).settings, jobs_of(request).is_running(run_id))


@router.get("/research-runs/{run_id}/status")
def status(run_id: str, request: Request, db: Session = Depends(get_db)):
    run = _run(db, run_id)
    return {"status": run.status, "current_revision": run.current_revision, "failure_reason": run.failure_reason, "analysis_stale": run.analysis_stale,
            "inference_mode": run.inference_mode, "coverage_status": run.coverage_status, "retrying": run.retry_state_json,
            "job_running": jobs_of(request).is_running(run_id), "stages": views.stages_view(db, run_id, max(run.current_revision, 1)),
            "updated_at": run.updated_at}


@router.post("/research-runs/{run_id}/execute", status_code=202)
@router.post("/research-runs/{run_id}/run", status_code=202)
def execute(run_id: str, request: Request, db: Session = Depends(get_db)):
    run = _run(db, run_id)
    jobs, deps = jobs_of(request), deps_of(request)
    if jobs.is_running(run_id):
        raise ApiError(409, "ALREADY_RUNNING", "This research is already running.")
    if run.status == "FAILED" and run.current_revision > 1:
        from app.db.models import FounderChallenge
        ch = db.scalar(select(FounderChallenge).where(FounderChallenge.run_id == run_id, FounderChallenge.to_revision == run.current_revision)
                       .order_by(FounderChallenge.created_at.desc()))
        if ch is not None and ch.status != "APPLIED":
            ch.status = "PENDING"
            run.status = "ANALYZING"
            db.commit()
            jobs.submit(run_id, run_reanalysis, run_id, ch.id, deps)
            return {"status": "ANALYZING", "message": "Retrying the re-analysis for your last challenge."}
    if run.status not in ("CREATED", "FAILED"):
        raise ApiError(409, "CANNOT_START", f"Research cannot be started from status {run.status}.")
    if run.current_revision == 0:
        run.current_revision = 1
    db.commit()
    jobs.submit(run_id, run_initial_pipeline, run_id, deps)
    return {"status": "COLLECTING" if run.mode == "LIVE" else "ANALYZING", "message": "Research started."}


# --------------------------------------------------------------------------- sources
@router.get("/research-runs/{run_id}/sources")
def list_sources(run_id: str, request: Request, db: Session = Depends(get_db)):
    _run(db, run_id)
    rows = db.scalars(select(SourceDocument).where(SourceDocument.run_id == run_id).order_by(SourceDocument.id))
    return {"items": [views.source_dict(s, deps_of(request).settings) for s in rows]}


@router.get("/research-runs/{run_id}/sources/{source_id}")
def get_source(run_id: str, source_id: str, request: Request, db: Session = Depends(get_db)):
    _run(db, run_id)
    src = db.get(SourceDocument, source_id)
    if src is None or src.run_id != run_id:
        raise ApiError(404, "SOURCE_NOT_FOUND", "Source not found in this research project.")
    d = views.source_dict(src, deps_of(request).settings, include_text=True)
    claims = db.scalars(select(ExtractedClaim).where(ExtractedClaim.source_id == source_id, ExtractedClaim.validation_status == "VALID"))
    from app.db.models import EvidenceItem
    spans = []
    for c in claims:
        ev = db.get(EvidenceItem, c.evidence_item_id) if c.evidence_item_id else None
        if ev:
            spans.append({"claim_id": c.id, "start": ev.char_start, "end": ev.char_end})
    d["claim_spans"] = spans
    return d


@router.post("/research-runs/{run_id}/sources", status_code=201)
def add_source(run_id: str, body: PasteSourceIn, request: Request, db: Session = Depends(get_db)):
    run = _run(db, run_id)
    src = svc.add_manual_source(db, run, deps_of(request).settings, text=body.text, title=body.title, url=body.url, source_type=body.source_type,
                                competitor_id=body.competitor_id, competitor_name=body.competitor_name, origin="MANUAL_PASTE")
    return views.source_dict(src, deps_of(request).settings)


@router.post("/research-runs/{run_id}/sources/upload", status_code=201)
async def upload_source(run_id: str, request: Request, file: UploadFile = File(...), source_type: str = Form("OTHER"), title: str = Form(""),
                        url: str = Form(""), competitor_id: str = Form(""), db: Session = Depends(get_db)):
    run = _run(db, run_id)
    s = deps_of(request).settings
    data = await file.read(s.max_upload_bytes + 1)
    if source_type not in ("PRICING", "PRODUCT", "DOCS", "FAQ", "CHANGELOG", "OTHER"):
        raise ApiError(422, "INVALID_SOURCE_TYPE", "Unknown source type.")
    text, is_html = svc.decode_upload(file.filename or "", data, s)
    src = svc.add_manual_source(db, run, s, text=text, title=title or (file.filename or "")[:200], url=url or None, source_type=source_type,
                                competitor_id=competitor_id or None, competitor_name=None, origin="UPLOAD", is_html=is_html)
    return views.source_dict(src, s)


# ------------------------------------------------------------------ evidence & claims
@router.get("/research-runs/{run_id}/evidence")
@router.get("/research-runs/{run_id}/claims")
def evidence(run_id: str, request: Request, include_quarantined: bool = Query(True), db: Session = Depends(get_db)):
    run = _run(db, run_id)
    return {"items": views.evidence_cards(db, run_id, deps_of(request).settings, include_quarantined=include_quarantined), "revision": run.current_revision}


@router.patch("/research-runs/{run_id}/claims/{claim_id}/review")
def review_claim(run_id: str, claim_id: str, body: ReviewIn, request: Request, db: Session = Depends(get_db)):
    run = _run(db, run_id)
    svc.set_claim_review(db, run, claim_id, body)
    cards = [c for c in views.evidence_cards(db, run_id, deps_of(request).settings) if c["id"] == claim_id]
    return {"claim": cards[0], "analysis_stale": run.analysis_stale, "status": run.status}


@router.get("/research-runs/{run_id}/conflicts")
def conflicts(run_id: str, request: Request, revision: int | None = None, db: Session = Depends(get_db)):
    run = _run(db, run_id)
    rev = revision or run.current_revision
    card = db.scalar(select(Battlecard).where(Battlecard.run_id == run_id, Battlecard.revision == rev))
    quarantined = [c for c in views.conflicts_view(db, run_id, rev, deps_of(request).settings) if c["validation_status"] != "VALID"]
    return {"revision": rev, "conflicts": [c for c in views.conflicts_view(db, run_id, rev, deps_of(request).settings) if c["validation_status"] == "VALID"],
            "quarantined_conflicts": quarantined,
            "conditions_and_traps": (card.analysis_json or {}).get("conditions_and_traps", []) if card else [],
            "hypothesis_assessment": (card.analysis_json or {}).get("hypothesis_assessment", []) if card else [],
            "research_gaps": (card.analysis_json or {}).get("research_gaps", []) if card else [],
            "insufficient_evidence": [c for c in views.evidence_cards(db, run_id, deps_of(request).settings, include_quarantined=False)
                                      if (c["audited_label"] or c["epistemic_status"]) == "INSUFFICIENT_EVIDENCE"]}


# -------------------------------------------------------------------------- battlecard
@router.get("/research-runs/{run_id}/battlecard")
def battlecard(run_id: str, revision: int | None = None, db: Session = Depends(get_db)):
    run = _run(db, run_id)
    rev = revision or run.current_revision
    card = db.scalar(select(Battlecard).where(Battlecard.run_id == run_id, Battlecard.revision == rev))
    if card is None:
        raise ApiError(404, "BATTLECARD_NOT_READY", "No battlecard exists for this revision yet.")
    return views.battlecard_view(card)


@router.get("/research-runs/{run_id}/battlecard/compare")
def compare(run_id: str, from_revision: int = Query(alias="from"), to_revision: int = Query(alias="to"), db: Session = Depends(get_db)):
    _run(db, run_id)
    a = db.scalar(select(Battlecard).where(Battlecard.run_id == run_id, Battlecard.revision == from_revision))
    b = db.scalar(select(Battlecard).where(Battlecard.run_id == run_id, Battlecard.revision == to_revision))
    if a is None or b is None:
        raise ApiError(404, "REVISION_NOT_FOUND", "One of the revisions does not exist.")
    return {"from": from_revision, "to": to_revision, "diff": views.diff_battlecards(a.content_json, b.content_json)}


# --------------------------------------------------------------------------- challenges
@router.post("/research-runs/{run_id}/challenges", status_code=202)
@router.post("/research-runs/{run_id}/challenge", status_code=202)
def challenge(run_id: str, body: ChallengeIn, request: Request, db: Session = Depends(get_db)):
    run = _run(db, run_id)
    svc.ensure_challenge_possible_in_replay(run, deps_of(request).settings)
    ch = svc.create_challenge(db, run, body)
    jobs_of(request).submit(run_id, run_reanalysis, run_id, ch.id, deps_of(request))
    return {"challenge_id": ch.id, "from_revision": ch.from_revision, "new_revision": ch.to_revision, "status": "ANALYZING"}


@router.get("/research-runs/{run_id}/history")
def history(run_id: str, db: Session = Depends(get_db)):
    return views.history_view(db, _run(db, run_id))


# ---------------------------------------------------------------------------- approval
@router.post("/research-runs/{run_id}/approve")
def approve(run_id: str, body: ApproveIn, db: Session = Depends(get_db)):
    rec = svc.approve(db, _run(db, run_id), body)
    return {"approved": True, "revision": rec.revision, "approved_at": rec.created_at, "battlecard_hash": rec.battlecard_hash}


@router.post("/research-runs/{run_id}/reject")
def reject(run_id: str, body: RejectIn, db: Session = Depends(get_db)):
    rec = svc.reject(db, _run(db, run_id), body.reason)
    return {"rejected": True, "revision": rec.revision}


def _do_export(run_id: str, fmt: str, request: Request, db: Session) -> Response:
    run = _run(db, run_id)
    card, appr = svc.exportable(db, run)  # <- backend-enforced gate
    s = deps_of(request).settings
    name = "".join(ch if ch.isalnum() else "-" for ch in run.product_name).strip("-").lower() or "battlecard"
    blocks = export_svc.build_blocks(db, run, card, appr, s)
    common.record(db, run.id, "EXPORTED", {"format": fmt, "revision": card.revision, "battlecard_hash": card.content_hash}, revision=card.revision, actor="FOUNDER")
    db.commit()
    if fmt == "markdown":
        return Response(export_svc.to_markdown(blocks), media_type="text/markdown; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{name}-battlecard-r{card.revision}.md"'})
    if fmt == "pdf":
        return Response(export_svc.to_pdf(blocks), media_type="application/pdf",
                        headers={"Content-Disposition": f'attachment; filename="{name}-battlecard-r{card.revision}.pdf"'})
    payload = {"battlecard": views.battlecard_view(card), "approval": {"revision": appr.revision, "approved_at": appr.created_at, "note": appr.note},
               "evidence": views.evidence_cards(db, run.id, s, include_quarantined=False)}
    return Response(json.dumps(payload, default=str, ensure_ascii=False, indent=2), media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="{name}-battlecard-r{card.revision}.json"'})


@router.post("/research-runs/{run_id}/export")
def export_post(run_id: str, body: ExportIn, request: Request, db: Session = Depends(get_db)):
    return _do_export(run_id, body.format, request, db)


@router.get("/research-runs/{run_id}/export")
def export_get(run_id: str, request: Request, format: str = "markdown", db: Session = Depends(get_db)):
    if format not in ("markdown", "json", "pdf"):
        raise ApiError(422, "INVALID_FORMAT", "format must be markdown, json or pdf.")
    return _do_export(run_id, format, request, db)


# ------------------------------------------------------------------------------- time
@router.post("/research-runs/{run_id}/review/heartbeat")
def review_heartbeat(run_id: str, request: Request, db: Session = Depends(get_db)):
    return svc.heartbeat(db, _run(db, run_id), deps_of(request).settings.review_heartbeat_cap_seconds)


@router.put("/research-runs/{run_id}/baseline")
def set_baseline(run_id: str, body: BaselineIn, db: Session = Depends(get_db)):
    run = _run(db, run_id)
    run.manual_baseline_seconds, run.baseline_kind, run.baseline_note = body.seconds, body.kind, body.note or None
    common.record(db, run.id, "BASELINE_RECORDED", {"seconds": body.seconds, "kind": body.kind}, revision=run.current_revision, actor="FOUNDER")
    db.commit()
    return time_report(db, run)["baseline"]


@router.get("/research-runs/{run_id}/time-report")
def get_time_report(run_id: str, db: Session = Depends(get_db)):
    return time_report(db, _run(db, run_id))


@router.get("/research-runs/{run_id}/metrics")
def metrics(run_id: str, db: Session = Depends(get_db)):
    run = _run(db, run_id)
    return {"time": time_report(db, run), "ai_usage": views.ai_usage(db, run_id)}
