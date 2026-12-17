"""Text normalisation with offset mapping.

Quote validation must be deterministic and explainable. We normalise both the stored source
text and the model-supplied quote the same way (Unicode compatibility form, typographic
quotes/dashes, whitespace runs) and keep a map from each normalised character back to its
index in the original text, so a validated quote can be reported with exact source offsets.

Known, deliberate limitation: normalisation is per-character, so a quote written with
decomposed combining marks will NOT match precomposed source text. That fails closed
(a valid quote may be rejected; an invalid one is never accepted).
"""
from __future__ import annotations

import hashlib
import unicodedata
from dataclasses import dataclass

_QUOTE_MAP = {
    "‘": "'", "’": "'", "‚": "'", "‛": "'", "′": "'",
    "“": '"', "”": '"', "„": '"', "‟": '"', "″": '"',
    "‐": "-", "‑": "-", "‒": "-", "–": "-", "—": "-",
    "―": "-", "−": "-",
}
_DROP = {"​", "‌", "‍", "⁠", "﻿", "­"}


@dataclass(frozen=True)
class Normalized:
    text: str
    index_map: list[int]  # index_map[i] = index in the ORIGINAL text of normalised char i


def normalize_with_map(original: str) -> Normalized:
    out: list[str] = []
    idx: list[int] = []
    pending_space = False
    pending_space_idx = 0
    for i, ch in enumerate(original):
        if ch in _DROP:
            continue
        for piece in unicodedata.normalize("NFKC", ch):
            piece = _QUOTE_MAP.get(piece, piece)
            if piece.isspace():
                if out and not pending_space:
                    pending_space = True
                    pending_space_idx = i
                continue
            if pending_space:
                out.append(" ")
                idx.append(pending_space_idx)
                pending_space = False
            out.append(piece)
            idx.append(i)
    return Normalized("".join(out), idx)


def normalize_text(text: str) -> str:
    return normalize_with_map(text).text


def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class QuoteMatch:
    start: int  # offsets into the ORIGINAL source text
    end: int
    matched_text: str  # original source slice (what we store as evidence)


def find_quote(source_text: str, quote: str, *, min_chars: int = 12,
               _normalized_source: Normalized | None = None) -> QuoteMatch | None:
    """Return where `quote` occurs in `source_text` (after normalisation) or None.

    No fuzzy or semantic matching is performed. Ellipsis-elided quotes do not match.
    """
    nq = normalize_text(quote)
    if len(nq) < min_chars:
        return None
    ns = _normalized_source or normalize_with_map(source_text)
    pos = ns.text.find(nq)
    if pos < 0:
        return None
    start = ns.index_map[pos]
    end = ns.index_map[pos + len(nq) - 1] + 1
    return QuoteMatch(start=start, end=end, matched_text=source_text[start:end])


def collapse_whitespace(text: str) -> str:
    return " ".join(text.split())
