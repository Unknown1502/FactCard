"""Run one bounded model call with strict JSON validation and a single repair attempt."""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from app.agents.llm import LLMClient, LLMError, LLMResult, inline_schema
from app.agents.prompts import REPAIR_SUFFIX

T = TypeVar("T", bound=BaseModel)


@dataclass
class CallRecord:
    agent_name: str
    label: str
    model: str
    provider: str
    status: str  # SUCCESS | FAILED
    attempts: int
    duration_ms: int
    prompt_tokens: int | None
    completion_tokens: int | None
    token_source: str
    error_category: str | None = None
    error_message: str | None = None
    raw_output: str | None = None
    retries: int = 0
    recorded_at: str | None = None


def _sum(a: int | None, b: int | None) -> int | None:
    return None if a is None and b is None else (a or 0) + (b or 0)


def run_structured(client: LLMClient, agent_name: str, label: str, system: str, user: str, model_cls: type[T]) -> tuple[T | None, CallRecord]:
    schema = inline_schema(model_cls.model_json_schema())
    duration, pt, ct, source, attempts, raw = 0, None, None, "UNAVAILABLE", 0, None
    retries, recorded_at = 0, None
    error_cat = error_msg = None
    parsed: T | None = None
    prompt = user
    for attempt in (1, 2):
        attempts = attempt
        try:
            res: LLMResult = client.generate(system, prompt, schema, label=f"{agent_name}:{label}")
        except LLMError as exc:
            error_cat, error_msg = exc.category, exc.message
            retries += exc.retries
            break
        duration += res.duration_ms
        retries += res.retries
        recorded_at = recorded_at or res.recorded_at
        pt, ct = _sum(pt, res.prompt_tokens), _sum(ct, res.completion_tokens)
        source = res.token_source if source == "UNAVAILABLE" or res.token_source == "RUNTIME_REPORTED" else source
        raw = res.text
        try:
            parsed = model_cls.model_validate(json.loads(res.text))
            error_cat = error_msg = None
            break
        except (ValueError, ValidationError) as exc:
            error_cat = "INVALID_JSON" if isinstance(exc, json.JSONDecodeError) else "SCHEMA_VIOLATION"
            error_msg = str(exc).splitlines()[0][:300]
            prompt = user + REPAIR_SUFFIX.format(error=error_msg)
    rec = CallRecord(agent_name=agent_name, label=label, model=client.model, provider=client.provider,
                     status="SUCCESS" if parsed is not None else "FAILED", attempts=attempts, duration_ms=duration,
                     prompt_tokens=pt, completion_tokens=ct, token_source=source,
                     error_category=error_cat, error_message=error_msg, raw_output=raw, retries=retries, recorded_at=recorded_at)
    return parsed, rec
