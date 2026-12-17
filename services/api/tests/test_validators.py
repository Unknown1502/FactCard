import pytest

from app.agents.schemas import AuditOutput, BattlecardOutput
from app.validation.audit import validate_audit
from app.validation.battlecard import validate_battlecard
from app.validation.claims import ClaimContext, ClaimInput, classify, validate_claim
from app.validation.types import ChunkRecord, ClaimView, SourceRecord

TEXT = ("Pricing\nPro plan: $29 per user per month, billed annually.\nEnterprise: Contact sales for pricing.\n"
        "SSO is available on Enterprise only. Data is hosted in the US region.")


def ctx(stale=False):
    src = SourceRecord(id="s1", run_id="r1", text=TEXT, competitor_id="c1", stale=stale)
    ch = ChunkRecord(id="k1", source_id="s1", run_id="r1", start=0, end=len(TEXT))
    other = SourceRecord(id="s2", run_id="OTHER-RUN", text=TEXT)
    return ClaimContext(run_id="r1", sources={"s1": src, "s2": other}, chunks={"k1": ch},
                        source_alias_map={"SRC1": "s1", "SRC2": "s2"}, chunk_alias_map={"SRC1.C0": "k1"})


def claim(**kw):
    base = dict(claim_text="Pro costs $29 per user per month", claim_category="PRICE", source_ref="SRC1", chunk_ref="SRC1.C0",
                quote="Pro plan: $29 per user per month, billed annually.", epistemic_status="SOURCE_STATED")
    base.update(kw)
    return ClaimInput(**base)


# ---- source validation
def test_valid_claim_gets_exact_offsets():
    r = validate_claim(claim(), ctx())
    assert r.valid and TEXT[r.start:r.end] == r.matched_text and r.chunk_id == "k1" and r.epistemic_status == "SOURCE_STATED"


def test_unknown_source_rejected():
    r = validate_claim(claim(source_ref="SRC99"), ctx())
    assert r.validation_status == "INVALID_SOURCE"


def test_source_from_another_run_rejected():
    assert validate_claim(claim(source_ref="SRC2"), ctx()).validation_status == "INVALID_SOURCE"


# ---- quote validation
def test_fabricated_quote_rejected_never_repaired():
    r = validate_claim(claim(quote="Pro plan: $19 per user per month, billed annually."), ctx())
    assert r.validation_status == "INVALID_QUOTE" and r.matched_text is None


def test_short_quote_rejected():
    assert validate_claim(claim(quote="$29"), ctx()).validation_status == "INVALID_QUOTE"


def test_quote_matches_after_whitespace_and_quote_normalisation():
    r = validate_claim(claim(quote="Pro   plan:\n$29 per user per month, billed annually."), ctx())
    assert r.valid


def test_wrong_chunk_is_rederived_with_note_not_rejected():
    r = validate_claim(claim(chunk_ref="SRC1.C7"), ctx())
    assert r.valid and r.chunk_id == "k1" and any("re-derived" in n for n in r.notes)


# ---- classification validation
def test_contact_sales_price_downgraded_to_insufficient_evidence():
    r = validate_claim(claim(claim_text="Enterprise pricing is premium", quote="Enterprise: Contact sales for pricing.",
                             epistemic_status="SOURCE_STATED"), ctx())
    assert r.valid and r.epistemic_status == "INSUFFICIENT_EVIDENCE"


def test_figure_not_in_quote_downgrades_to_inference():
    r = validate_claim(claim(claim_text="Pro costs $39 per user per month"), ctx())
    assert r.valid and r.epistemic_status == "INFERENCE" and any("39" in n for n in r.notes)


def test_inference_is_never_promoted():
    st, _ = classify("SSO is enterprise only", "FEATURE", "INFERENCE", "SSO is available on Enterprise only.", False)
    assert st == "INFERENCE"


def test_stale_source_marks_outdated():
    r = validate_claim(claim(), ctx(stale=True))
    assert r.valid and r.epistemic_status == "OUTDATED_SOURCE"


# ---- audit (conflict) validation
def views():
    mk = lambda i, comp="c1", st="SOURCE_STATED", **k: ClaimView(i, comp, st, k.get("v", "VALID"), k.get("r", "ACCEPTED"), f"claim {i} 29", f"quote {i}", k.get("stale", False))  # noqa: E731
    return {"a": mk("a"), "b": mk("b"), "c": mk("c", comp="c2"), "d": mk("d", v="INVALID_QUOTE"), "e": mk("e", st="INFERENCE"), "f": mk("f", r="EXCLUDED")}


ALIAS = {"C1": "a", "C2": "b", "C3": "c", "C4": "d", "C5": "e", "C6": "f"}


def audit(**kw):
    base = dict(conflicts=[], conditions_and_traps=[], hypothesis_assessment=[], claim_labels=[], research_gaps=[])
    base.update(kw)
    return AuditOutput.model_validate(base)


def conflict(ids):
    return {"title": "t", "claim_ids": ids, "why_they_conflict": "w", "what_can_be_concluded": "c", "what_remains_unknown": "u"}


def test_valid_conflict_kept_and_claims_labelled_conflict():
    r = validate_audit(audit(conflicts=[conflict(["C1", "C2"])]), ALIAS, views())
    assert r.conflicts[0]["validation_status"] == "VALID" and r.claim_labels["a"]["label"] == "CONFLICT"


