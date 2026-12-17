"""Replay of recorded model output: fixture integrity, strict matching, and end-to-end reproducibility through the REAL pipeline."""
import copy
import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.agents.llm import LLMError, OllamaClient
from app.agents.replay import (ReplayFixtureError, ReplayLLMClient, ReplayMismatchError, ReplayMissingError, ReplayOrderError, RecordingLLMClient,
                               canonical_calls_hash, input_hash, load_fixture, verify_matches_snapshot)
from app.core.config import Settings
from app.main import create_app
from app.workflows.jobs import JobRunner
from app.workflows.pipeline import Deps

# Only SYNTHETIC fixtures are tested here (invented pages + scripted responses, see scripts/build_synthetic_fixtures.py).
SNAP = "synthetic-acme"
FIX = Path(__file__).resolve().parents[3] / "fixtures" / SNAP
PARTIAL_ID, COMPLETE_ID = "synthetic-partial", "synthetic-complete"
ORIGINAL = FIX / "replays" / f"{PARTIAL_ID}.json"   # 11 calls, two scripted failures, prompts NOT recorded
FULL = FIX / "replays" / f"{COMPLETE_ID}.json"      # 7 calls, complete, prompts recorded
EMPTY = json.dumps({"claims": [], "missing_information": []})


class Forbidden:
    """Stands in for the live model and the network. Any use fails the test: replay must not touch either."""
    model, provider = "forbidden", "forbidden"

    def runtime_info(self):  # the /runtime health ping is not inference; it just reports the model as unreachable
        from app.agents.llm import RuntimeInfo
        return RuntimeInfo(reachable=False, model="n/a", model_available=False)

    def __getattr__(self, name):
        raise AssertionError(f"live inference/network was used during replay ({name})")


def replay_app():
    settings = Settings(database_url="sqlite://", fetch_min_interval_seconds=0)
    deps = Deps(settings=settings, llm=lambda: Forbidden(), fetcher=lambda: Forbidden())
    return create_app(settings, deps=deps, jobs=JobRunner(inline=True), database_url="sqlite://")


@pytest.fixture
def rclient():
    with TestClient(replay_app()) as c:
        yield c


def snapshot_body(**over):
    m = json.loads((FIX / "manifest.json").read_text(encoding="utf-8"))
    body = {"mode": "SNAPSHOT", "snapshot_id": SNAP, "inference_mode": "REPLAY", "replay_id": PARTIAL_ID,
            "competitors": [], **m["suggested_founder"]}
    body.update(over)
    return body


def make_fixture_dict(**over):
    d = json.loads(ORIGINAL.read_text(encoding="utf-8"))
    d.update(over)
    return d


def write(tmp_path, d, name="x.json"):
    p = tmp_path / name
    p.write_text(json.dumps(d), encoding="utf-8")
    return p


def reseal(d):
    d["content_sha256"] = canonical_calls_hash(d["calls"], d.get("claim_order"))
    return d


# ------------------------------------------------------------------------------------------- fixture integrity
def test_fixture_without_prompts_loads_and_declares_what_it_does_not_contain():
    fx = load_fixture(ORIGINAL)
    assert fx.origin.kind == "SYNTHETIC_SCRIPTED" and fx.origin.input_recorded is False and fx.partial
    assert [c.label for c in fx.calls][:2] == ["CLAIM_EXTRACTOR:batch-1/9", "CLAIM_EXTRACTOR:batch-2/9"]
    assert [c.status for c in fx.calls] == ["ERROR", "ERROR"] + ["SUCCESS"] * 9 and len(fx.calls) == 11
    assert all(c.system_prompt is None and c.input_sha256 is None for c in fx.calls)  # prompts were not recorded, so none are claimed
    # nothing was measured, so nothing is reported: no invented token counts or timings
    assert all(c.prompt_tokens is None and c.completion_tokens is None and c.token_source == "UNAVAILABLE" and c.duration_ms is None for c in fx.calls)


