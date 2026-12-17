import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.workflows.jobs import JobRunner
from app.workflows.pipeline import Deps
from tests.fakes import FakeLLM, make_fetcher

FOUNDER = {"product_name": "Quickly", "product_description": "Quickly sets up in under ten minutes for small accounting teams.",
           "target_customer": "Accounting firms with 5-30 employees", "positioning_hypothesis": "We are easier to deploy than Acme and cheaper per seat.",
           "competitors": [{"name": "Acme", "sources": [{"url": "https://acme.test/pricing", "source_type": "PRICING"},
                                                          {"url": "https://acme.test/docs/limits", "source_type": "DOCS"}]}]}


def fake_resolver(host, port):
    """Like DNS: IP literals resolve to themselves, names to a public address."""
    import ipaddress
    try:
        return [str(ipaddress.ip_address(host.strip("[]")))]
    except ValueError:
        return ["93.184.216.34"]


def build(llm=None, pages=None, **settings_kw):
    settings = Settings(fetch_min_interval_seconds=0, fetch_respect_robots=False, database_url="sqlite://", **settings_kw)
    llm = llm or FakeLLM()
    deps = Deps(settings=settings, llm=lambda: llm, fetcher=lambda: make_fetcher(settings, pages), resolver=fake_resolver)
    app = create_app(settings, deps=deps, jobs=JobRunner(inline=True), database_url="sqlite://")
    return app, llm


@pytest.fixture
def client():
    app, llm = build()
    with TestClient(app) as c:
        c.llm = llm
        yield c


def start(c, body=None):
    r = c.post("/api/v1/research-runs", json=body or FOUNDER)
    assert r.status_code == 201, r.text
    rid = r.json()["research_run_id"]
    assert c.post(f"/api/v1/research-runs/{rid}/execute").status_code == 202
    return rid


def accept_cited(c, rid):
    card = c.get(f"/api/v1/research-runs/{rid}/battlecard").json()["content"]
    ids = {i for v in card.values() if isinstance(v, list) for it in v if isinstance(it, dict) for i in it.get("claim_ids", [])}
    for cid in ids:
        assert c.patch(f"/api/v1/research-runs/{rid}/claims/{cid}/review", json={"review_status": "ACCEPTED"}).status_code == 200
    return ids


APPROVE = {"approval_note": "ok", "reviewed_key_claims": True, "reviewed_uncertainty": True, "reviewed_positioning": True}


