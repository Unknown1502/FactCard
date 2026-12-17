"""Deterministic backend for the Playwright browser tests.  Test tooling only: never imported by the product.

What is faked: the local model (`FakeLLM`) and the public web (an in-memory HTTP transport). Everything else is the real
application: routes, state machine, validators (quote location, source mapping, classification), approval gate, exports and
SQLite persistence in a throw-away file.  Nothing here produces "verified" evidence: the fake model proposes, and the real
validators decide, exactly as in production (the fake deliberately proposes a fabricated quotation and a ghost source, which
the validators must quarantine).

Run:  python -m tests.e2e_server --port 8100 --db <path>
"""
from __future__ import annotations

import argparse
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import uvicorn  # noqa: E402

from app.core.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402
from app.workflows.jobs import JobRunner  # noqa: E402
from app.workflows.pipeline import Deps  # noqa: E402
from tests import fakes  # noqa: E402
from tests.fakes import FakeLLM, make_fetcher  # noqa: E402

# A competitor whose pages contain no contradiction (for the "no verified conflicts" state), with an undisclosed price.
CALM_PRICING = """<html><head><title>Calm Pricing</title></head><body><main><h1>Pricing</h1>
<p>Choose the plan that fits your team. Every plan includes email support and a 14 day trial for new workspaces.</p>
<p>Pro plan: $29 per user per month, billed annually.</p>
<p>Enterprise: Contact sales for pricing.</p>
<p>Single sign-on (SSO) is available on the Enterprise plan only.</p></main></body></html>"""

# "Contact sales" is the textbook insufficient-evidence case: the page does not state a price.
fakes.EXTRACTION_SCRIPT[1] = ("Contact sales for pricing", "Enterprise price is not published", "PRICE", "INSUFFICIENT_EVIDENCE")


def resolver(host: str, port: int) -> list[str]:
    import ipaddress
    try:
        return [str(ipaddress.ip_address(host.strip("[]")))]
    except ValueError:
        return ["93.184.216.34"]


def build(db_path: Path):
    settings = Settings(fetch_min_interval_seconds=0, fetch_respect_robots=False, database_url=f"sqlite:///{db_path.as_posix()}",
                        frontend_origin="http://127.0.0.1:3100")
    llm = FakeLLM()
    pages = {**fakes.PAGES, ("calm.test", "/pricing"): CALM_PRICING}
    deps = Deps(settings=settings, llm=lambda: llm, fetcher=lambda: make_fetcher(settings, pages), resolver=resolver)
    return create_app(settings, deps=deps, jobs=JobRunner(inline=True), database_url=settings.database_url)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8100)
    ap.add_argument("--db", default=str(Path(tempfile.gettempdir()) / "factcard-e2e" / "e2e.db"))
    a = ap.parse_args()
    db = Path(a.db)
    db.parent.mkdir(parents=True, exist_ok=True)
    for suffix in ("", "-wal", "-shm"):  # every server start is a clean, isolated database
        Path(str(db) + suffix).unlink(missing_ok=True)
    os.environ.setdefault("FACTCARD_E2E", "1")
    uvicorn.run(build(db), host="127.0.0.1", port=a.port, log_level="warning")


if __name__ == "__main__":
    main()
