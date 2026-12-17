"""Build the SYNTHETIC example snapshot and its replay fixtures (the only fixtures shipped with the repository).

Nothing here is real research. The pages in fixtures/synthetic-acme/*.txt are invented for FactCard's tests and demos, and the
"model" is the deterministic scripted responder used by the test-suite. This script runs the REAL pipeline (prompt building,
schema checks, deterministic validators, persistence) against those scripted responses and records every call at the
`LLMClient.generate` boundary, exactly like scripts/record_replay.py does for a real local model. Differences, all deliberate:

  * origin.kind is SYNTHETIC_SCRIPTED, the provider is "synthetic_scripted" and the model is not a model.
  * token counts are NOT reported (null, token_source UNAVAILABLE), and timings/timestamps are absent: nothing was measured.
  * the output is byte-reproducible, so a test can prove the committed files are what this script produces.

Usage (from the repo root, venv active):
  python scripts/build_synthetic_fixtures.py --write     # (re)write fixtures/synthetic-acme
  python scripts/build_synthetic_fixtures.py --check     # exit 1 if the committed files differ from a fresh build
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "api"))

from fastapi.testclient import TestClient  # noqa: E402

from app.agents.llm import LLMError, LLMResult  # noqa: E402
from app.agents.prompts import PROMPT_VERSION  # noqa: E402
from app.agents.replay import RecordingLLMClient, ReplayModelInfo, ReplayOrigin, build_fixture  # noqa: E402
from app.core.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402
from app.workflows.jobs import JobRunner  # noqa: E402
from app.workflows.pipeline import Deps  # noqa: E402
from tests.fakes import FakeLLM  # noqa: E402

SNAPSHOT_ID = "synthetic-acme"
SNAP_DIR = ROOT / "fixtures" / SNAPSHOT_ID
AUTHORED = "2026-12-17T00:00:00Z"   # when the pages were written; they were never captured from a website
SOURCES = [  # (text file, URL under the reserved .test TLD, title, source type)
    ("01_product.txt", "https://acme.test/", "Acme Analytics: product overview (synthetic example page)", "PRODUCT"),
    ("02_pricing.txt", "https://acme.test/pricing", "Acme Analytics pricing (synthetic example page)", "PRICING"),
    ("03_billing_faq.txt", "https://acme.test/billing-faq", "Acme Analytics billing questions (synthetic example page)", "FAQ"),
    ("04_limits_docs.txt", "https://acme.test/docs/limits", "Acme Analytics documentation: plan limits (synthetic example page)", "DOCS"),
    ("05_security.txt", "https://acme.test/security", "Acme Analytics security overview (synthetic example page)", "OTHER"),
]
FOUNDER = {
    "product_name": "Example Analytics (fictional)",
    "product_description": "A fictional, example founder product used only to demonstrate the workflow: a privacy-friendly web analytics tool for small marketing teams.",
    "target_customer": "Small marketing teams at EU-based SaaS companies",
    "positioning_hypothesis": "Our fictional product is simpler and cheaper to start with than Acme Analytics for small teams.",
}
FAILURE_MESSAGE = "Synthetic injected failure: this call was scripted to fail so partial-coverage handling can be tested. No real model was involved."


def build_manifest() -> dict:
    sources = []
    for fname, url, title, stype in SOURCES:
        text = (SNAP_DIR / fname).read_text(encoding="utf-8")
        sources.append({"url": url, "final_url": url, "title": title, "source_type": stype, "collected_at": AUTHORED, "published_at": None,
                        "published_at_source": None, "http_status": 200, "content_hash": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                        "text_file": fname, "extractor": "hand-written (synthetic)"})
    return {"id": SNAPSHOT_ID, "title": "Acme Analytics (SYNTHETIC example pages, not real research)", "competitor_name": "Acme Analytics (synthetic example)",
            "description": "Invented pages for a made-up competitor, written for FactCard's tests and demos. Nothing here was captured from a website and nothing is a statement about a real company.",
            "captured_with": "Hand-written synthetic example (scripts/build_synthetic_fixtures.py), not captured from any website", "synthetic": True,
            "sources": sources, "suggested_founder": FOUNDER}


class ScriptedLLM(FakeLLM):
    """The test-suite's deterministic responder, minus anything that would pass as measurement: no tokens, no timing."""
    provider = "synthetic_scripted"
    model = "synthetic-scripted-responses"

    def __init__(self, fail_pattern: str | None = None):
        super().__init__()
        self._fail = re.compile(fail_pattern) if fail_pattern else None

    def generate(self, system, user, schema, *, label=""):
        if self._fail and self._fail.search(label):
            raise LLMError("RUNTIME_ERROR", FAILURE_MESSAGE)
        res = super().generate(system, user, schema, label=label)
        return LLMResult(text=res.text, model=self.model, prompt_tokens=None, completion_tokens=None, token_source="UNAVAILABLE", duration_ms=0)


