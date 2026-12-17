"""Controlled recording workflow: run the REAL pipeline with the REAL local model on a captured snapshot and record every model call.

The output is a `factcard.replay` fixture (prompts, raw outputs, runtime-reported tokens, durations, errors, timestamps) that
`inference_mode = REPLAY` can later re-feed through the unchanged pipeline.

Usage (from services/api, venv active, Ollama running with the model pulled):
  python ../../scripts/record_replay.py --snapshot <snapshot-id> --replay-id full-<date> \
      --analysis-budget-chars 100000 [--allow-partial]

It writes the fixture only if the run finished (REVIEW_REQUIRED). A run that is PARTIAL (a model call failed, or sources were left
out by the budget) is recorded only with --allow-partial, and the fixture says PARTIAL. A failed run writes nothing but a
`*.failed.json` diagnostic next to the target and exits non-zero. Nothing is ever edited by hand.
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "api"))

from fastapi.testclient import TestClient  # noqa: E402

from app.agents.llm import OllamaClient  # noqa: E402
from app.agents.prompts import PROMPT_VERSION  # noqa: E402
from app.agents.replay import RecordingLLMClient, ReplayModelInfo, ReplayOrigin, build_fixture  # noqa: E402
from app.core.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402
from app.workflows.jobs import JobRunner  # noqa: E402
from app.workflows.pipeline import Deps  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--snapshot", required=True)
    ap.add_argument("--replay-id", required=True)
    ap.add_argument("--analysis-budget-chars", type=int, default=100_000, help="per-project analysis budget; high enough to cover every chunk")
    ap.add_argument("--allow-partial", action="store_true")
    ap.add_argument("--hardware-note", default="")
    a = ap.parse_args()

    db_file = Path(tempfile.mkdtemp(prefix="factcard-record-")) / "record.db"
    settings = Settings(database_url=f"sqlite:///{db_file.as_posix()}", analysis_max_chars_per_run=a.analysis_budget_chars)
    live = OllamaClient(settings)
    info = live.runtime_info()
    if not info.reachable or not info.model_available:
        print(f"model not available: {info.detail}", file=sys.stderr)
        return 2
    rec = RecordingLLMClient(live)
    app = create_app(settings, deps=Deps(settings=settings, llm=lambda: rec, fetcher=lambda: None), jobs=JobRunner(inline=True),
                     database_url=settings.database_url)
    manifest = json.loads((ROOT / "fixtures" / a.snapshot / "manifest.json").read_text(encoding="utf-8"))
    founder = manifest["suggested_founder"]
    started = datetime.now(timezone.utc)
    t0 = time.monotonic()
    with TestClient(app, raise_server_exceptions=False) as c:
        rid = c.post("/api/v1/research-runs", json={"mode": "SNAPSHOT", "snapshot_id": a.snapshot, "competitors": [], **founder}).json()["research_run_id"]
        print(f"research {rid}: running with {info.model} ({info.model_digest}); this takes a long time on CPU", flush=True)
        c.post(f"/api/v1/research-runs/{rid}/execute", timeout=None)  # inline job: returns when the pipeline has finished
        run = c.get(f"/api/v1/research-runs/{rid}").json()
        elapsed = time.monotonic() - t0
        print(f"finished in {elapsed:.0f}s with status {run['status']}, coverage {run.get('coverage_status')}", flush=True)
        out = ROOT / "fixtures" / a.snapshot / "replays" / f"{a.replay_id}.json"
        ok = run["status"] == "REVIEW_REQUIRED" and (run.get("coverage_status") == "COMPLETE" or a.allow_partial)
        if not ok:
            diag = out.with_suffix(".failed.json")
            diag.parent.mkdir(parents=True, exist_ok=True)
            diag.write_text(json.dumps({"status": run["status"], "failure_reason": run.get("failure_reason"), "coverage": run.get("coverage"),
                                        "stages": run["stages"], "calls": [{k: v for k, v in x.items() if k not in ("system_prompt", "user_prompt")} for x in rec.calls]},
                                       indent=1, default=str), encoding="utf-8")
            print(f"NOT recorded as a fixture (status {run['status']}, coverage {run.get('coverage_status')}); diagnostics: {diag}", file=sys.stderr)
            return 1
        ev = c.get(f"/api/v1/research-runs/{rid}/evidence").json()["items"]
        card = c.get(f"/api/v1/research-runs/{rid}/battlecard").json()
        conflicts = c.get(f"/api/v1/research-runs/{rid}/conflicts").json()
        outcome = {"claims_total": len(ev), "claims_by_validation_status": dict(Counter(e["validation_status"] for e in ev)),
                   "valid_claims_by_epistemic_status": dict(Counter(e["epistemic_status"] for e in ev if e["validation_status"] == "VALID")),
                   "conflicts": len(conflicts["conflicts"]), "battlecard_items_kept": card["validation_report"]["kept_items"],
                   "battlecard_items_quarantined": card["validation_report"]["quarantined_count"],
                   "auditor_rejections": len(card["validation_report"].get("auditor_rejections", []))}
        fixture = build_fixture(
            replay_id=a.replay_id, title=f"{manifest['title']}: live recording of {started.date().isoformat()}", snapshot_id=a.snapshot, manifest=manifest, founder=founder,
            origin=ReplayOrigin(kind="LIVE_RECORDING", recorded_at=started.strftime("%Y-%m-%dT%H:%M:%SZ"), original_research_id=rid, input_recorded=True,
                                notes="Recorded at the LLMClient boundary by scripts/record_replay.py: every call's prompts, raw output, runtime-reported tokens and timing are verbatim."),
            recorded_with=ReplayModelInfo(provider="ollama_local", model=info.model, ollama_version=info.ollama_version, model_digest=info.model_digest,
                                          parameters={"temperature": settings.ollama_temperature, "seed": settings.ollama_seed, "num_ctx": settings.ollama_num_ctx,
                                                      "num_predict": settings.ollama_num_predict, "analysis_max_chars_per_run": a.analysis_budget_chars,
                                                      "analysis_max_chars_per_call": settings.analysis_max_chars_per_call,
                                                      "max_retries": settings.ollama_max_retries},
                                          prompt_version=PROMPT_VERSION, hardware_note=a.hardware_note or None),
            calls=rec.calls, coverage=run["coverage"] or {}, expected_outcome=outcome)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(fixture, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
        print(f"wrote {out}: {len(rec.calls)} calls, coverage {run['coverage_status']}", flush=True)
        print(json.dumps({"outcome": outcome, "wall_seconds": round(elapsed), "coverage": run["coverage"]}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