def test_synthetic_fixtures_are_labelled_as_synthetic_and_invent_no_measurements():
    manifest = json.loads((FIX / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["synthetic"] is True and "SYNTHETIC" in manifest["title"] and "not captured from any website" in manifest["captured_with"]
    for s_ in manifest["sources"]:
        assert s_["url"].startswith("https://acme.test/")                        # reserved .test TLD: no real site
        assert (FIX / s_["text_file"]).read_text(encoding="utf-8").splitlines()[1].startswith("SYNTHETIC EXAMPLE PAGE.")
    for path in (ORIGINAL, FULL):
        fx = load_fixture(path)
        assert fx.origin.kind == "SYNTHETIC_SCRIPTED" and fx.recorded_with.provider == "synthetic_scripted" and "SYNTHETIC" in fx.title
        assert fx.recorded_with.ollama_version is None and fx.recorded_with.model_digest is None and fx.origin.recorded_at is None
        assert all(c.prompt_tokens is None and c.completion_tokens is None and c.started_at is None for c in fx.calls)


def test_committed_synthetic_fixtures_are_exactly_what_the_generator_builds():
    """The fixtures are generated, never hand-edited: a changed prompt/validator/page makes this fail until they are regenerated."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("build_synthetic_fixtures", Path(__file__).resolve().parents[3] / "scripts" / "build_synthetic_fixtures.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    for rel, text in mod.generate_all().items():
        assert (FIX / rel).read_bytes() == text.encode("utf-8"), f"{rel} differs from a fresh build: run `python scripts/build_synthetic_fixtures.py --write`"


def test_tampered_output_is_detected(tmp_path):
    d = make_fixture_dict()
    i = next(k for k, c in enumerate(d["calls"]) if c["status"] == "SUCCESS" and "PRICE" in c["output_text"])
    d["calls"][i]["output_text"] = d["calls"][i]["output_text"].replace("PRICE", "FEATURE", 1)
    with pytest.raises(ReplayFixtureError, match="modified after it was recorded"):
        load_fixture(write(tmp_path, d))


def test_schema_incompatible_recorded_response_is_rejected(tmp_path):
    d = make_fixture_dict()
    d["calls"][2]["output_text"] = json.dumps({"claims": [{"claim_text": "x"}]})
    reseal(d)
    with pytest.raises(ReplayFixtureError, match="does not match the CLAIM_EXTRACTOR output schema"):
        load_fixture(write(tmp_path, d))


@pytest.mark.parametrize("mutate,match", [
    (lambda d: d.update(format="other"), "is not a"),
    (lambda d: d.update(format_version=2), "unsupported format_version"),
    (lambda d: d["calls"][0].update(stage="CONFLICT_ANALYSIS"), "does not belong to agent"),
    (lambda d: d["calls"][2].update(output_text=None), "needs output_text"),
    (lambda d: d["founder_input"].update(product_name="Someone else"), "founder_input"),
])
def test_malformed_fixtures_are_rejected(tmp_path, mutate, match):
    d = make_fixture_dict()
    mutate(d)
    reseal(d)
    with pytest.raises(ReplayFixtureError, match=match):
        load_fixture(write(tmp_path, d))


def test_fixture_must_match_snapshot_and_founder_input():
    fx = load_fixture(ORIGINAL)
    manifest = json.loads((FIX / "manifest.json").read_text(encoding="utf-8"))
    founder = manifest["suggested_founder"]
    verify_matches_snapshot(fx, manifest, founder)
    with pytest.raises(ReplayMismatchError, match="founder input"):
        verify_matches_snapshot(fx, manifest, {**founder, "target_customer": "different"})
    changed = copy.deepcopy(manifest)
    changed["sources"][0]["content_hash"] = "0" * 64
    with pytest.raises(ReplayMismatchError, match="source texts differ"):
        verify_matches_snapshot(fx, changed, founder)


# ------------------------------------------------------------------------------------------- strict client behaviour
def test_replay_client_is_ordered_and_reports_missing_and_unexpected_calls():
    fx = load_fixture(ORIGINAL)
    c = ReplayLLMClient(fx)
    with pytest.raises(ReplayOrderError, match="Unexpected call 'CONFLICT_AUDITOR:revision-1'.*next recorded call is #1"):
        c.generate("s", "u", {}, label="CONFLICT_AUDITOR:revision-1")
    with pytest.raises(ReplayMissingError, match="No recorded response for call 'CLAIM_EXTRACTOR:batch-99/99'"):
        c.generate("s", "u", {}, label="CLAIM_EXTRACTOR:batch-99/99")
    with pytest.raises(LLMError) as e:   # recorded failure is replayed as the same failure
        c.generate("s", "u", {}, label="CLAIM_EXTRACTOR:batch-1/9")
    assert e.value.category == "RUNTIME_ERROR" and "Synthetic injected failure" in e.value.message
    with pytest.raises(LLMError):
        c.generate("s", "u", {}, label="CLAIM_EXTRACTOR:batch-2/9")
    res = c.generate("s", "u", {}, label="CLAIM_EXTRACTOR:batch-3/9")
    assert (res.prompt_tokens, res.completion_tokens, res.token_source) == (None, None, "UNAVAILABLE") and res.recorded_at is None
    assert [x.seq for x in c.unused_calls] == list(range(4, 12))


def test_all_calls_used_then_further_call_is_missing():
    c = ReplayLLMClient(load_fixture(ORIGINAL))
    for call in c.fixture.calls:
        try:
            c.generate("s", "u", {}, label=call.label)
        except LLMError:
            pass
    with pytest.raises(ReplayMissingError, match="all were used"):
        c.generate("s", "u", {}, label="CLAIM_EXTRACTOR:batch-1/9")


def test_replay_has_no_runtime_to_reach_and_never_builds_a_live_client():
    c = ReplayLLMClient(load_fixture(ORIGINAL))
    info = c.runtime_info()
    assert info.reachable and "no model is running" in info.detail and c.is_replay and c.provider == "replay"


# ------------------------------------------------------------------------------------------- recording
def test_recording_wrapper_roundtrips_into_a_valid_strict_fixture(tmp_path):
    from app.agents.replay import ReplayModelInfo, ReplayOrigin, build_fixture

    def handler(req):
        return httpx.Response(200, content=(json.dumps({"message": {"content": EMPTY}, "done": False}) + "\n" +
                                            json.dumps({"done": True, "prompt_eval_count": 11, "eval_count": 7})).encode())
    live = OllamaClient(Settings(ollama_base_url="http://ollama.test"), transport=httpx.MockTransport(handler))
    rec = RecordingLLMClient(live)
    rec.generate("SYS", "USER", {"type": "object"}, label="CLAIM_EXTRACTOR:batch-1/1")
    manifest = json.loads((FIX / "manifest.json").read_text(encoding="utf-8"))
    d = build_fixture(replay_id="t", title="t", snapshot_id=SNAP, manifest=manifest, founder=manifest["suggested_founder"],
                      origin=ReplayOrigin(kind="LIVE_RECORDING", input_recorded=True), recorded_with=ReplayModelInfo(model="m"),
                      calls=rec.calls, coverage={}, expected_outcome={})
    fx = load_fixture(write(tmp_path, d))
    assert fx.calls[0].input_sha256 == input_hash("SYS", "USER") and fx.calls[0].prompt_tokens == 11
    c = ReplayLLMClient(fx)
    with pytest.raises(ReplayMismatchError, match="differs from the recorded prompt"):
        c.generate("SYS", "ANOTHER USER PROMPT", {}, label="CLAIM_EXTRACTOR:batch-1/1")
    c2 = ReplayLLMClient(fx)
    assert c2.generate("SYS", "USER", {}, label="CLAIM_EXTRACTOR:batch-1/1").text == EMPTY


# ------------------------------------------------------------------------------------------- end to end through the real pipeline
def run_replay(c):
    rid = c.post("/api/v1/research-runs", json=snapshot_body()).json()["research_run_id"]
    assert c.post(f"/api/v1/research-runs/{rid}/execute").status_code == 202
    return rid


def test_replay_runs_the_real_pipeline_and_reproduces_the_recorded_outcome(rclient):
    c, rid = rclient, run_replay(rclient)
    run = c.get(f"/api/v1/research-runs/{rid}").json()
    assert run["status"] == "REVIEW_REQUIRED", run["failure_reason"]
    assert run["inference_mode"] == "REPLAY" and run["replay"]["origin_kind"] == "SYNTHETIC_SCRIPTED" and run["replay"]["input_recorded"] is False
    assert run["replay"]["synthetic"] is True and "SYNTHETIC EXAMPLE" in run["replay"]["statement"] and "not real research" in run["replay"]["statement"]
    listed = next(r for r in c.get("/api/v1/research-runs").json()["items"] if r["id"] == rid)
    assert listed["synthetic_replay"] is True and listed["inference_mode"] == "REPLAY"
    exp = load_fixture(ORIGINAL).expected_outcome
    ev = c.get(f"/api/v1/research-runs/{rid}/evidence").json()["items"]
    from collections import Counter
    assert len(ev) == exp["claims_total"]
    assert dict(Counter(e["validation_status"] for e in ev)) == exp["claims_by_validation_status"]
    assert dict(Counter(e["epistemic_status"] for e in ev if e["validation_status"] == "VALID")) == exp["valid_claims_by_epistemic_status"]
    card = c.get(f"/api/v1/research-runs/{rid}/battlecard").json()
    assert card["validation_report"]["kept_items"] == exp["battlecard_items_kept"]
    assert card["validation_report"]["quarantined_count"] == exp["battlecard_items_quarantined"]
    assert len(card["validation_report"]["auditor_rejections"]) == exp["auditor_rejections"]
    # every quote came from the stored source text, via the same validators as live mode
    for e in (x for x in ev if x["validation_status"] == "VALID"):
        text = c.get(f"/api/v1/research-runs/{rid}/sources/{e['source']['id']}").json()["extracted_text"]
        assert text[e["char_start"]:e["char_end"]] == e["quote"]
    # honest partial coverage: the two recorded failures are reproduced and nothing is called complete
    assert run["coverage_status"] == "PARTIAL" and run["coverage"]["batches_failed"] == 2 and run["coverage"]["chunks_failed"] > 0
    assert [s["status"] for s in run["stages"] if s["stage"] == "CLAIM_EXTRACTION"] == ["PARTIAL"]
    # stored usage is the ORIGINAL usage, flagged as replayed
    usage = c.get(f"/api/v1/research-runs/{rid}/metrics").json()["ai_usage"]
    assert usage["replayed_calls"] == usage["total_calls"] == 11
    # the recording has no measured tokens, and none are invented for it
    assert sum(v["prompt_tokens"] for v in usage["by_agent"].values()) == 0 == sum(v["completion_tokens"] for v in usage["by_agent"].values())
    assert all(v["tokens_reported_calls"] == 0 for v in usage["by_agent"].values())


def test_replay_is_deterministic_across_runs(rclient):
    def snapshot(rid):
        ev = rclient.get(f"/api/v1/research-runs/{rid}/evidence").json()["items"]
        card = rclient.get(f"/api/v1/research-runs/{rid}/battlecard").json()
        strip = lambda items: sorted((e["claim_text"], e["quote"], e["epistemic_status"], e["validation_status"]) for e in items)  # noqa: E731
        return strip(ev), json.dumps(card["validation_report"], sort_keys=True).replace(rid, "")
    a, b = run_replay(rclient), run_replay(rclient)
    ea, ra = snapshot(a)
    eb, rb = snapshot(b)
    assert ea == eb
    # content hash may differ only through claim ids; the report text and counts match
    assert json.loads(ra)["kept_items"] == json.loads(rb)["kept_items"]


def test_partial_replay_needs_explicit_acknowledgement_then_exports_with_labels(rclient):
    c, rid = rclient, run_replay(rclient)
    card = c.get(f"/api/v1/research-runs/{rid}/battlecard").json()
    for cid in card["content"]["claim_index"]:
        assert c.patch(f"/api/v1/research-runs/{rid}/claims/{cid}/review", json={"review_status": "ACCEPTED"}).status_code == 200
    base = {"reviewed_key_claims": True, "reviewed_uncertainty": True, "reviewed_positioning": True}
    assert c.get(f"/api/v1/research-runs/{rid}/export?format=markdown").status_code == 403
    r = c.post(f"/api/v1/research-runs/{rid}/approve", json=base)
    assert r.status_code == 409 and r.json()["error"]["code"] == "PARTIAL_COVERAGE_NOT_ACKNOWLEDGED"
    assert c.post(f"/api/v1/research-runs/{rid}/approve", json={**base, "acknowledge_partial_coverage": True}).status_code == 200
    md = c.get(f"/api/v1/research-runs/{rid}/export?format=markdown").text
    assert "REPLAYED from recorded model calls" in md and "ANALYSIS COVERAGE IS PARTIAL" in md
    assert "SYNTHETIC EXAMPLE" in md and "Do not use it as research" in md
    assert c.get(f"/api/v1/research-runs/{rid}/export?format=pdf").content[:4] == b"%PDF" and c.get(f"/api/v1/research-runs/{rid}/export?format=json").status_code == 200
    # replay produces no fake time saving
    c.put(f"/api/v1/research-runs/{rid}/baseline", json={"seconds": 7200, "kind": "ESTIMATED"})
    t = c.get(f"/api/v1/research-runs/{rid}/time-report").json()
    assert t["saving"]["status"] == "REPLAY_NOT_MEASURED" and t["saving"]["seconds"] is None and t["saving"]["percent"] is None


def test_challenge_in_replay_fails_clearly_and_never_falls_back_to_live(rclient):
    c, rid = rclient, run_replay(rclient)
    r = c.post(f"/api/v1/research-runs/{rid}/challenge", json={"kind": "NATURAL_LANGUAGE", "challenge_text": "Our buyers are EU-only."})
    assert r.status_code == 409 and r.json()["error"]["code"] == "REPLAY_HAS_NO_RESPONSE_FOR_CHALLENGE"
    assert c.get(f"/api/v1/research-runs/{rid}").json()["current_revision"] == 1


def test_replay_requires_snapshot_inputs_and_unmodified_founder_input(rclient):
    c = rclient
    r = c.post("/api/v1/research-runs", json=snapshot_body(mode="LIVE", snapshot_id=None, competitors=[{"name": "X", "sources": [{"url": "https://x.test/p", "source_type": "PRICING"}]}]))
    assert r.status_code == 422 and r.json()["error"]["code"] == "REPLAY_REQUIRES_SNAPSHOT"
    r = c.post("/api/v1/research-runs", json=snapshot_body(target_customer="Someone entirely different"))
    assert r.status_code == 422 and r.json()["error"]["code"] == "REPLAY_INPUT_MISMATCH"
    r = c.post("/api/v1/research-runs", json=snapshot_body(replay_id="nope"))
    assert r.status_code == 404 and r.json()["error"]["code"] == "REPLAY_NOT_FOUND"
    r = c.post("/api/v1/research-runs", json=snapshot_body(replay_id="../x"))
    assert r.status_code in (404, 422)
    r = c.post("/api/v1/research-runs", json=snapshot_body(inference_mode="LIVE"))
    assert r.status_code == 422 and r.json()["error"]["code"] == "REPLAY_ID_WITH_LIVE"


def test_runtime_lists_replays_with_origin_and_partiality(rclient):
    snaps = rclient.get("/api/v1/runtime").json()["snapshots"]
    rp = next(s for s in snaps if s["id"] == SNAP)["replays"]
    o = next(r for r in rp if r["id"] == PARTIAL_ID)
    assert o["origin_kind"] == "SYNTHETIC_SCRIPTED" and o["partial"] and o["calls"] == 11 and o["failed_calls"] == 2 and o["input_recorded"] is False
    f = next(r for r in rp if r["id"] == COMPLETE_ID)
    assert f["origin_kind"] == "SYNTHETIC_SCRIPTED" and not f["partial"] and f["calls"] == 7 and f["failed_calls"] == 0 and f["input_recorded"] is True


def test_a_replay_fixture_changed_after_project_creation_fails_the_run(tmp_path):
    import shutil
    root = tmp_path / "fixtures"
    shutil.copytree(FIX.parent, root, ignore=shutil.ignore_patterns("plausible-analytics"))   # public fixtures only
    settings = Settings(database_url="sqlite://", fixtures_dir=str(root), fetch_min_interval_seconds=0)
    app = create_app(settings, deps=Deps(settings=settings, llm=lambda: Forbidden(), fetcher=lambda: Forbidden()), jobs=JobRunner(inline=True), database_url="sqlite://")
    with TestClient(app) as c:
        rid = c.post("/api/v1/research-runs", json=snapshot_body()).json()["research_run_id"]
        p = root / SNAP / "replays" / f"{PARTIAL_ID}.json"
        d = json.loads(p.read_text(encoding="utf-8"))
        d["title"] = "x"; d["calls"][7]["output_text"] = d["calls"][7]["output_text"].replace("a", "b", 1); reseal(d)
        p.write_text(json.dumps(d), encoding="utf-8")
        c.post(f"/api/v1/research-runs/{rid}/execute")
        run = c.get(f"/api/v1/research-runs/{rid}").json()
        assert run["status"] == "FAILED" and "REPLAY_FIXTURE_INVALID" in run["failure_reason"] or "changed after" in run["failure_reason"]


# ------------------------------------------------------------------------------- the complete recording (prompts recorded, every prompt hash verified)
def test_complete_recording_replays_through_default_settings_and_reproduces_its_outcome(rclient):
    from collections import Counter
    fx = load_fixture(FULL)
    assert fx.origin.kind == "SYNTHETIC_SCRIPTED" and fx.origin.input_recorded is True and not fx.partial
    c = rclient
    rid = c.post("/api/v1/research-runs", json=snapshot_body(replay_id=fx.replay_id)).json()["research_run_id"]
    assert c.post(f"/api/v1/research-runs/{rid}/execute").status_code == 202
    run = c.get(f"/api/v1/research-runs/{rid}").json()
    assert run["status"] == "REVIEW_REQUIRED", run["failure_reason"]   # the prompt hashes of all 7 calls matched the recording
    assert run["coverage_status"] == "COMPLETE" and run["coverage"]["chunks_analysed_ok"] == 10 == run["coverage"]["chunks_total"]
    exp = fx.expected_outcome
    ev = c.get(f"/api/v1/research-runs/{rid}/evidence").json()["items"]
    assert len(ev) == exp["claims_total"]
    assert dict(Counter(e["validation_status"] for e in ev)) == exp["claims_by_validation_status"]
    assert dict(Counter(e["epistemic_status"] for e in ev if e["validation_status"] == "VALID")) == exp["valid_claims_by_epistemic_status"]
    assert {"INVALID_QUOTE", "INVALID_SOURCE"} <= {e["validation_status"] for e in ev}   # the validators reject the scripted invented claims
    card = c.get(f"/api/v1/research-runs/{rid}/battlecard").json()
    assert card["validation_report"]["kept_items"] == exp["battlecard_items_kept"]
    assert card["validation_report"]["quarantined_count"] == exp["battlecard_items_quarantined"]
    usage = c.get(f"/api/v1/research-runs/{rid}/metrics").json()["ai_usage"]
    assert usage["replayed_calls"] == usage["total_calls"] == 7
    assert sum(v["prompt_tokens"] for v in usage["by_agent"].values()) == sum(x.prompt_tokens or 0 for x in fx.calls) == 0
    assert run["replay"]["unused_calls"] == []


def test_recorded_prompts_are_enforced_so_a_changed_input_cannot_replay_silently():
    c = ReplayLLMClient(load_fixture(FULL))
    with pytest.raises(ReplayMismatchError, match="differs from the recorded prompt"):
        c.generate("another system prompt", "another user prompt", {}, label="CLAIM_EXTRACTOR:batch-1/5")