def run_scenario(manifest: dict, *, replay_id: str, title: str, per_call: int, fail_pattern: str | None, keep_prompts: bool, notes: str) -> dict:
    with tempfile.TemporaryDirectory(prefix="factcard-synth-", ignore_cleanup_errors=True) as tmp:
        db = Path(tmp) / "synth.db"
        settings = Settings(database_url=f"sqlite:///{db.as_posix()}", analysis_max_chars_per_run=100_000, analysis_max_chars_per_call=per_call,
                            fetch_min_interval_seconds=0)
        rec = RecordingLLMClient(ScriptedLLM(fail_pattern))
        app = create_app(settings, deps=Deps(settings=settings, llm=lambda: rec, fetcher=lambda: None), jobs=JobRunner(inline=True), database_url=settings.database_url)
        with TestClient(app, raise_server_exceptions=False) as c:
            rid = c.post("/api/v1/research-runs", json={"mode": "SNAPSHOT", "snapshot_id": SNAPSHOT_ID, "competitors": [], **FOUNDER}).json()["research_run_id"]
            c.post(f"/api/v1/research-runs/{rid}/execute")
            run = c.get(f"/api/v1/research-runs/{rid}").json()
            assert run["status"] == "REVIEW_REQUIRED", run.get("failure_reason")
            ev = c.get(f"/api/v1/research-runs/{rid}/evidence").json()["items"]
            card = c.get(f"/api/v1/research-runs/{rid}/battlecard").json()
            conflicts = c.get(f"/api/v1/research-runs/{rid}/conflicts").json()
        outcome = {"claims_total": len(ev), "claims_by_validation_status": dict(Counter(e["validation_status"] for e in ev)),
                   "valid_claims_by_epistemic_status": dict(Counter(e["epistemic_status"] for e in ev if e["validation_status"] == "VALID")),
                   "conflicts": len(conflicts["conflicts"]), "battlecard_items_kept": card["validation_report"]["kept_items"],
                   "battlecard_items_quarantined": card["validation_report"]["quarantined_count"],
                   "auditor_rejections": len(card["validation_report"].get("auditor_rejections", []))}
        calls = []
        for x in rec.calls:
            x = dict(x, started_at=None, completed_at=None, duration_ms=None)   # nothing was timed
            if not keep_prompts:
                x.update(system_prompt=None, user_prompt=None, input_sha256=None)
            calls.append(x)
        return build_fixture(
            replay_id=replay_id, title=title, snapshot_id=SNAPSHOT_ID, manifest=manifest, founder=FOUNDER,
            origin=ReplayOrigin(kind="SYNTHETIC_SCRIPTED", recorded_at=None, original_research_id=None, input_recorded=keep_prompts, notes=notes),
            recorded_with=ReplayModelInfo(provider="synthetic_scripted", model="synthetic-scripted-responses",
                                          parameters={"analysis_max_chars_per_run": 100_000, "analysis_max_chars_per_call": per_call},
                                          prompt_version=PROMPT_VERSION, hardware_note="No model or hardware involved: scripted responses."),
            calls=calls, coverage=run["coverage"] or {}, expected_outcome=outcome)


SCENARIOS = [
    dict(replay_id="synthetic-complete", per_call=2500, fail_pattern=None, keep_prompts=True,
         title="SYNTHETIC example: complete scripted run (not a real model run)",
         notes="Scripted responses, not model output. Prompts are recorded, so replay verifies every prompt hash. Tokens and timings were not measured."),
    dict(replay_id="synthetic-partial", per_call=1800, fail_pattern=r"^CLAIM_EXTRACTOR:batch-[12]/", keep_prompts=False,
         title="SYNTHETIC example: partial scripted run with two simulated failures (not a real model run)",
         notes="Scripted responses with the first two extraction calls scripted to fail. Prompts are deliberately omitted, to exercise replay of a recording whose input cannot be verified."),
]


def generate_all(write_manifest: bool = False) -> dict[str, str]:
    """Fresh build of every file. The pipeline reads the snapshot from disk, so --write puts the manifest down before the runs."""
    manifest = build_manifest()
    out = {"manifest.json": json.dumps(manifest, indent=2, ensure_ascii=False) + "\n"}
    if write_manifest:
        (SNAP_DIR / "manifest.json").write_text(out["manifest.json"], encoding="utf-8", newline="\n")
    for sc in SCENARIOS:
        out[f"replays/{sc['replay_id']}.json"] = json.dumps(run_scenario(manifest, **sc), indent=1, ensure_ascii=False) + "\n"
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--write", action="store_true")
    g.add_argument("--check", action="store_true")
    a = ap.parse_args()
    files = generate_all(write_manifest=a.write)
    if a.write:
        for rel, text in files.items():
            p = SNAP_DIR / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8", newline="\n")
            print("wrote", p.relative_to(ROOT))
        return 0
    bad = [rel for rel, text in files.items() if not (SNAP_DIR / rel).is_file() or (SNAP_DIR / rel).read_bytes() != text.encode("utf-8")]
    print("committed synthetic fixtures match a fresh build" if not bad else f"DIFFERENT from a fresh build: {bad}")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