@pytest.mark.parametrize("ids,why", [(["C1", "C99"], "Unknown"), (["C1", "C4"], "not a validated"), (["C1", "C6"], "not a validated"),
                                     (["C1", "C3"], "different competitors"), (["C1", "C1"], "at least two")])
def test_untraceable_or_one_sided_conflicts_quarantined(ids, why):
    r = validate_audit(audit(conflicts=[conflict(ids)]), ALIAS, views())
    assert r.conflicts[0]["validation_status"] == "QUARANTINED" and why in r.conflicts[0]["validation_reason"]
    assert r.as_analysis()["conflicts"] == []


def test_hypothesis_verdict_without_evidence_downgraded():
    r = validate_audit(audit(hypothesis_assessment=[
        {"hypothesis_part": "easier", "status": "SUPPORTED", "claim_ids": ["C99"], "reason": "x"},
        {"hypothesis_part": "cheaper", "status": "SUPPORTED", "claim_ids": ["C5"], "reason": "x"}]), ALIAS, views())
    assert [h["status"] for h in r.hypothesis] == ["INSUFFICIENT_EVIDENCE", "MIXED"]


def test_label_rules():
    labels = [{"claim_id": "C1", "label": "CONFLICT", "reason": "x"}, {"claim_id": "C1", "label": "OUTDATED_SOURCE", "reason": "x"},
              {"claim_id": "C5", "label": "SOURCE_STATED", "reason": "x"}, {"claim_id": "C2", "label": "INSUFFICIENT_EVIDENCE", "reason": "x"}]
    r = validate_audit(audit(claim_labels=labels), ALIAS, views())
    assert r.claim_labels == {"b": {"label": "INSUFFICIENT_EVIDENCE", "reason": "x"}}
    assert len(r.rejected) == 3


# ---- battlecard validation
FOUNDER = "Acme sets up in under ten minutes without an installer. We host data in the EU."


def bc(**kw):
    base = dict(executive_summary="Summary", competitor_overview=[], pricing_and_feature_restrictions=[], competitor_weaknesses=[],
                where_we_can_differentiate=[], where_competitor_may_be_stronger=[], positioning_opportunities=[], discovery_questions=[],
                objections=[], do_not_claim=[], unresolved_questions=[])
    base.update(kw)
    return BattlecardOutput.model_validate(base)


def run_bc(out, claims=None):
    return validate_battlecard(out, ALIAS, claims or views(), FOUNDER)


def test_unsupported_competitor_statement_quarantined():
    content, report = run_bc(bc(competitor_overview=[{"statement": "Competitor is slow", "claim_ids": []},
                                                      {"statement": "Competitor bills 29 per seat", "claim_ids": ["C1"]}]))
    assert [i["statement"] for i in content["competitor_overview"]] == ["Competitor bills 29 per seat"]
    assert report["quarantined_count"] == 1


def test_invalid_and_excluded_claim_references_removed():
    content, report = run_bc(bc(do_not_claim=[{"warning": "w", "reason": "r", "claim_ids": ["C1", "C4", "C6", "C42"]}]))
    assert content["do_not_claim"][0]["claim_ids"] == ["a"] and len(report["claim_reference_problems"]) == 3


def test_invented_figure_quarantined():
    content, report = run_bc(bc(competitor_overview=[{"statement": "They charge 99 per seat", "claim_ids": ["C1"]}]))
    assert content["competitor_overview"] == [] and "99" in report["quarantined_items"][0]["reason"]


def test_inference_is_rendered_as_qualified_not_fact():
    content, _ = run_bc(bc(competitor_weaknesses=[{"observation": "Likely weak on SSO", "claim_ids": ["C5"], "qualification": ""}]))
    item = content["competitor_weaknesses"][0]
    assert item["evidence_grade"] == "QUALIFIED" and "INFERENCE" in item["qualification"]


def test_source_stated_item_graded_source_stated():
    content, _ = run_bc(bc(competitor_weaknesses=[{"observation": "Prices per seat", "claim_ids": ["C1"], "qualification": "q"}]))
    assert content["competitor_weaknesses"][0]["evidence_grade"] == "SOURCE_STATED"


def test_differentiator_requires_verbatim_founder_fact():
    good = {"recommendation": "Lead with fast setup", "claim_ids": ["C1"], "founder_fact": "Acme sets up in under ten minutes without an installer.", "qualification": "q"}
    bad = {"recommendation": "We are cheaper", "claim_ids": ["C1"], "founder_fact": "We are 10x cheaper than everyone", "qualification": "q"}
    nocl = {"recommendation": "x", "claim_ids": [], "founder_fact": "We host data in the EU.", "qualification": "q"}
    content, report = run_bc(bc(where_we_can_differentiate=[good, bad, nocl]))
    assert [d["recommendation"] for d in content["where_we_can_differentiate"]] == ["Lead with fast setup"]
    assert content["ideas_needing_founder_evidence"][0]["recommendation"] == "We are cheaper"
    assert report["quarantined_count"] == 2


def test_summary_with_unsupported_figure_is_flagged():
    content, _ = run_bc(bc(executive_summary="Competitor serves 5000 customers"))
    assert "5000" in content["executive_summary_warning"]
