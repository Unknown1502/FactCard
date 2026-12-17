"""HTML -> readable text extraction with provenance metadata.

Two extractors are combined: trafilatura (good for article-like pages) and a conservative
BeautifulSoup block extractor (keeps pricing grids / tables that trafilatura treats as
boilerplate). The richer output is used only when trafilatura clearly dropped content.
Extracted text is treated as untrusted data everywhere downstream.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone

from bs4 import BeautifulSoup, UnicodeDammit

from app.core.text import normalize_text

_DROP_TAGS = ["script", "style", "noscript", "svg", "template", "iframe", "form", "nav", "footer", "aside", "canvas", "select", "button"]
_BLOCK_TAGS = ["p", "div", "section", "article", "li", "ul", "ol", "tr", "table", "h1", "h2", "h3", "h4", "h5", "h6",
               "header", "main", "dl", "dt", "dd", "blockquote", "pre", "br", "figcaption", "summary", "details"]
_BOILERPLATE_ATTR = re.compile(r"cookie|consent|gdpr|newsletter|popup|modal-backdrop", re.I)
MIN_USEFUL_CHARS = 200

_DATE_META_KEYS = ("article:published_time", "og:article:published_time", "article:modified_time", "og:updated_time",
                   "datepublished", "datemodified", "date", "dc.date", "dcterms.modified", "last-modified")


@dataclass
class ExtractedPage:
    title: str | None
    text: str
    published_at: datetime | None
    published_source: str | None
    extractor: str
    low_content: bool


def _parse_date(value: str) -> datetime | None:
    value = value.strip()
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        m = re.match(r"(\d{4})-(\d{2})-(\d{2})", value)
        if not m:
            return None
        try:
            dt = datetime(int(m[1]), int(m[2]), int(m[3]))
        except ValueError:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _find_published(soup: BeautifulSoup) -> tuple[datetime | None, str | None]:
    for meta in soup.find_all("meta"):
        key = (meta.get("property") or meta.get("name") or meta.get("itemprop") or "").lower()
        if key in _DATE_META_KEYS and meta.get("content"):
            dt = _parse_date(meta["content"])
            if dt:
                return dt, f"meta:{key}"
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(script.string or "")
        except (ValueError, TypeError):
            continue
        for node in (data if isinstance(data, list) else [data]):
            if isinstance(node, dict):
                for k in ("dateModified", "datePublished"):
                    if isinstance(node.get(k), str):
                        dt = _parse_date(node[k])
                        if dt:
                            return dt, f"jsonld:{k}"
    return None, None


def _bs4_text(soup: BeautifulSoup) -> str:
    work = BeautifulSoup(str(soup), "html.parser")
    for tag in work(_DROP_TAGS):
        tag.decompose()
    for tag in work.find_all(True):
        if tag.attrs is None:
            continue
        ident = " ".join([tag.get("id") or "", " ".join(tag.get("class") or [])])
        if _BOILERPLATE_ATTR.search(ident) or tag.get("aria-hidden") == "true" or tag.get("hidden") is not None:
            tag.decompose()
    for br in work.find_all("br"):
        br.replace_with("\n")
    for tag in work.find_all(_BLOCK_TAGS):
        tag.insert_before("\n")
        tag.insert_after("\n")
    raw = work.get_text(separator=" ")
    lines = [" ".join(line.split()) for line in raw.splitlines()]
    out: list[str] = []
    for line in lines:
        if line and (not out or out[-1] != line):
            out.append(line)
    return "\n".join(out)


def decode_bytes(body: bytes, declared_charset: str | None) -> str:
    dammit = UnicodeDammit(body, known_definite_encodings=[declared_charset] if declared_charset else [])
    return dammit.unicode_markup or body.decode("utf-8", errors="replace")


def extract_html(html: str, url: str | None = None) -> ExtractedPage:
    soup = BeautifulSoup(html, "html.parser")
    title = None
    og = soup.find("meta", attrs={"property": "og:title"})
    if soup.title and soup.title.string and soup.title.string.strip():
        title = " ".join(soup.title.string.split())
    elif og and og.get("content"):
        title = " ".join(og["content"].split())
    elif soup.h1:
        title = " ".join(soup.h1.get_text(" ").split()) or None
    published, pub_src = _find_published(soup)

    rich = _bs4_text(soup)
    traf = ""
    try:
        import trafilatura
        traf = trafilatura.extract(html, url=url, include_tables=True, include_comments=False, include_links=False,
                                   favor_recall=True, deduplicate=True) or ""
    except Exception:  # aqg: top-level boundary - third-party extractor must never abort collection
        traf = ""
    if len(traf) >= 0.6 * len(rich) and len(traf) >= MIN_USEFUL_CHARS:
        text, which = traf, "trafilatura"
    else:
        text, which = (rich or traf), "bs4-blocks"
    text = "\n".join(" ".join(line.split()) for line in text.splitlines())
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return ExtractedPage(title=title, text=text, published_at=published, published_source=pub_src,
                         extractor=which, low_content=len(normalize_text(text)) < MIN_USEFUL_CHARS)


def extract_plain(text: str) -> ExtractedPage:
    cleaned = "\n".join(" ".join(line.split()) for line in text.replace("\r\n", "\n").splitlines())
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
    return ExtractedPage(title=None, text=cleaned, published_at=None, published_source=None, extractor="plain",
                         low_content=len(cleaned) < 40)
