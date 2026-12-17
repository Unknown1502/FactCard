"""Extract a replay fixture from the `agent_runs` of a research run that was ALREADY executed with a real model.

Nothing is invented: every output, token count, duration, error and timestamp is copied from the database. What the database does not hold
(the prompts) is written as absent, and the fixture says so (`origin.input_recorded = false`).

Usage (from services/api, venv active):
  python ../../scripts/extract_replay_from_db.py --db <path to sqlite file> --run-id <research run id> --replay-id <id> --out <file> \
      [--model-digest sha256...] [--ollama-version 0.40.22]
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "api"))

from app.agents.prompts import PROMPT_VERSION  # noqa: E402
from app.agents.replay import ReplayModelInfo, ReplayOrigin, build_fixture, stage_of  # noqa: E402


def iso(value: str | None) -> str | None:
    if not value:
        return None
    dt = datetime.fromisoformat(value.replace(" ", "T")).replace(tzinfo=timezone.utc)  # the app stores UTC
    return dt.strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--replay-id", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--model-digest")
    ap.add_argument("--ollama-version")
    ap.add_argument("--prompt-version", default=PROMPT_VERSION, help="prompt version that was current when the run was executed")
    a = ap.parse_args()

    con = sqlite3.connect(f"file:{a.db}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    run = con.execute("select * from research_runs where id=?", (a.run_id,)).fetchone()
    if run is None or run["snapshot_id"] is None:
        print("run not found or not a snapshot run", file=sys.stderr)
        return 2
    manifest = json.loads((ROOT / "fixtures" / run["snapshot_id"] / "manifest.json").read_text(encoding="utf-8"))
    db_hashes = {r["submitted_url"]: r["content_hash"] for r in con.execute("select submitted_url, content_hash from sources where run_id=?", (a.run_id,))}
    if db_hashes != {s["url"]: s["content_hash"] for s in manifest["sources"]}:
        print("sources in the run differ from the snapshot manifest; refusing to extract", file=sys.stderr)
        return 2

    calls = []
    rows = list(con.execute("select * from agent_runs where run_id=? and revision=1 order by started_at, rowid", (a.run_id,)))
    for i, r in enumerate(rows, 1):
        label = f"{r['agent_name']}:{r['batch_label']}"
        if r["attempts"] != 1:
            print(f"call {label} had {r['attempts']} attempts; per-attempt outputs were not persisted, refusing to extract", file=sys.stderr)
            return 2
        entry = {"seq": i, "stage": stage_of(label), "agent": r["agent_name"], "label": label, "started_at": iso(r["started_at"]),
                 "completed_at": iso(r["completed_at"]), "duration_ms": r["duration_ms"], "token_source": r["token_source"],
                 "prompt_tokens": r["prompt_tokens"], "completion_tokens": r["completion_tokens"],
                 "input_sha256": None, "system_prompt": None, "user_prompt": None}
        if r["status"] == "SUCCESS":
            entry.update(status="SUCCESS", output_text=r["raw_output"], error_category=None, error_message=None)
        else:
            entry.update(status="ERROR", output_text=None, error_category=r["error_category"], error_message=r["error_message"])
        calls.append(entry)

    # Recover the order the ORIGINAL auditor saw claims in: the original code sorted claims by (created_at, id), both persisted.
    # Creation index k = k-th claim proposed by the extractor (batches in order, claims in array order).
    proposed = []
    for c in calls:
        if c["agent"] == "CLAIM_EXTRACTOR" and c["status"] == "SUCCESS":
            for item in json.loads(c["output_text"])["claims"]:
                proposed.append((item["claim_text"], item["exact_quote"]))
    db_claims = list(con.execute("select id, claim_text, submitted_quote, created_at from claims where run_id=? order by created_at, id", (a.run_id,)))
    if len(db_claims) != len(proposed):
        print(f"claims in DB ({len(db_claims)}) != claims proposed in recorded outputs ({len(proposed)}); refusing", file=sys.stderr)
        return 2
    index_of: dict[tuple[str, str], int] = {}
    for k, key in enumerate(proposed, 1):
        if key in index_of:
            print("two proposed claims share text and quote; creation index is ambiguous; refusing", file=sys.stderr)
            return 2
        index_of[key] = k
    try:
        claim_order = [index_of[(r["claim_text"], r["submitted_quote"])] for r in db_claims]
    except KeyError:
        print("a stored claim does not match any recorded model output; refusing", file=sys.stderr)
        return 2
    stages = {r["stage"]: r["detail"] for r in con.execute("select stage, detail from pipeline_stages where run_id=? and revision=1", (a.run_id,))}
    n_ok = sum(1 for c in calls if c["status"] == "SUCCESS" and c["agent"] == "CLAIM_EXTRACTOR")
    n_fail = sum(1 for c in calls if c["status"] == "ERROR" and c["agent"] == "CLAIM_EXTRACTOR")
    by = lambda q, *p: [tuple(x) for x in con.execute(q, p)]  # noqa: E731
    card = con.execute("select validation_report_json from battlecards where run_id=? and revision=1", (a.run_id,)).fetchone()
    report = json.loads(card["validation_report_json"]) if card else {}
    outcome = {
        "claims_total": by("select count(*) from claims where run_id=?", a.run_id)[0][0],
        "claims_by_validation_status": {k: v for k, v in by("select validation_status, count(*) from claims where run_id=? group by 1", a.run_id)},
        "valid_claims_by_epistemic_status": {k: v for k, v in by("select epistemic_status, count(*) from claims where run_id=? and validation_status='VALID' group by 1", a.run_id)},
        "conflicts": by("select count(*) from conflicts where run_id=? and validation_status='VALID'", a.run_id)[0][0],
        "battlecard_items_kept": report.get("kept_items"), "battlecard_items_quarantined": report.get("quarantined_count"),
        "auditor_rejections": len(report.get("auditor_rejections", [])),
    }
    fixture = build_fixture(
        replay_id=a.replay_id, title=f"{manifest['title']}: extracted from persisted run {a.run_id[:8]} (prompts were not stored)",
        snapshot_id=run["snapshot_id"], manifest=manifest,
        founder={k: run[k] for k in ("product_name", "product_description", "target_customer", "positioning_hypothesis")},
        origin=ReplayOrigin(kind="EXTRACTED_FROM_PERSISTED_RUN", recorded_at=calls[-1]["completed_at"], original_research_id=a.run_id, input_recorded=False,
                            notes=("Extracted verbatim from the agent_runs table of the run that produced it. Model text, token counts (runtime-reported), durations, "
                                   "error messages and order are original. NOT recorded: the prompts, so prompt identity cannot be verified on replay. "
                                   "started_at of a call is the persisted completion time minus the persisted duration. "
                                   "The two failed extraction calls are recorded failures (out-of-memory while loading the model, caused by other programs "
                                   "running at the time); replay reproduces them, so a replay of this fixture is a PARTIAL analysis.")),
        recorded_with=ReplayModelInfo(provider="ollama_local", model=rows[0]["model_name"], ollama_version=a.ollama_version, model_digest=a.model_digest,
                                      parameters={"temperature": 0, "seed": 7, "num_ctx": 8192, "num_predict": 2500}, prompt_version=a.prompt_version,
                                      hardware_note="CPU only (Intel Iris Xe, no GPU), ~19.7 GB RAM; digest/version observed on the same machine, not stored per call"),
        calls=calls,
        coverage={"status": "PARTIAL", "extraction_calls_total": n_ok + n_fail, "extraction_calls_ok": n_ok, "extraction_calls_failed": n_fail,
                  "claim_extraction_stage_detail": stages.get("CLAIM_EXTRACTION")},
        expected_outcome=outcome, claim_order=claim_order)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(fixture, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {out} ({len(calls)} calls, {n_ok} ok extraction, {n_fail} failed extraction)")
    print(json.dumps(outcome, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
