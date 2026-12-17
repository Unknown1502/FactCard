import json

import httpx

from app.agents.llm import LLMError, OllamaClient, inline_schema
from app.agents.runner import run_structured
from app.agents.schemas import ClaimExtractionOutput
from app.core.config import Settings


def stream(*objs):
    return "\n".join(json.dumps(o) for o in objs).encode()


def client(handler):
    return OllamaClient(Settings(ollama_base_url="http://ollama.test"), transport=httpx.MockTransport(handler))


def test_streams_json_and_records_runtime_reported_tokens():
    def h(req):
        body = json.loads(req.content)
        assert body["format"]["type"] == "object" and "$ref" not in json.dumps(body["format"])  # schema inlined for structured output
        assert body["options"]["temperature"] == 0 and body["stream"] is True
        return httpx.Response(200, content=stream({"message": {"content": '{"claims":'}, "done": False}, {"message": {"content": '[],"missing_information":[]}'}, "done": False},
                                                  {"done": True, "prompt_eval_count": 321, "eval_count": 12, "done_reason": "stop"}))
    parsed, rec = run_structured(client(h), "CLAIM_EXTRACTOR", "b1", "sys", "user", ClaimExtractionOutput)
    assert parsed is not None and rec.status == "SUCCESS" and rec.prompt_tokens == 321 and rec.completion_tokens == 12 and rec.token_source == "RUNTIME_REPORTED"


def test_missing_token_counts_are_reported_as_unavailable_not_invented():
    h = lambda req: httpx.Response(200, content=stream({"message": {"content": '{"claims":[]}'}, "done": True}))  # noqa: E731
    parsed, rec = run_structured(client(h), "A", "l", "s", "u", ClaimExtractionOutput)
    assert parsed is not None and rec.prompt_tokens is None and rec.token_source == "UNAVAILABLE"


def test_invalid_json_gets_one_repair_attempt():
    calls = []

    def h(req):
        calls.append(json.loads(req.content)["messages"][1]["content"])
        text = "not json" if len(calls) == 1 else '{"claims":[]}'
        return httpx.Response(200, content=stream({"message": {"content": text}, "done": True, "prompt_eval_count": 1, "eval_count": 1}))
    parsed, rec = run_structured(client(h), "A", "l", "s", "u", ClaimExtractionOutput)
    assert parsed is not None and rec.attempts == 2 and "could not be used" in calls[1] and rec.prompt_tokens == 2


def test_persistent_schema_violation_fails_without_fabrication():
    h = lambda req: httpx.Response(200, content=stream({"message": {"content": '{"claims":[{"claim_text":"x"}]}'}, "done": True}))  # noqa: E731
    parsed, rec = run_structured(client(h), "A", "l", "s", "u", ClaimExtractionOutput)
    assert parsed is None and rec.status == "FAILED" and rec.error_category == "SCHEMA_VIOLATION" and rec.attempts == 2


def test_model_not_found_and_unreachable_are_distinct():
    parsed, rec = run_structured(client(lambda r: httpx.Response(404, json={"error": "model not found"})), "A", "l", "s", "u", ClaimExtractionOutput)
    assert rec.error_category == "MODEL_NOT_FOUND" and "ollama pull" in rec.error_message

    def boom(req):
        raise httpx.ConnectError("refused", request=req)
    parsed, rec = run_structured(client(boom), "A", "l", "s", "u", ClaimExtractionOutput)
    assert rec.error_category == "OLLAMA_UNREACHABLE" and rec.attempts == 1


def test_runtime_info_reports_missing_model():
    def h(req):
        if req.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "other:7b"}]})
        return httpx.Response(200, json={"version": "0.5.0"})
    info = client(h).runtime_info()
    assert info.reachable and not info.model_available and "ollama pull qwen2.5:7b-instruct" in info.detail


def test_inline_schema_has_no_refs():
    s = inline_schema(ClaimExtractionOutput.model_json_schema())
    assert "$defs" not in s and "$ref" not in json.dumps(s)


