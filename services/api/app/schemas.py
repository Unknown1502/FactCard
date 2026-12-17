"""Pydantic request/response models for the public API."""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.enums import SourceType

SourceTypeLit = Literal["PRICING", "PRODUCT", "DOCS", "FAQ", "CHANGELOG", "OTHER"]


class SourceUrlIn(BaseModel):
    url: str = Field(min_length=4, max_length=2048)
    source_type: SourceTypeLit = "OTHER"


class CompetitorIn(BaseModel):
    name: str = Field(default="", max_length=200)
    sources: list[SourceUrlIn] = Field(default_factory=list, max_length=5)


class RunCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    product_name: str = Field(min_length=1, max_length=200)
    product_description: str = Field(min_length=10, max_length=4000)
    target_customer: str = Field(min_length=5, max_length=2000)
    positioning_hypothesis: str = Field(min_length=10, max_length=2000)
    competitors: list[CompetitorIn] = Field(default_factory=list, max_length=3)
    scope: list[SourceTypeLit] = Field(default_factory=lambda: [t.value for t in SourceType])
    mode: Literal["LIVE", "SNAPSHOT"] = "LIVE"
    snapshot_id: str | None = Field(default=None, max_length=100)
    # LIVE: a local model runs for this project. REPLAY: recorded model output is re-fed through the same pipeline (needs SNAPSHOT + replay_id).
    inference_mode: Literal["LIVE", "REPLAY"] = "LIVE"
    replay_id: str | None = Field(default=None, max_length=120)
    manual_baseline_seconds: int | None = Field(default=None, ge=1, le=60 * 60 * 24 * 14)
    baseline_kind: Literal["MEASURED", "ESTIMATED"] | None = None

    @field_validator("scope")
    @classmethod
    def _scope_nonempty(cls, v):
        if not v:
            raise ValueError("Select at least one source type.")
        return sorted(set(v))


class PasteSourceIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    competitor_id: str | None = None
    competitor_name: str | None = Field(default=None, max_length=200)
    title: str = Field(default="", max_length=300)
    url: str | None = Field(default=None, max_length=2048, description="Optional user-declared origin URL. NOT fetched.")
    source_type: SourceTypeLit = "OTHER"
    text: str = Field(min_length=40, max_length=200_000)


class UrlCheckIn(BaseModel):
    url: str = Field(max_length=2100)


class ReviewIn(BaseModel):
    review_status: Literal["ACCEPTED", "EXCLUDED", "DUPLICATE", "UNVERIFIED", "CONTEXT_MISMATCH"]
    review_note: str = Field(default="", max_length=2000)


class ChallengeIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    kind: Literal["CHALLENGE_INTERPRETATION", "CONTEXT_MISMATCH", "FOUNDER_CONTEXT", "NATURAL_LANGUAGE", "APPLY_REVIEW"] = "NATURAL_LANGUAGE"
    claim_id: str | None = None
    challenge_text: str = Field(default="", max_length=4000)


class ApproveIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    approval_note: str = Field(default="", max_length=2000)
    approver_label: str = Field(default="Founder", max_length=120)
    reviewed_key_claims: bool = False
    reviewed_uncertainty: bool = False
    acknowledge_partial_coverage: bool = False  # required when the analysis did not cover all evidence
    reviewed_positioning: bool = False


class RejectIn(BaseModel):
    reason: str = Field(default="", max_length=2000)


class BaselineIn(BaseModel):
    seconds: int = Field(ge=1, le=60 * 60 * 24 * 14)
    kind: Literal["MEASURED", "ESTIMATED"]
    note: str = Field(default="", max_length=500)


class ExportIn(BaseModel):
    format: Literal["markdown", "json", "pdf"] = "markdown"


class RunSummary(BaseModel):
    id: str
    product_name: str
    status: str
    mode: str
    created_at: datetime
    updated_at: datetime
    current_revision: int
    competitor_names: list[str]
    source_count: int
    claim_count: int
    approved: bool
