"""Local LLM runtime (Ollama). The only model provider in FactCard.

Equal Access policy: open-weight model served locally by Ollama. No hosted / paid inference
provider is referenced anywhere in this module or the rest of the runtime.
"""
from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass
from typing import Callable, Protocol

import httpx

from app.core.config import Settings
from app.core.logging import get_logger

log = get_logger("llm")


_MEMORY_MARKERS = ("failed to allocate", "unable to allocate", "out of memory", "insufficient memory", "not enough memory", "cannot allocate")
_gate_lock = threading.Lock()
_gate: threading.BoundedSemaphore | None = None


def inference_gate(limit: int) -> threading.BoundedSemaphore:
    """One process-wide gate so that background jobs for different projects cannot run model calls concurrently."""
    global _gate
    with _gate_lock:
        if _gate is None:
            _gate = threading.BoundedSemaphore(max(1, limit))
        return _gate


def classify_runtime_error(message: str) -> str:
    low = message.lower()
    return "RESOURCE_EXHAUSTED" if any(m in low for m in _MEMORY_MARKERS) else "RUNTIME_ERROR"


class LLMError(Exception):
    """category: OLLAMA_UNREACHABLE | MODEL_NOT_FOUND | TIMEOUT | RUNTIME_ERROR | RESOURCE_EXHAUSTED (memory pressure) | EMPTY_OUTPUT"""

    def __init__(self, category: str, message: str, retries: int = 0):
        super().__init__(message)
        self.category, self.message, self.retries = category, message, retries


@dataclass
class LLMResult:
    text: str
    model: str
    prompt_tokens: int | None
    completion_tokens: int | None
    token_source: str  # RUNTIME_REPORTED | UNAVAILABLE
    duration_ms: int
    done_reason: str | None = None
    retries: int = 0              # transient-error retries that preceded this successful result
    recorded_at: str | None = None  # replay only: ISO timestamp the output was originally produced


@dataclass
class RuntimeInfo:
    reachable: bool
    model: str
    model_available: bool
    ollama_version: str | None = None
    model_digest: str | None = None
    model_license: str | None = None
    parameter_size: str | None = None
    quantization: str | None = None
    family: str | None = None
    detail: str | None = None


class LLMClient(Protocol):
    model: str
    provider: str

    def generate(self, system: str, user: str, schema: dict, *, label: str = "") -> LLMResult: ...
    def runtime_info(self) -> RuntimeInfo: ...


def inline_schema(schema: dict) -> dict:
    """Resolve $ref/$defs so the schema can be passed as an Ollama structured-output `format`."""
    defs = schema.get("$defs", {})

    def walk(node):
        if isinstance(node, dict):
            if "$ref" in node:
                return walk(defs[node["$ref"].split("/")[-1]])
            return {k: walk(v) for k, v in node.items() if k not in ("$defs", "title")}
        if isinstance(node, list):
            return [walk(v) for v in node]
        return node

    return walk(schema)


