"""Deterministic validation of the Battlecard Synthesizer's output.

Factual sections must cite validated claims; recommendation/question sections are labelled
ANALYSIS. Anything that cannot be traced is quarantined (listed in the report, removed from
the content). Our-side advantages additionally require a verbatim founder-supplied fact.
"""
from __future__ import annotations

import re

from app.agents.schemas import BattlecardOutput
from app.core.text import normalize_text
from app.validation.types import ClaimView

_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")
_ALIAS = re.compile(r"\bC\d+\b")
UNCERTAIN = {"INFERENCE", "INSUFFICIENT_EVIDENCE", "CONFLICT", "OUTDATED_SOURCE"}


def _figures(text: str) -> set[str]:
    return {n.replace(",", "") for n in _NUM.findall(_ALIAS.sub(" ", text))}


class _Validator:
    def __init__(self, alias_to_id: dict[str, str], claims: dict[str, ClaimView], founder_text: str, claim_labels: dict[str, dict]):
        self.alias_to_id, self.claims, self.claim_labels = alias_to_id, claims, claim_labels
        self.founder_norm = normalize_text(founder_text)
        self.founder_figs = _figures(founder_text)
        self.quarantined: list[dict] = []
        self.id_problems: list[dict] = []

    def status_of(self, cid: str) -> str:
        label = self.claim_labels.get(cid, {}).get("label")
        return label if label in UNCERTAIN else self.claims[cid].status

    def ids(self, aliases: list[str], section: str, label: str) -> list[str]:
        out: list[str] = []
        for a in aliases:
            cid = self.alias_to_id.get((a or "").strip())
            if cid is None or cid not in self.claims:
                self.id_problems.append({"section": section, "item": label[:80], "reference": a, "reason": "Unknown claim reference removed."})
            elif not self.claims[cid].usable:
                self.id_problems.append({"section": section, "item": label[:80], "reference": a, "reason": "Referenced claim is not validated or was excluded; reference removed."})
            elif cid not in out:
                out.append(cid)
        return out

    def unsupported_figures(self, text: str, cited: list[str]) -> list[str]:
        allowed = set(self.founder_figs)
        for cid in cited:
            allowed |= _figures(self.claims[cid].claim_text) | _figures(self.claims[cid].quote)
        return sorted(_figures(text) - allowed)

    def grade(self, cited: list[str], qualification: str) -> tuple[str, str]:
        statuses = {self.status_of(c) for c in cited}
        if statuses and statuses <= {"SOURCE_STATED"}:
            return "SOURCE_STATED", qualification
        extra = sorted(statuses & UNCERTAIN)
        note = ("Rests on claim(s) labelled " + ", ".join(extra) + " - verify before using externally.") if extra else ""
        return "QUALIFIED", (qualification.strip() + " " + note).strip() if note and note not in qualification else qualification

    def quarantine(self, section: str, item: str, reason: str) -> None:
        self.quarantined.append({"section": section, "item": item[:200], "reason": reason})