def test_no_hosted_provider_referenced_in_runtime_code():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1] / "app"
    banned = ["api.openai.com", "api.anthropic.com", "generativelanguage.googleapis", "api.groq.com", "openai.", "import anthropic"]
    for f in root.rglob("*.py"):
        text = f.read_text(encoding="utf-8").lower()
        for b in banned:
            assert b not in text, f"{b} found in {f}"


MEM = b'{"error":"llama-server process has terminated: exit status 1: ggml_backend_cpu_buffer_type_alloc_buffer: failed to allocate buffer of size 3121348608"}'


def test_memory_pressure_is_classified_retried_with_exponential_backoff_and_reported():
    calls, events, slept = [], [], []

    def h(req):
        calls.append(1)
        if len(calls) < 3:
            return httpx.Response(500, content=MEM)
        return httpx.Response(200, content=stream({"message": {"content": '{"claims":[]}'}, "done": True, "prompt_eval_count": 5, "eval_count": 2}))
    c = client(h)
    c._sleep = slept.append
    c.on_retry = events.append
    parsed, rec = run_structured(c, "A", "l", "s", "u", ClaimExtractionOutput)
    assert parsed is not None and len(calls) == 3 and slept == [15.0, 30.0] and rec.retries == 2
    assert [e["attempt"] for e in events if e] == [1, 2] and events[-1] is None  # "retrying" is shown, then cleared
    assert all(e["category"] == "RESOURCE_EXHAUSTED" and e["of"] == 3 for e in events if e)


def test_persistent_memory_error_gives_up_after_bounded_attempts_with_actionable_message():
    calls, slept = [], []

    def h(req):
        calls.append(1)
        return httpx.Response(500, content=MEM)
    c = client(h)
    c._sleep = slept.append
    parsed, rec = run_structured(c, "A", "l", "s", "u", ClaimExtractionOutput)
    assert parsed is None and rec.error_category == "RESOURCE_EXHAUSTED" and len(calls) == 4 and slept == [15.0, 30.0, 60.0] and rec.retries == 3
    assert "ran out of memory" in rec.error_message and "OLLAMA_NUM_CTX" in rec.error_message


def test_backoff_is_capped_and_non_transient_errors_are_not_retried():
    c = OllamaClient(Settings(ollama_base_url="http://ollama.test", ollama_max_retries=5, ollama_retry_max_seconds=40),
                     transport=httpx.MockTransport(lambda r: httpx.Response(500, content=b'{"error":"boom"}')))
    slept = []
    c._sleep = slept.append
    parsed, rec = run_structured(c, "A", "l", "s", "u", ClaimExtractionOutput)
    assert rec.error_category == "RUNTIME_ERROR" and slept == [15.0, 30.0, 40.0, 40.0, 40.0]

    def refuse(req):
        raise httpx.ConnectError("no")
    c2 = client(refuse)
    c2._sleep = lambda s: (_ for _ in ()).throw(AssertionError("must not sleep"))
    parsed, rec = run_structured(c2, "A", "l", "s", "u", ClaimExtractionOutput)
    assert rec.error_category == "OLLAMA_UNREACHABLE" and rec.retries == 0


def test_only_one_model_call_runs_at_a_time_across_threads():
    import threading
    import time
    from app.agents import llm as llm_mod
    llm_mod._gate = None  # fresh gate for this test
    active, peak, lock = [0], [0], threading.Lock()

    def h(req):
        with lock:
            active[0] += 1
            peak[0] = max(peak[0], active[0])
        time.sleep(0.05)
        with lock:
            active[0] -= 1
        return httpx.Response(200, content=stream({"message": {"content": '{"claims":[]}'}, "done": True, "prompt_eval_count": 1, "eval_count": 1}))
    c = client(h)
    ts = [threading.Thread(target=lambda: run_structured(c, "A", "l", "s", "u", ClaimExtractionOutput)) for _ in range(4)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert peak[0] == 1
    llm_mod._gate = None
