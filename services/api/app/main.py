"""FactCard API application factory."""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import select

from app.agents.llm import OllamaClient
from app.connectors.fetcher import SafeFetcher
from app.core.config import Settings, get_settings
from app.core.errors import ApiError
from app.core.logging import configure_logging, get_logger
from app.db.init import init_db
from app.db.models import PipelineStage, ResearchProject
from app.db.session import configure_engine, session_scope, utcnow
from app.routes.api import router
from app.workflows.jobs import JobRunner
from app.workflows.pipeline import Deps

log = get_logger("main")


def recover_interrupted_runs() -> int:
    """Runs left mid-flight by a restart are marked FAILED (retryable) rather than appearing stuck."""
    busy = ("COLLECTING", "COLLECTION_PARTIAL", "EVIDENCE_READY", "ANALYZING", "VALIDATING", "CHALLENGE_PENDING")
    n = 0
    with session_scope() as db:
        for run in db.scalars(select(ResearchProject).where(ResearchProject.status.in_(busy))):
            run.status, run.failure_reason = "FAILED", "[INTERRUPTED] The server restarted while this research was running. Re-run to resume."
            for st in db.scalars(select(PipelineStage).where(PipelineStage.run_id == run.id, PipelineStage.status == "RUNNING")):
                st.status, st.error, st.completed_at = "FAILED", "Interrupted by server restart.", utcnow()
            n += 1
    return n


def create_app(settings: Settings | None = None, *, deps: Deps | None = None, jobs: JobRunner | None = None, database_url: str | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        configure_engine(database_url or settings.database_url)
        init_db()
        recovered = recover_interrupted_runs()
        if recovered:
            log.warning("recovered_interrupted_runs", extra={"count": recovered})
        yield
        app.state.jobs.shutdown()

    app = FastAPI(title="FactCard API", version="0.1.0", lifespan=lifespan,
                  description="Evidence-graded competitive intelligence. Local open-weight AI only; backend-enforced founder approval.")
    app.state.deps = deps or Deps(settings=settings, llm=lambda: OllamaClient(settings), fetcher=lambda: SafeFetcher(settings))
    app.state.jobs = jobs or JobRunner(settings.worker_threads)
    app.add_middleware(CORSMiddleware, allow_origins=[settings.frontend_origin], allow_methods=["GET", "POST", "PUT", "PATCH", "OPTIONS"],
                       allow_headers=["Content-Type"], allow_credentials=False)

    @app.middleware("http")
    async def limit_body(request: Request, call_next):
        length = request.headers.get("content-length")
        if length and length.isdigit() and int(length) > settings.max_request_body_bytes:
            return JSONResponse(status_code=413, content={"error": {"code": "REQUEST_TOO_LARGE", "message": "Request body is too large.", "details": {}}})
        resp = await call_next(request)
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("Cache-Control", "no-store")
        return resp

    @app.exception_handler(ApiError)
    async def api_error(_: Request, exc: ApiError):
        return JSONResponse(status_code=exc.status, content={"error": {"code": exc.code, "message": exc.message, "details": exc.details}})

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError):
        fields = [{"field": ".".join(str(p) for p in e["loc"] if p != "body"), "message": e["msg"]} for e in exc.errors()]
        return JSONResponse(status_code=422, content={"error": {"code": "VALIDATION_ERROR", "message": "Some fields are invalid.", "details": {"fields": fields}}})

    @app.exception_handler(Exception)
    async def unhandled(_: Request, exc: Exception):  # aqg: top-level boundary - never leak internals to clients
        log.exception("unhandled_error")
        return JSONResponse(status_code=500, content={"error": {"code": "INTERNAL_ERROR", "message": "An unexpected error occurred.", "details": {}}})

    app.include_router(router)
    return app


app = create_app()
