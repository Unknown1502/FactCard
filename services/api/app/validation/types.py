from __future__ import annotations

from dataclasses import dataclass, field

from app.core.text import Normalized, normalize_with_map


@dataclass
class SourceRecord:
    id: str
    run_id: str
    text: str
    competitor_id: str | None = None
    stale: bool = False
    _norm: Normalized | None = field(default=None, repr=False, compare=False)

    @property
    def normalized(self) -> Normalized:
        if self._norm is None:
            self._norm = normalize_with_map(self.text)
        return self._norm


@dataclass
class ChunkRecord:
    id: str
    source_id: str
    run_id: str
    start: int
    end: int


@dataclass
class ClaimView:
    """Read-only view of a stored claim used by the audit/battlecard validators."""
    id: str
    competitor_id: str | None
    status: str                 # epistemic status
    validation_status: str
    review_status: str
    claim_text: str
    quote: str
    stale: bool = False

    @property
    def usable(self) -> bool:
        return self.validation_status == "VALID" and self.review_status not in ("EXCLUDED", "DUPLICATE", "CONTEXT_MISMATCH")