class OllamaClient:
    provider = "ollama_local"

    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None):
        self.s = settings
        self.model = settings.ollama_model
        self._transport = transport

    def _client(self, read_timeout: float) -> httpx.Client:
        return httpx.Client(base_url=self.s.ollama_base_url.rstrip("/"), transport=self._transport, trust_env=False,
                            timeout=httpx.Timeout(read_timeout, connect=self.s.ollama_connect_timeout_seconds))

    # ------------------------------------------------------------------ health / provenance
    def runtime_info(self) -> RuntimeInfo:
        info = RuntimeInfo(reachable=False, model=self.model, model_available=False)
        try:
            with self._client(10) as c:
                tags = c.get("/api/tags")
                tags.raise_for_status()
                info.reachable = True
                names = {m.get("name") for m in tags.json().get("models", [])}
                info.model_available = self.model in names or f"{self.model}:latest" in names
                try:
                    v = c.get("/api/version")
                    info.ollama_version = v.json().get("version") if v.status_code == 200 else None
                except (httpx.HTTPError, ValueError):
                    pass
                if info.model_available:
                    sh = c.post("/api/show", json={"model": self.model})
                    if sh.status_code == 200:
                        data = sh.json()
                        details = data.get("details", {})
                        info.parameter_size = details.get("parameter_size")
                        info.quantization = details.get("quantization_level")
                        info.family = details.get("family")
                        info.model_license = (data.get("license") or "").strip()[:400] or None
                        info.model_digest = data.get("digest") or (data.get("model_info") or {}).get("general.file_type")
                    for m in tags.json().get("models", []):
                        if m.get("name") in (self.model, f"{self.model}:latest"):
                            info.model_digest = m.get("digest") or info.model_digest
        except (httpx.HTTPError, ValueError) as exc:
            info.detail = f"Ollama is not reachable at {self.s.ollama_base_url} ({type(exc).__name__})."
            return info
        if not info.model_available:
            info.detail = f"Model '{self.model}' is not installed. Run: ollama pull {self.model}"
        return info

    # ------------------------------------------------------------------------ generation
    _sleep = staticmethod(time.sleep)
    on_retry: Callable[[dict | None], None] | None = None  # the pipeline hooks this to show "retrying" while a call backs off
    RETRYABLE = ("RUNTIME_ERROR", "RESOURCE_EXHAUSTED")

    def generate(self, system: str, user: str, schema: dict, *, label: str = "") -> LLMResult:
        with inference_gate(self.s.ollama_max_concurrent):
            retries = 0
            while True:
                try:
                    res = self._generate_once(system, user, schema, label)
                    res.retries = retries
                    self._report(None)
                    return res
                except LLMError as exc:
                    # Only runtime/memory errors are transient. Unreachable server, missing model, timeout and empty output are not retried.
                    if exc.category not in self.RETRYABLE or retries >= self.s.ollama_max_retries:
                        self._report(None)
                        exc.retries = retries
                        if exc.category == "RESOURCE_EXHAUSTED":
                            exc.message = (f"The model could not be loaded because the machine ran out of memory (after {retries} retr{'y' if retries == 1 else 'ies'}). "
                                           "Close other programs, lower OLLAMA_NUM_CTX, or use a smaller model. Detail: " + exc.message)[:400]
                        raise
                    wait = min(self.s.ollama_retry_base_seconds * (2 ** retries), self.s.ollama_retry_max_seconds)
                    retries += 1
                    log.warning("llm_retry", extra={"label": label, "attempt": retries, "of": self.s.ollama_max_retries, "wait_seconds": wait, "category": exc.category})
                    self._report({"label": label, "attempt": retries, "of": self.s.ollama_max_retries, "wait_seconds": wait, "category": exc.category,
                                  "message": exc.message[:200]})
                    self._sleep(wait)

    def _report(self, info: dict | None) -> None:
        if self.on_retry is not None:
            self.on_retry(info)

    def _generate_once(self, system: str, user: str, schema: dict, label: str) -> LLMResult:
        body = {
            "model": self.model,
            "stream": True,
            "format": schema,
            "keep_alive": "30m",
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "options": {"temperature": self.s.ollama_temperature, "seed": self.s.ollama_seed,
                        "num_ctx": self.s.ollama_num_ctx, "num_predict": self.s.ollama_num_predict},
        }
        started = time.monotonic()
        deadline = started + self.s.ollama_timeout_seconds
        parts: list[str] = []
        final: dict = {}
        try:
            with self._client(self.s.ollama_timeout_seconds) as c, c.stream("POST", "/api/chat", json=body) as resp:
                if resp.status_code == 404:
                    raise LLMError("MODEL_NOT_FOUND", f"Model '{self.model}' is not installed. Run: ollama pull {self.model}")
                if resp.status_code >= 400:
                    detail = resp.read().decode("utf-8", "replace")[:300]
                    raise LLMError(classify_runtime_error(detail), f"Ollama returned HTTP {resp.status_code}: {detail}")
                for line in resp.iter_lines():
                    if time.monotonic() > deadline:
                        raise LLMError("TIMEOUT", f"Generation exceeded {self.s.ollama_timeout_seconds}s.")
                    if not line:
                        continue
                    try:
                        obj = json.loads(line)
                    except ValueError:
                        continue
                    if obj.get("error"):
                        msg = str(obj["error"])
                        cat = "MODEL_NOT_FOUND" if "not found" in msg.lower() else classify_runtime_error(msg)
                        raise LLMError(cat, msg[:300])
                    parts.append((obj.get("message") or {}).get("content", ""))
                    if obj.get("done"):
                        final = obj
                        break
        except httpx.ConnectError:
            raise LLMError("OLLAMA_UNREACHABLE", f"Cannot reach Ollama at {self.s.ollama_base_url}. Start it with `ollama serve`.") from None
        except httpx.TimeoutException:
            raise LLMError("TIMEOUT", "Ollama did not respond in time.") from None
        except httpx.HTTPError as exc:
            raise LLMError("RUNTIME_ERROR", f"Ollama connection error ({type(exc).__name__}).") from None
        text = "".join(parts).strip()
        if not text:
            raise LLMError("EMPTY_OUTPUT", "The model returned no output.")
        pt, ct = final.get("prompt_eval_count"), final.get("eval_count")
        reported = isinstance(pt, int) and isinstance(ct, int)
        duration_ms = int((time.monotonic() - started) * 1000)
        log.info("llm_call", extra={"label": label, "model": self.model, "duration_ms": duration_ms,
                                    "prompt_tokens": pt, "completion_tokens": ct})
        return LLMResult(text=text, model=self.model, prompt_tokens=pt if reported else None,
                         completion_tokens=ct if reported else None,
                         token_source="RUNTIME_REPORTED" if reported else "UNAVAILABLE",
                         duration_ms=duration_ms, done_reason=final.get("done_reason"))