def test_full_workflow(client):
    rid = start(client)
    run = client.get(f"/api/v1/research-runs/{rid}").json()
    assert run["status"] == "REVIEW_REQUIRED", run["failure_reason"]
    assert [s["status"] for s in run["stages"]] == ["COMPLETED"] * 6
    # sources keep provenance
    srcs = client.get(f"/api/v1/research-runs/{rid}/sources").json()["items"]
    assert {s["origin"] for s in srcs} == {"LIVE_FETCH"} and all(s["collected_at"] and s["final_url"] and s["content_hash"] for s in srcs)
    pricing = next(s for s in srcs if s["page_title"] == "Acme Pricing")
    assert pricing["published_at"].startswith("2026-11-01") and pricing["injection_flags"]
    # evidence: fabricated + ghost-source claims are quarantined, never shown as valid
    ev = client.get(f"/api/v1/research-runs/{rid}/evidence").json()["items"]
    by_status = {}
    for e in ev:
        by_status.setdefault(e["validation_status"], []).append(e)
    assert len(by_status["VALID"]) == 5 and len(by_status["INVALID_QUOTE"]) == 1 and len(by_status["INVALID_SOURCE"]) == 1
    assert by_status["INVALID_QUOTE"][0]["quote"] is None and by_status["INVALID_QUOTE"][0]["submitted_quote"]
    price_unknown = next(e for e in by_status["VALID"] if e["claim_text"] == "Enterprise pricing is premium")
    assert price_unknown["epistemic_status"] == "INSUFFICIENT_EVIDENCE" and price_unknown["agent_epistemic_status"] == "SOURCE_STATED"
    assert all(e["quote"] in client.get(f"/api/v1/research-runs/{rid}/sources/{e['source']['id']}").json()["extracted_text"] for e in by_status["VALID"])
    # conflicts: real one kept, ghost one quarantined
    conf = client.get(f"/api/v1/research-runs/{rid}/conflicts").json()
    assert [c["title"] for c in conf["conflicts"]] == ["Project limits"] and len(conf["conflicts"][0]["claims"]) == 2
    assert [c["title"] for c in conf["quarantined_conflicts"]] == ["Ghost conflict"]
    hyp = {h["hypothesis_part"]: h for h in conf["hypothesis_assessment"]}
    assert hyp["We are easier to deploy"]["status"] == "INSUFFICIENT_EVIDENCE"  # SUPPORTED without evidence was downgraded
    # battlecard validation
    bc = client.get(f"/api/v1/research-runs/{rid}/battlecard").json()
    content, report = bc["content"], bc["validation_report"]
    assert [i["statement"] for i in content["competitor_overview"]] == ["Pro plan is priced per user per month, billed annually."]
    assert all("99" not in i["restriction"] for i in content["pricing_and_feature_restrictions"])
    assert [d["recommendation"] for d in content["where_we_can_differentiate"]] == ["Lead with quick setup for small teams."]
    assert report["quarantined_count"] >= 3
    # approval gate
    assert client.post(f"/api/v1/research-runs/{rid}/export", json={"format": "markdown"}).status_code == 403
    assert client.get(f"/api/v1/research-runs/{rid}/export?format=pdf").status_code == 403
    r = client.post(f"/api/v1/research-runs/{rid}/approve", json=APPROVE)
    assert r.status_code == 409 and r.json()["error"]["code"] == "CLAIMS_NOT_REVIEWED"
    accept_cited(client, rid)
    assert client.post(f"/api/v1/research-runs/{rid}/approve", json={**APPROVE, "reviewed_uncertainty": False}).json()["error"]["code"] == "REVIEW_CHECKLIST_INCOMPLETE"
    assert client.post(f"/api/v1/research-runs/{rid}/approve", json=APPROVE).status_code == 200
    md = client.post(f"/api/v1/research-runs/{rid}/export", json={"format": "markdown"})
    assert md.status_code == 200 and "text/markdown" in md.headers["content-type"]
    assert "<script" not in md.text and "alert" not in md.text.replace("alert\\(", "")  # quotes/model text are escaped
    assert "[E" in md.text and "Evidence appendix" in md.text and "Lead with quick setup" in md.text
    pdf = client.post(f"/api/v1/research-runs/{rid}/export", json={"format": "pdf"})
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert client.post(f"/api/v1/research-runs/{rid}/export", json={"format": "json"}).json()["approval"]["revision"] == 1


def test_challenge_creates_revision_invalidates_approval_and_preserves_original(client):
    rid = start(client)
    accept_cited(client, rid)
    assert client.post(f"/api/v1/research-runs/{rid}/approve", json=APPROVE).status_code == 200
    original = client.get(f"/api/v1/research-runs/{rid}/battlecard?revision=1").json()
    r = client.post(f"/api/v1/research-runs/{rid}/challenges", json={"kind": "NATURAL_LANGUAGE",
                    "challenge_text": "Pricing is not our main concern. Our customers care much more about EU data residency."})
    assert r.status_code == 202 and r.json()["new_revision"] == 2
    run = client.get(f"/api/v1/research-runs/{rid}").json()
    assert run["status"] == "REVIEW_REQUIRED" and run["current_revision"] == 2 and not run["approval"]["approved"]
    assert client.post(f"/api/v1/research-runs/{rid}/export", json={"format": "markdown"}).status_code == 403  # approval invalidated
    # original preserved byte-for-byte; revised differs
    assert client.get(f"/api/v1/research-runs/{rid}/battlecard?revision=1").json()["content_hash"] == original["content_hash"]
    diff = client.get(f"/api/v1/research-runs/{rid}/battlecard/compare?from=1&to=2").json()["diff"]
    assert diff["changed"] and "EU data residency" in diff["new_executive_summary"] and diff["executive_summary_changed"]
    hist = client.get(f"/api/v1/research-runs/{rid}/history").json()
    types = [e["type"] for e in hist["events"]]
    assert "APPROVED" in types and "CHALLENGE_SUBMITTED" in types and "APPROVAL_INVALIDATED" in types and "REVISION_READY" in types
    assert hist["challenges"][0]["status"] == "APPLIED" and [r["revision"] for r in hist["revisions"]] == [1, 2]
    assert [a["valid"] for a in hist["approvals"]] == [False]
    # must be re-approved for the new revision
    accept_cited(client, rid)
    assert client.post(f"/api/v1/research-runs/{rid}/approve", json=APPROVE).status_code == 200
    assert client.post(f"/api/v1/research-runs/{rid}/export", json={"format": "markdown"}).status_code == 200


