"""Typed output contracts for the three agents (also used as Ollama structured-output schemas)."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Category = Literal["PRICE", "FEATURE", "LIMIT", "CONTRACT", "IMPLEMENTATION", "SECURITY", "POSITIONING", "OTHER"]
Label = Literal["SOURCE_STATED", "INFERENCE", "CONFLICT", "INSUFFICIENT_EVIDENCE", "OUTDATED_SOURCE"]


class _Out(BaseModel):
    model_config = ConfigDict(extra="ignore")


# ---------------------------------------------------------------- Agent A
class ClaimOut(_Out):
    claim_text: str = Field(min_length=3, max_length=600)
    claim_category: Category
    source_id: str = Field(description="Source alias exactly as provided, e.g. SRC1")
    source_chunk_id: str = Field(description="Chunk alias exactly as provided, e.g. SRC1.C2")
    exact_quote: str = Field(description="Verbatim substring copied from the supplied text")
    interpretation: str = Field(max_length=600)
    epistemic_status: Literal["SOURCE_STATED", "INFERENCE", "INSUFFICIENT_EVIDENCE"]
    confidence_label: Literal["HIGH", "MEDIUM", "LOW"]
    confidence_rationale: str = Field(max_length=400)


class ClaimExtractionOutput(_Out):
    claims: list[ClaimOut] = Field(max_length=12)
    missing_information: list[str] = Field(default_factory=list, max_length=10)


# ---------------------------------------------------------------- Agent B
class ConflictOut(_Out):
    title: str = Field(max_length=200)
    claim_ids: list[str] = Field(min_length=2, max_length=6)
    why_they_conflict: str = Field(max_length=600)
    what_can_be_concluded: str = Field(max_length=500)
    what_remains_unknown: str = Field(max_length=500)


class ConditionOut(_Out):
    claim_ids: list[str] = Field(min_length=1, max_length=4)
    condition: str = Field(max_length=500)
    founder_implication: str = Field(max_length=500)


class HypothesisPartOut(_Out):
    hypothesis_part: str = Field(max_length=300)
    status: Literal["SUPPORTED", "CONTRADICTED", "MIXED", "INSUFFICIENT_EVIDENCE"]
    claim_ids: list[str] = Field(default_factory=list, max_length=6)
    reason: str = Field(max_length=500)


class ClaimLabelOut(_Out):
    claim_id: str
    label: Label
    reason: str = Field(max_length=300)


class AuditOutput(_Out):
    conflicts: list[ConflictOut] = Field(default_factory=list, max_length=6)
    conditions_and_traps: list[ConditionOut] = Field(default_factory=list, max_length=8)
    hypothesis_assessment: list[HypothesisPartOut] = Field(default_factory=list, max_length=6)
    claim_labels: list[ClaimLabelOut] = Field(default_factory=list, max_length=30)
    research_gaps: list[str] = Field(default_factory=list, max_length=8)


# ---------------------------------------------------------------- Agent C
class CitedStatement(_Out):
    statement: str = Field(max_length=500)
    claim_ids: list[str] = Field(default_factory=list, max_length=6)


class RestrictionOut(_Out):
    restriction: str = Field(max_length=500)
    why_it_matters: str = Field(max_length=400)
    claim_ids: list[str] = Field(default_factory=list, max_length=6)


class DifferentiatorOut(_Out):
    recommendation: str = Field(max_length=500)
    claim_ids: list[str] = Field(default_factory=list, max_length=6)
    founder_fact: str = Field(max_length=400, description="Verbatim founder-supplied sentence that supports our side of the comparison")
    qualification: str = Field(max_length=400)


class StrengthOut(_Out):
    observation: str = Field(max_length=500)
    claim_ids: list[str] = Field(default_factory=list, max_length=6)
    qualification: str = Field(max_length=400)


class ObjectionOut(_Out):
    objection: str = Field(max_length=300)
    recommended_response: str = Field(max_length=500)
    claim_ids: list[str] = Field(default_factory=list, max_length=6)


class DoNotClaimOut(_Out):
    warning: str = Field(max_length=400)
    reason: str = Field(max_length=400)
    claim_ids: list[str] = Field(default_factory=list, max_length=6)


class BattlecardOutput(_Out):
    executive_summary: str = Field(max_length=900)
    competitor_overview: list[CitedStatement] = Field(default_factory=list, max_length=5)
    pricing_and_feature_restrictions: list[RestrictionOut] = Field(default_factory=list, max_length=6)
    competitor_weaknesses: list[StrengthOut] = Field(default_factory=list, max_length=4)
    where_we_can_differentiate: list[DifferentiatorOut] = Field(default_factory=list, max_length=4)
    where_competitor_may_be_stronger: list[StrengthOut] = Field(default_factory=list, max_length=4)
    positioning_opportunities: list[CitedStatement] = Field(default_factory=list, max_length=3)
    discovery_questions: list[str] = Field(default_factory=list, max_length=6)
    objections: list[ObjectionOut] = Field(default_factory=list, max_length=4)
    do_not_claim: list[DoNotClaimOut] = Field(default_factory=list, max_length=5)
    unresolved_questions: list[str] = Field(default_factory=list, max_length=6)