def validate_battlecard(out: BattlecardOutput, alias_to_id: dict[str, str], claims: dict[str, ClaimView], founder_text: str,
                        claim_labels: dict[str, dict] | None = None) -> tuple[dict, dict]:
    v = _Validator(alias_to_id, claims, founder_text, claim_labels or {})
    content: dict = {}

    def cited_section(name: str, items, text_attr: str, extra: list[str], *, need_claim: bool = True, qual_attr: str | None = None):
        kept = []
        for it in items:
            text = getattr(it, text_attr)
            ids = v.ids(it.claim_ids, name, text)
            if need_claim and not ids:
                v.quarantine(name, text, "Competitor-specific statement has no valid supporting claim.")
                continue
            figs = v.unsupported_figures(" ".join([text] + [getattr(it, e) for e in extra]), ids)
            if figs:
                v.quarantine(name, text, f"Contains figure(s) {figs} not present in the cited evidence or founder input.")
                continue
            grade, qual = v.grade(ids, getattr(it, qual_attr) if qual_attr else "")
            row = {text_attr: text, "claim_ids": ids, "evidence_grade": grade if ids else "ANALYSIS",
                   "kind": "EVIDENCE_LINKED" if ids else "ANALYSIS"}
            for e in extra:
                row[e] = getattr(it, e)
            if qual_attr:
                row[qual_attr] = qual
            kept.append(row)
        content[name] = kept

    content["executive_summary"] = out.executive_summary
    summary_figs = sorted(_figures(out.executive_summary) - v.founder_figs
                          - set().union(*[_figures(c.claim_text) | _figures(c.quote) for c in claims.values() if c.usable] or [set()]))
    content["executive_summary_warning"] = (f"The summary mentions figure(s) {summary_figs} that are not in any validated claim or founder input. Treat them as unverified."
                                            if summary_figs else None)
    cited_section("competitor_overview", out.competitor_overview, "statement", [])
    cited_section("pricing_and_feature_restrictions", out.pricing_and_feature_restrictions, "restriction", ["why_it_matters"])
    cited_section("competitor_weaknesses", out.competitor_weaknesses, "observation", [], qual_attr="qualification")
    cited_section("where_competitor_may_be_stronger", out.where_competitor_may_be_stronger, "observation", [], qual_attr="qualification")
    cited_section("positioning_opportunities", out.positioning_opportunities, "statement", [], need_claim=False)
    cited_section("objections", out.objections, "objection", ["recommended_response"], need_claim=False)
    cited_section("do_not_claim", out.do_not_claim, "warning", ["reason"])

    # --- our-side differentiators: need a validated competitor claim AND a verbatim founder fact ---
    diffs, needs_founder = [], []
    for d in out.where_we_can_differentiate:
        ids = v.ids(d.claim_ids, "where_we_can_differentiate", d.recommendation)
        fact_ok = len(normalize_text(d.founder_fact)) >= 12 and normalize_text(d.founder_fact) in v.founder_norm
        if not ids:
            v.quarantine("where_we_can_differentiate", d.recommendation, "No valid competitor claim supports the comparison.")
        elif not fact_ok:
            needs_founder.append({"recommendation": d.recommendation, "claim_ids": ids,
                                  "reason": "No verbatim founder-supplied product fact backs our side of this comparison. Treated as an idea to substantiate, not a claim."})
            v.quarantine("where_we_can_differentiate", d.recommendation, "founder_fact is not a verbatim sentence from the founder's own input.")
        else:
            figs = v.unsupported_figures(d.recommendation, ids)
            if figs:
                v.quarantine("where_we_can_differentiate", d.recommendation, f"Contains unsupported figure(s) {figs}.")
                continue
            grade, qual = v.grade(ids, d.qualification)
            diffs.append({"recommendation": d.recommendation, "claim_ids": ids, "founder_fact": d.founder_fact,
                          "evidence_grade": grade, "kind": "ANALYSIS", "qualification": qual})
    content["where_we_can_differentiate"] = diffs
    content["ideas_needing_founder_evidence"] = needs_founder
    content["discovery_questions"] = [q for q in out.discovery_questions if q.strip()]
    content["unresolved_questions"] = [q for q in out.unresolved_questions if q.strip()]

    report = {"quarantined_items": v.quarantined, "claim_reference_problems": v.id_problems,
              "kept_items": sum(len(x) for k, x in content.items() if isinstance(x, list) and x and isinstance(x[0], dict)),
              "quarantined_count": len(v.quarantined)}
    return content, report


def all_cited_claim_ids(content: dict) -> set[str]:
    ids: set[str] = set()
    for value in content.values():
        if isinstance(value, list):
            for item in value:
                if isinstance(item, dict):
                    ids.update(item.get("claim_ids", []))
    return ids
