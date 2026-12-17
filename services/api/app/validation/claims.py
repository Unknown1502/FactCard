"""Deterministic claim validation (source, quote, evidence, classification). No LLM involved.

Rules (see docs/ARCHITECTURE.md "Deterministic validation"):
 1. The cited source must exist in THIS research run (else INVALID_SOURCE).
 2. The quote must occur in the stored source text after normalisation (else INVALID_QUOTE).
    A fabricated quote is never repaired, trimmed or fuzzy-matched.
 3. The cited chunk must belong to the cited source; if the quote is genuinely in the source
    but the chunk reference is wrong, the chunk is re-derived from the match offsets and a
    note is recorded (the quote itself is untouched).
 4. Classification can only be DOWNGRADED by software, never upgraded.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.core.text import find_quote
from app.validation.types import ChunkRecord, SourceRecord

_AMOUNT = re.compile(r"([$€£₹]\s?\d)|(\d[\d,.]*\s?(usd|eur|gbp|inr|dollars?|euros?|pounds?|rupees?)\b)|\bfree\b|\bno (cost|charge)\b|\b0\s?(usd|eur)\b", re.I)
_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


@dataclass
class ClaimInput:
    claim_text: str
    claim_category: str
    source_ref: str
    chunk_ref: str
    quote: str
    epistemic_status: str


@dataclass
class ClaimContext:
    run_id: str
    sources: dict[str, SourceRecord]
    chunks: dict[str, ChunkRecord]
    source_alias_map: dict[str, str]   # "SRC1" -> source uuid
    chunk_alias_map: dict[str, str]    # "SRC1.C2" -> chunk uuid
    min_quote_chars: int = 12


@dataclass
class ClaimCheck:
    validation_status: str
    reason: str | None = None
    source_id: str | None = None
    chunk_id: str | None = None
    start: int | None = None
    end: int | None = None
    matched_text: str | None = None
    epistemic_status: str | None = None
    notes: list[str] = field(default_factory=list)

    @property
    def valid(self) -> bool:
        return self.validation_status == "VALID"


def resolve_source(ref: str, ctx: ClaimContext) -> SourceRecord | None:
    sid = ctx.source_alias_map.get((ref or "").strip())
    src = ctx.sources.get(sid) if sid else None
    return src if src is not None and src.run_id == ctx.run_id else None


def validate_quote(source: SourceRecord, quote: str, min_chars: int = 12):
    """Return a QuoteMatch (offsets into the stored text) or None."""
    return find_quote(source.text, quote, min_chars=min_chars, _normalized_source=source.normalized)


def classify(claim_text: str, category: str, requested: str, quote: str, source_stale: bool) -> tuple[str, list[str]]:
    """Return (status, notes). Only downgrades; INFERENCE/INSUFFICIENT_EVIDENCE are never promoted."""
    status, notes = requested, []
    if status == "SOURCE_STATED":
        if category == "PRICE" and not _AMOUNT.search(quote):
            status = "INSUFFICIENT_EVIDENCE"
            notes.append("PRICE claim whose quote states no amount (e.g. 'contact sales'); an undisclosed price is not a price.")
        else:
            quote_numbers = {n.replace(",", "") for n in _NUMBER.findall(quote)}
            stray = [n for n in (x.replace(",", "") for x in _NUMBER.findall(claim_text)) if n not in quote_numbers]
            if stray:
                status = "INFERENCE"
                notes.append(f"Claim text contains figure(s) {sorted(set(stray))} that are not in the quoted source text; downgraded to INFERENCE.")
    if status == "SOURCE_STATED" and source_stale:
        status = "OUTDATED_SOURCE"
        notes.append("Source page date is older than the staleness threshold.")
    return status, notes


def validate_claim(c: ClaimInput, ctx: ClaimContext) -> ClaimCheck:
    source = resolve_source(c.source_ref, ctx)
    if source is None:
        return ClaimCheck("INVALID_SOURCE", f"Source reference '{c.source_ref}' does not exist in this research project.")
    match = validate_quote(source, c.quote, ctx.min_quote_chars)
    if match is None:
        return ClaimCheck("INVALID_QUOTE", "The quoted text does not appear in the stored source text (or is too short to verify).",
                          source_id=source.id)
    notes: list[str] = []
    chunk_id = ctx.chunk_alias_map.get((c.chunk_ref or "").strip())
    chunk = ctx.chunks.get(chunk_id) if chunk_id else None
    if chunk is None or chunk.source_id != source.id or chunk.run_id != ctx.run_id or not (chunk.start <= match.start and match.end <= chunk.end):
        containing = next((k for k in ctx.chunks.values() if k.source_id == source.id and k.start <= match.start < k.end), None)
        if containing is None:
            return ClaimCheck("INVALID_SOURCE", "Quote found in source but no stored chunk covers it.", source_id=source.id)
        chunk = containing
        notes.append("Chunk reference was missing/incorrect; re-derived from the quote's position in the source (quote unchanged).")
    status, cls_notes = classify(c.claim_text, c.claim_category, c.epistemic_status, match.matched_text, source.stale)
    return ClaimCheck("VALID", None, source.id, chunk.id, match.start, match.end, match.matched_text, status, notes + cls_notes)