def test_excluding_claim_requires_reanalysis_before_approval(client):
    rid = start(client)
    ids = accept_cited(client, rid)
    victim = sorted(ids)[0]
    assert client.patch(f"/api/v1/research-runs/{rid}/claims/{victim}/review", json={"review_status": "EXCLUDED"}).json()["analysis_stale"] is True
    r = client.post(f"/api/v1/research-runs/{rid}/approve", json=APPROVE)
    assert r.status_code == 409 and r.json()["error"]["code"] == "ANALYSIS_STALE"
    assert client.post(f"/api/v1/research-runs/{rid}/challenges", json={"kind": "APPLY_REVIEW"}).status_code == 202
    run = client.get(f"/api/v1/research-runs/{rid}").json()
    assert run["status"] == "REVIEW_REQUIRED" and not run["analysis_stale"] and run["current_revision"] == 2
    bc = client.get(f"/api/v1/research-runs/{rid}/battlecard").json()["content"]
    assert victim not in {i for v in bc.values() if isinstance(v, list) for it in v if isinstance(it, dict) for i in it.get("claim_ids", [])}


def test_review_after_approval_invalidates_it(client):
    rid = start(client)
    ids = accept_cited(client, rid)
    client.post(f"/api/v1/research-runs/{rid}/approve", json=APPROVE)
    client.patch(f"/api/v1/research-runs/{rid}/claims/{sorted(ids)[0]}/review", json={"review_status": "UNVERIFIED"})
    assert client.get(f"/api/v1/research-runs/{rid}").json()["status"] == "REVIEW_REQUIRED"
    assert client.post(f"/api/v1/research-runs/{rid}/export", json={"format": "markdown"}).status_code == 403


