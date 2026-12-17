"""Record and replay genuine model outputs (format `factcard.replay` v1).

A replay fixture is a list of *model calls* exactly as the application made them at the `LLMClient.generate` boundary:
stage, label, (optionally) the prompts, the raw model text, runtime-reported token counts and the original timing.

Replay feeds those recorded responses back through the unchanged pipeline, so schema checks, the deterministic validators,
persistence, human approval and export all run for real. Replay never contacts a model and never falls back to one.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from app.agents.llm import LLMError, LLMResult, RuntimeInfo
from app.agents.schemas import AuditOutput, BattlecardOutput, ClaimExtractionOutput

FORMAT = "factcard.replay"
FORMAT_VERSION = 1

# agent name -> (pipeline stage it belongs to, output schema)
AGENTS: dict[str, tuple[str, type[BaseModel]]] = {
    "CLAIM_EXTRACTOR": ("CLAIM_EXTRACTION", ClaimExtractionOutput),
    "CONFLICT_AUDITOR": ("CONFLICT_ANALYSIS", AuditOutput),
    "BATTLECARD_SYNTHESIZER": ("BATTLECARD_SYNTHESIS", BattlecardOutput),
}


# ----------------------------------------------------------------------------------------------- errors
class ReplayError(Exception):
    """Replay could not be satisfied. This is never a model error: the run fails, it does not fall back to live inference."""
    code = "REPLAY_ERROR"

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class ReplayFixtureError(ReplayError):
    code = "REPLAY_FIXTURE_INVALID"


class ReplayMismatchError(ReplayError):
    code = "REPLAY_INPUT_MISMATCH"  # fixture does not belong to this snapshot / founder input / prompt


class ReplayMissingError(ReplayError):
    code = "REPLAY_RESPONSE_MISSING"  # the pipeline made a call the fixture has no recorded response for


class ReplayOrderError(ReplayError):
    code = "REPLAY_UNEXPECTED_CALL"  # the pipeline made a different call than the next recorded one


# ----------------------------------------------------------------------------------------------- helpers
def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def input_hash(system: str, user: str) -> str:
    """Identity of a model input. Schema is derived from code and is not part of it."""
    return sha256_text(system + "\n<<USER>>\n" + user)


def founder_hash(founder: dict[str, str]) -> str:
    keys = ("product_name", "product_description", "target_customer", "positioning_hypothesis")
    return sha256_text(json.dumps({k: founder.get(k, "") for k in keys}, sort_keys=True, ensure_ascii=False))


def canonical_calls_hash(calls: list[dict], claim_order: list[int] | None = None) -> str:
    payload: Any = calls if claim_order is None else {"calls": calls, "claim_order": claim_order}
    return sha256_text(json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")))


def stage_of(label: str) -> str:
    agent = label.split(":", 1)[0]
    if agent not in AGENTS:
        raise ReplayFixtureError(f"Unknown agent in call label '{label}'.")
    return AGENTS[agent][0]


# ----------------------------------------------------------------------------------------------- fixture model
class ReplayCall(BaseModel):
    model_config = ConfigDict(extra="forbid")
    seq: int = Field(ge=1)
    stage: str
    agent: str
    label: str  # "<AGENT>:<batch-or-revision label>", exactly what the pipeline passes to generate()
    started_at: str | None = None  # ISO-8601 UTC, original timestamp when it was recorded
    completed_at: str | None = None
    duration_ms: int | None = Field(default=None, ge=0)
    status: str  # SUCCESS | ERROR
    output_text: str | None = None  # raw model text, verbatim
    prompt_tokens: int | None = None  # as reported by the runtime at the time; null when it did not report
    completion_tokens: int | None = None
    token_source: str = "UNAVAILABLE"
    error_category: str | None = None
    error_message: str | None = None
    input_sha256: str | None = None  # null when the prompt was not recorded
    system_prompt: str | None = None
    user_prompt: str | None = None

    @model_validator(mode="after")
    def _consistent(self):
        if self.agent not in AGENTS:
            raise ValueError(f"unknown agent {self.agent}")
        if self.stage != AGENTS[self.agent][0]:
            raise ValueError(f"stage {self.stage} does not belong to agent {self.agent}")
        if not self.label.startswith(self.agent + ":"):
            raise ValueError("label must start with '<agent>:'")
        if self.status == "SUCCESS":
            if not self.output_text:
                raise ValueError("a SUCCESS call needs output_text")
        elif self.status == "ERROR":
            if not self.error_category:
                raise ValueError("an ERROR call needs error_category")
        else:
            raise ValueError("status must be SUCCESS or ERROR")
        if (self.system_prompt is None) != (self.user_prompt is None):
            raise ValueError("system_prompt and user_prompt must be both present or both absent")
        if self.system_prompt is not None and self.input_sha256 and self.input_sha256 != input_hash(self.system_prompt, self.user_prompt or ""):
            raise ValueError("input_sha256 does not match the stored prompts")
        return self


class ReplayOrigin(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: str  # LIVE_RECORDING | EXTRACTED_FROM_PERSISTED_RUN | SYNTHETIC_SCRIPTED (scripted responses on invented pages: not a model run, not research)
    recorded_at: str | None = None
    original_research_id: str | None = None
    input_recorded: bool  # were the prompts captured? (false -> prompt identity cannot be verified at replay time)
    notes: str = ""


class ReplayModelInfo(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: str = "ollama_local"
    model: str
    ollama_version: str | None = None
    model_digest: str | None = None
    parameters: dict[str, Any] = Field(default_factory=dict)  # temperature, seed, num_ctx, num_predict ...
    prompt_version: str | None = None
    hardware_note: str | None = None


class ReplayFixture(BaseModel):
    model_config = ConfigDict(extra="forbid")
    format: str
    format_version: int
    replay_id: str
    title: str
    snapshot_id: str
    snapshot_source_hashes: dict[str, str]  # source URL -> sha256 of its stored text
    founder_input: dict[str, str]
    founder_input_sha256: str
    origin: ReplayOrigin
    recorded_with: ReplayModelInfo
    coverage: dict[str, Any] = Field(default_factory=dict)  # what the recorded run covered (so a partial recording is labelled as such)
    expected_outcome: dict[str, Any] = Field(default_factory=dict)  # counts the recorded run produced; replay must reproduce them
    # The order in which the original run's claims were sorted when the auditor was prompted (its C1..Cn aliases refer to that order).
    # Entries are 1-based creation indices (claim k = k-th claim the extractor proposed). Null = creation order.
    claim_order: list[int] | None = None
    calls: list[ReplayCall]
    content_sha256: str

    @property
    def partial(self) -> bool:
        return self.coverage.get("status") == "PARTIAL"


# ----------------------------------------------------------------------------------------------- loading
def load_fixture(path: Path) -> ReplayFixture:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ReplayFixtureError(f"Replay fixture {path.name} cannot be read: {type(exc).__name__}.") from None
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise ReplayFixtureError(f"{path.name} is not a '{FORMAT}' file.")
    if data.get("format_version") != FORMAT_VERSION:
        raise ReplayFixtureError(f"{path.name} has unsupported format_version {data.get('format_version')} (supported: {FORMAT_VERSION}).")
    try:
        fx = ReplayFixture.model_validate(data)
    except ValidationError as exc:
        first = exc.errors()[0]
        raise ReplayFixtureError(f"{path.name} is invalid at {'.'.join(str(p) for p in first['loc'])}: {first['msg']}") from None
    if fx.claim_order is not None and sorted(fx.claim_order) != list(range(1, len(fx.claim_order) + 1)):
        raise ReplayFixtureError(f"{path.name}: claim_order is not a permutation of 1..n.")
    if fx.content_sha256 != canonical_calls_hash([c.model_dump() for c in fx.calls], fx.claim_order):
        raise ReplayFixtureError(f"{path.name} was modified after it was recorded (content hash mismatch).")
    if fx.founder_input_sha256 != founder_hash(fx.founder_input):
        raise ReplayFixtureError(f"{path.name}: founder_input does not match founder_input_sha256.")
    if [c.seq for c in fx.calls] != list(range(1, len(fx.calls) + 1)):
        raise ReplayFixtureError(f"{path.name}: call sequence numbers are not 1..n in order.")
    for c in fx.calls:
        if c.status == "SUCCESS":
            _check_schema(c)
    return fx


def _check_schema(call: ReplayCall) -> None:
    model_cls = AGENTS[call.agent][1]
    try:
        model_cls.model_validate(json.loads(call.output_text or ""))
    except (ValueError, ValidationError) as exc:
        raise ReplayFixtureError(f"Recorded response #{call.seq} ({call.label}) does not match the {call.agent} output schema: "
                                 f"{str(exc).splitlines()[0][:160]}") from None


def verify_matches_snapshot(fx: ReplayFixture, manifest: dict, founder: dict[str, str]) -> None:
    """The fixture is only meaningful for exactly the sources and founder input it was recorded with."""
    if fx.snapshot_id != manifest["id"]:
        raise ReplayMismatchError(f"Replay '{fx.replay_id}' was recorded for snapshot '{fx.snapshot_id}', not '{manifest['id']}'.")
    current = {s["url"]: s["content_hash"] for s in manifest["sources"]}
    if current != fx.snapshot_source_hashes:
        raise ReplayMismatchError("The snapshot's source texts differ from the ones this replay was recorded with.")
    if founder_hash(founder) != fx.founder_input_sha256:
        raise ReplayMismatchError("The founder input differs from the one this replay was recorded with. Replay requires the recorded input.")


def summarize(fx: ReplayFixture) -> dict:
    ok = [c for c in fx.calls if c.status == "SUCCESS"]
    return {"id": fx.replay_id, "title": fx.title, "snapshot_id": fx.snapshot_id, "origin_kind": fx.origin.kind, "input_recorded": fx.origin.input_recorded,
            "recorded_at": fx.origin.recorded_at, "model": fx.recorded_with.model, "calls": len(fx.calls), "successful_calls": len(ok),
            "failed_calls": len(fx.calls) - len(ok), "coverage": fx.coverage, "partial": fx.partial,
            "revisions": sorted({int(c.label.rsplit("-", 1)[1]) for c in fx.calls if c.agent == "CONFLICT_AUDITOR" and c.label.rsplit("-", 1)[-1].isdigit()}),
            "prompt_tokens": sum(c.prompt_tokens or 0 for c in ok), "completion_tokens": sum(c.completion_tokens or 0 for c in ok)}


# ----------------------------------------------------------------------------------------------- replay client
class ReplayLLMClient:
    """Implements the LLMClient contract from recorded calls. Strict, ordered, and incapable of reaching a model."""
    is_replay = True
    provider = "replay"

    def __init__(self, fixture: ReplayFixture):
        self.fixture = fixture
        self.model = fixture.recorded_with.model
        self._idx = 0
        self.consumed: list[int] = []

    # the pipeline asks this before extraction; there is nothing to reach, so it is always "available"
    def runtime_info(self) -> RuntimeInfo:
        return RuntimeInfo(reachable=True, model=self.model, model_available=True, ollama_version=self.fixture.recorded_with.ollama_version,
                           model_digest=self.fixture.recorded_with.model_digest,
                           detail="Replay of recorded model output; no model is running.")

    def generate(self, system: str, user: str, schema: dict, *, label: str = "") -> LLMResult:
        calls = self.fixture.calls
        if self._idx >= len(calls):
            raise ReplayMissingError(f"No recorded response for call '{label}': the replay '{self.fixture.replay_id}' has only {len(calls)} call(s) and all were used.")
        rec = calls[self._idx]
        if label != rec.label:
            expected = rec.label
            if all(c.label != label for c in calls[self._idx:]):
                raise ReplayMissingError(f"No recorded response for call '{label}' in replay '{self.fixture.replay_id}'.")
            raise ReplayOrderError(f"Unexpected call '{label}': the next recorded call is #{rec.seq} '{expected}'.")
        if rec.input_sha256 is not None and input_hash(system, user) != rec.input_sha256:
            raise ReplayMismatchError(f"The prompt for '{label}' differs from the recorded prompt (call #{rec.seq}). "
                                      "The code, sources or founder input changed since this replay was recorded.")
        self._idx += 1
        self.consumed.append(rec.seq)
        if rec.status == "ERROR":
            # A recorded failure is replayed as the same failure (e.g. the out-of-memory error of the original run).
            raise LLMError(rec.error_category or "RUNTIME_ERROR", rec.error_message or "Recorded model failure.")
        return LLMResult(text=rec.output_text or "", model=self.model, prompt_tokens=rec.prompt_tokens, completion_tokens=rec.completion_tokens,
                         token_source=rec.token_source, duration_ms=rec.duration_ms or 0, recorded_at=rec.completed_at or rec.started_at)

    @property
    def claim_order(self) -> list[int] | None:
        return self.fixture.claim_order

    def seek(self, label: str) -> None:
        """Position the cursor at the first recorded call with this label (resume / challenge re-analysis start mid-recording)."""
        for i, c in enumerate(self.fixture.calls):
            if c.label == label:
                self._idx = i
                return
        raise ReplayMissingError(f"The replay '{self.fixture.replay_id}' has no recorded call '{label}'.")

    def recorded_call(self, seq: int) -> ReplayCall:
        return self.fixture.calls[seq - 1]

    @property
    def unused_calls(self) -> list[ReplayCall]:
        return self.fixture.calls[self._idx:]

    def has_label(self, label: str) -> bool:
        return any(c.label == label for c in self.fixture.calls)


# ----------------------------------------------------------------------------------------------- recording
class RecordingLLMClient:
    """Wraps a real client and records every generate() call verbatim (prompts included). Used only by the recording script."""

    def __init__(self, inner):
        self._inner = inner
        self.model = inner.model
        self.provider = inner.provider
        self.calls: list[dict] = []

    def runtime_info(self) -> RuntimeInfo:
        return self._inner.runtime_info()

    @property
    def on_retry(self):  # pass-through so retry reporting keeps working while recording
        return getattr(self._inner, "on_retry", None)

    @on_retry.setter
    def on_retry(self, fn):
        if hasattr(self._inner, "on_retry"):
            self._inner.on_retry = fn

    def generate(self, system: str, user: str, schema: dict, *, label: str = "") -> LLMResult:
        agent = label.split(":", 1)[0]
        started = datetime.now(timezone.utc)
        entry: dict[str, Any] = {"seq": len(self.calls) + 1, "stage": stage_of(label), "agent": agent, "label": label,
                                 "started_at": started.strftime("%Y-%m-%dT%H:%M:%S.%fZ"), "system_prompt": system, "user_prompt": user,
                                 "input_sha256": input_hash(system, user)}
        try:
            res = self._inner.generate(system, user, schema, label=label)
        except LLMError as exc:
            entry.update(status="ERROR", error_category=exc.category, error_message=exc.message, output_text=None, prompt_tokens=None,
                         completion_tokens=None, token_source="UNAVAILABLE", duration_ms=int((datetime.now(timezone.utc) - started).total_seconds() * 1000))
            entry["completed_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
            self.calls.append(entry)
            raise
        entry.update(status="SUCCESS", output_text=res.text, prompt_tokens=res.prompt_tokens, completion_tokens=res.completion_tokens,
                     token_source=res.token_source, duration_ms=res.duration_ms, error_category=None, error_message=None,
                     completed_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ"))
        self.calls.append(entry)
        return res


def build_fixture(*, replay_id: str, title: str, snapshot_id: str, manifest: dict, founder: dict[str, str], origin: ReplayOrigin,
                  recorded_with: ReplayModelInfo, calls: list[dict], coverage: dict, expected_outcome: dict,
                  claim_order: list[int] | None = None) -> dict:
    """Assemble and self-check a fixture dict (ready for json.dump). Raises ReplayFixtureError if it would not load."""
    norm = [ReplayCall.model_validate(c).model_dump() for c in calls]
    data = {"format": FORMAT, "format_version": FORMAT_VERSION, "replay_id": replay_id, "title": title, "snapshot_id": snapshot_id,
            "snapshot_source_hashes": {s["url"]: s["content_hash"] for s in manifest["sources"]}, "founder_input": founder,
            "founder_input_sha256": founder_hash(founder), "origin": origin.model_dump(), "recorded_with": recorded_with.model_dump(),
            "coverage": coverage, "expected_outcome": expected_outcome, "claim_order": claim_order, "calls": norm,
            "content_sha256": canonical_calls_hash(norm, claim_order)}
    ReplayFixture.model_validate(data)
    for c in norm:
        if c["status"] == "SUCCESS":
            _check_schema(ReplayCall.model_validate(c))
    return data
