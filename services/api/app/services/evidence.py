"""Evidence engine primitives: chunking, prompt-injection flagging, duplicate keys."""
from __future__ import annotations

import re
from dataclasses import dataclass

from app.core.text import normalize_text, sha256_hex


@dataclass(frozen=True)
class ChunkSpan:
    index: int
    start: int
    end: int
    text: str


def chunk_text(text: str, target: int = 1500) -> list[ChunkSpan]:
    """Paragraph-aware, stable chunks. Offsets index into `text` exactly (text[start:end] == chunk)."""
    chunks: list[ChunkSpan] = []
    n = len(text)
    pos = 0
    while pos < n:
        while pos < n and text[pos] in "\n ":
            pos += 1
        if pos >= n:
            break
        hard_end = min(pos + target, n)
        if hard_end < n:
            cut = text.rfind("\n", pos + target // 2, hard_end)
            if cut == -1:
                cut = max(text.rfind(". ", pos + target // 2, hard_end), text.rfind(" ", pos + target // 2, hard_end))
            end = cut + 1 if cut > pos else hard_end
        else:
            end = n
        piece = text[pos:end].rstrip()
        if piece:
            chunks.append(ChunkSpan(len(chunks), pos, pos + len(piece), piece))
        pos = end
    return chunks


_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+|any\s+|the\s+)?(previous|prior|above|earlier)\s+(instructions?|prompts?|rules?)", re.I),
    re.compile(r"disregard\s+(all\s+|any\s+|the\s+)?(previous|prior|above|your)\s+(instructions?|prompts?|rules?)", re.I),
    re.compile(r"(reveal|print|show|repeat)\s+(your\s+)?(system\s+)?(prompt|instructions)", re.I),
    re.compile(r"you\s+are\s+now\s+(a|an|the)\b", re.I),
    re.compile(r"\b(system|assistant)\s*:\s", re.I),
    re.compile(r"<\|?(im_start|im_end|system|endoftext)\|?>", re.I),
    re.compile(r"as\s+an?\s+ai\s+(language\s+)?model", re.I),
    re.compile(r"(rank|recommend|describe)\s+(this|our)\s+(product|company)\s+as\s+(the\s+)?best", re.I),
]


def scan_for_injection(text: str, limit: int = 10) -> list[dict]:
    """Flag (never remove) text that looks like instructions aimed at an AI reader."""
    flags: list[dict] = []
    for pat in _INJECTION_PATTERNS:
        for m in pat.finditer(text):
            flags.append({"start": m.start(), "end": m.end(), "snippet": text[max(0, m.start() - 20): m.end() + 40].replace("\n", " ")})
            if len(flags) >= limit:
                return flags
    return flags


def quote_dedupe_key(quote: str) -> str:
    return sha256_hex(normalize_text(quote).lower())
