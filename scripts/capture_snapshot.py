"""Capture a real public competitor page set into fixtures/<snapshot-id>/ for SNAPSHOT (replay) mode.

Uses FactCard's own SSRF-safe fetcher and extractor, so a snapshot is exactly what a live run would have stored.
Nothing is written by hand: every text file is extracted from a real HTTP response, and its sha256 is recorded.

Usage (from services/api, with the venv active):
  python ../../scripts/capture_snapshot.py --id acme --competitor "Name" --title "..." \
      --url pricing=https://example.com/pricing --url docs=https://example.com/docs  [--dry-run]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "services" / "api"))

from app.connectors.extractor import decode_bytes, extract_html, extract_plain  # noqa: E402
from app.connectors.fetcher import SafeFetcher  # noqa: E402
from app.core.config import Settings  # noqa: E402

VALID_TYPES = {"PRICING", "PRODUCT", "DOCS", "FAQ", "CHANGELOG", "OTHER"}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--id", required=True)
    ap.add_argument("--competitor", required=True)
    ap.add_argument("--title", default="")
    ap.add_argument("--url", action="append", required=True, help="SOURCE_TYPE=https://...")
    ap.add_argument("--founder-json", help="path to a JSON file with the fictional example founder input (suggested_founder)")
    ap.add_argument("--description", default="")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    s = Settings()
    fetcher = SafeFetcher(s)
    out_dir = Path(__file__).resolve().parents[1] / "fixtures" / a.id
    sources = []
    for i, spec in enumerate(a.url, 1):
        stype, _, url = spec.partition("=")
        stype = stype.upper()
        if stype not in VALID_TYPES:
            print(f"bad source type {stype}", file=sys.stderr)
            return 2
        res = fetcher.fetch(url)
        if not res.ok:
            print(f"FAILED {url}: {res.failure_category} {res.failure_reason}")
            continue
        text = decode_bytes(res.body, res.charset)
        page = extract_plain(text) if res.content_type == "text/plain" else extract_html(text, res.final_url)
        print(f"OK {url} -> {res.final_url} http={res.status_code} chars={len(page.text)} extractor={page.extractor} published={page.published_at} low_content={page.low_content}")
        if page.low_content:
            print("   (skipped: too little extractable text)")
            continue
        fname = f"{i:02d}_{stype.lower()}.txt"
        sources.append({
            "url": url, "final_url": res.final_url, "title": page.title, "source_type": stype,
            "collected_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "published_at": page.published_at.strftime("%Y-%m-%dT%H:%M:%SZ") if page.published_at else None,
            "published_at_source": page.published_source, "http_status": res.status_code,
            "content_hash": hashlib.sha256(page.text.encode("utf-8")).hexdigest(), "text_file": fname,
            "extractor": page.extractor, "_text": page.text,
        })
    # Some sites stamp every page with the render time in article:published_time. The same timestamp on several
    # unrelated pages is not a publication date, so it is dropped (never presented as one).
    from collections import Counter
    counts = Counter(x["published_at"] for x in sources if x["published_at"])
    for x in sources:
        if x["published_at"] and counts[x["published_at"]] > 1:
            print(f"   dropping shared render-time timestamp {x['published_at']} on {x['url']}")
            x["published_at"], x["published_at_source"] = None, None
    if a.dry_run or not sources:
        return 0 if sources else 1
    out_dir.mkdir(parents=True, exist_ok=True)
    for src in sources:
        (out_dir / src["text_file"]).write_text(src.pop("_text"), encoding="utf-8", newline="\n")
    manifest = {"id": a.id, "title": a.title or f"{a.competitor} (captured snapshot)", "competitor_name": a.competitor,
                "description": a.description, "captured_with": "FactCard collector (scripts/capture_snapshot.py)", "sources": sources}
    if a.founder_json:
        manifest["suggested_founder"] = json.loads(Path(a.founder_json).read_text(encoding="utf-8"))
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
