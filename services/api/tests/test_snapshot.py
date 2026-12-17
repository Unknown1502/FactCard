"""Snapshot (replay) mode: real captured pages are loaded with provenance and never labelled as live."""
import json
from pathlib import Path


from tests.test_integration import client  # noqa: E402,F401

FIXTURES = Path(__file__).resolve().parents[3] / "fixtures"


def test_snapshot_listing_and_run_are_labelled_not_live(client):
    snaps = client.get("/api/v1/runtime").json()["snapshots"]
    snap = next(s for s in snaps if s["id"] == "synthetic-acme")
    assert snap["source_count"] >= 3 and snap["suggested_founder"]["product_name"].endswith("(fictional)")
    rid = client.post("/api/v1/research-runs", json={
        "mode": "SNAPSHOT", "snapshot_id": "synthetic-acme", **snap["suggested_founder"], "competitors": []}).json()["research_run_id"]
    srcs = client.get(f"/api/v1/research-runs/{rid}/sources").json()["items"]
    assert srcs and {s["origin"] for s in srcs} == {"SNAPSHOT"}
    for s in srcs:
        assert "not a live fetch" in s["origin_label"].lower()
        assert s["snapshot_note"] and s["content_hash"] and s["final_url"].startswith("https://")


def test_snapshot_files_match_their_recorded_hashes():
    import hashlib
    for manifest_path in FIXTURES.glob("*/manifest.json"):
        m = json.loads(manifest_path.read_text(encoding="utf-8"))
        for s in m["sources"]:
            text = (manifest_path.parent / s["text_file"]).read_text(encoding="utf-8")
            assert hashlib.sha256(text.encode("utf-8")).hexdigest() == s["content_hash"], s["text_file"]
            assert s["url"].startswith("https://") and s["collected_at"]


def test_unknown_or_traversal_snapshot_ids_rejected(client):
    for bad in ("nope", "../x", "a/b"):
        r = client.post("/api/v1/research-runs", json={"mode": "SNAPSHOT", "snapshot_id": bad, "product_name": "P", "product_description": "d" * 12,
                                                       "target_customer": "t", "positioning_hypothesis": "h" * 5, "competitors": []})
        assert r.status_code in (404, 422), (bad, r.status_code)