def test_quarantined_claim_cannot_be_accepted(client):
    rid = start(client)
    bad = next(e for e in client.get(f"/api/v1/research-runs/{rid}/evidence").json()["items"] if e["validation_status"] == "INVALID_QUOTE")
    r = client.patch(f"/api/v1/research-runs/{rid}/claims/{bad['id']}/review", json={"review_status": "ACCEPTED"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "CLAIM_QUARANTINED"


def test_time_report_never_fabricates_savings(client):
    rid = start(client)
    t = client.get(f"/api/v1/research-runs/{rid}/time-report").json()
    assert t["baseline"]["label"] == "Baseline not recorded" and t["saving"]["seconds"] is None and t["saving"]["percent"] is None
    client.put(f"/api/v1/research-runs/{rid}/baseline", json={"seconds": 7200, "kind": "ESTIMATED"})
    assert client.get(f"/api/v1/research-runs/{rid}/time-report").json()["saving"]["status"] == "WORKFLOW_INCOMPLETE"  # not approved yet
    client.post(f"/api/v1/research-runs/{rid}/review/heartbeat")
    accept_cited(client, rid)
    client.post(f"/api/v1/research-runs/{rid}/approve", json=APPROVE)
    t = client.get(f"/api/v1/research-runs/{rid}/time-report").json()
    assert t["saving"]["status"] == "CALCULATED" and t["saving"]["basis"] == "ESTIMATED" and "Estimated" in t["saving"]["message"]
    assert t["saving"]["seconds"] == pytest.approx(7200 - t["assisted"]["total_seconds"], abs=0.2)
    m = client.get(f"/api/v1/research-runs/{rid}/metrics").json()["ai_usage"]
    assert m["total_calls"] == 3 and m["by_agent"]["CLAIM_EXTRACTOR"]["prompt_tokens"] == 100


def test_ollama_unavailable_gives_actionable_failure_and_no_fabrication():
    app, llm = build(FakeLLM(reachable=False))
    with TestClient(app) as c:
        rid = start(c)
        run = c.get(f"/api/v1/research-runs/{rid}").json()
        assert run["status"] == "FAILED" and "OLLAMA_UNAVAILABLE" in run["failure_reason"] and "not reachable" in run["failure_reason"]
        assert run["counts"]["sources_usable"] == 2 and c.get(f"/api/v1/research-runs/{rid}/battlecard").status_code == 404
        # sources are kept; once the model is back, retry resumes without re-collecting
        llm.reachable = True
        assert c.post(f"/api/v1/research-runs/{rid}/execute").status_code == 202
        assert c.get(f"/api/v1/research-runs/{rid}").json()["status"] == "REVIEW_REQUIRED"


def test_model_timeout_fails_run_retryably():
    app, llm = build(FakeLLM(fail_agent="CONFLICT_AUDITOR"))
    with TestClient(app) as c:
        rid = start(c)
        run = c.get(f"/api/v1/research-runs/{rid}").json()
        assert run["status"] == "FAILED" and "TIMEOUT" in run["failure_reason"]
        assert run["counts"]["claims_valid"] == 5  # claims kept
        llm.fail_agent = None
        c.post(f"/api/v1/research-runs/{rid}/execute")
        assert c.get(f"/api/v1/research-runs/{rid}").json()["status"] == "REVIEW_REQUIRED"


def test_failed_fetch_offers_manual_fallback_labelled_as_not_live():
    pages = {("acme.test", "/pricing"): None}
    app, _ = build(pages={})
    with TestClient(app) as c:
        rid = start(c)
        run = c.get(f"/api/v1/research-runs/{rid}").json()
        assert run["status"] == "FAILED" and all(s["manual_fallback_available"] for s in run["sources"])
        r = c.post(f"/api/v1/research-runs/{rid}/sources", json={"title": "Pricing (pasted)", "source_type": "PRICING", "text": "Pro plan: $29 per user per month, billed annually.\nEnterprise: Contact sales for pricing.\nUnlimited projects on every plan."})
        assert r.status_code == 201 and r.json()["origin"] == "MANUAL_PASTE" and "not fetched" in r.json()["origin_label"].lower()
        c.post(f"/api/v1/research-runs/{rid}/execute")
        run = c.get(f"/api/v1/research-runs/{rid}").json()
        assert run["status"] == "REVIEW_REQUIRED" and run["counts"]["sources_failed"] == 2


def test_input_validation_and_ssrf_at_creation(client):
    bad = {**FOUNDER, "competitors": [{"name": "x", "sources": [{"url": "http://169.254.169.254/latest/meta-data", "source_type": "PRICING"}]}]}
    r = client.post("/api/v1/research-runs", json=bad)
    assert r.status_code == 422 and r.json()["error"]["details"]["problems"][0]["code"] == "UNSAFE_URL"
    assert client.post("/api/v1/research-runs", json={**FOUNDER, "product_name": ""}).json()["error"]["code"] == "VALIDATION_ERROR"
    assert client.post("/api/v1/research-runs", json={**FOUNDER, "competitors": []}).json()["error"]["code"] == "NO_COMPETITOR_URL"
    assert client.post("/api/v1/urls/check", json={"url": "file:///etc/passwd"}).json()["error"]["code"] == "UNSUPPORTED_SCHEME"


def test_upload_restrictions(client):
    rid = client.post("/api/v1/research-runs", json=FOUNDER).json()["research_run_id"]
    f = lambda name, data: client.post(f"/api/v1/research-runs/{rid}/sources/upload", files={"file": (name, data)}, data={"source_type": "DOCS"})  # noqa: E731
    assert f("evil.exe", b"MZ" + b"x" * 100).status_code == 415
    assert f("a.txt", b"\x00\x01binary" * 20).status_code == 415
    assert f("a.txt", b"x" * 1_100_000).status_code == 413
    ok = f("limits.html", b"<html><body><p>Projects are limited to 10 per workspace on the Pro plan. Another sentence for length.</p></body></html>")
    assert ok.status_code == 201 and ok.json()["origin"] == "UPLOAD"


def test_unknown_run_and_error_shape(client):
    r = client.get("/api/v1/research-runs/nope")
    assert r.status_code == 404 and set(r.json()["error"]) == {"code", "message", "details"}
