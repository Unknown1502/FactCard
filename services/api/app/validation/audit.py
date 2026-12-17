"""Deterministic validation of the Conflict & Uncertainty Auditor's output."""
from __future__ import annotations

from dataclasses import dataclass, field

from app.agents.schemas import AuditOutput
from app.validation.types import ClaimView


@dataclass
class AuditValidation:
    conflicts: list[dict] = field(default_factory=list)          # each has validation_status VALID|QUARANTINED
    conditions: list[dict] = field(default_factory=list)
    hypothesis: list[dict] = field(default_factory=list)
    claim_labels: dict[str, dict] = field(default_factory=dict)  # claim_id -> {label, reason}
    research_gaps: list[str] = field(default_factory=list)
    rejected: list[dict] = field(default_factory=list)

    def as_analysis(self) -> dict:
        return {"conflicts": [c for c in self.conflicts if c["validation_status"] == "VALID"],
                "conditions_and_traps": self.conditions, "hypothesis_assessment": self.hypothesis,
                "claim_labels": self.claim_labels, "research_gaps": self.research_gaps}


def _map_ids(aliases: list[str], alias_to_id: dict[str, str]) -> tuple[list[str], list[str]]:
    ok: list[str] = []
    bad: list[str] = []
    for a in aliases:
        cid = alias_to_id.get((a or "").strip())
        if cid is None:
            bad.append(a)
        elif cid not in ok:
            ok.append(cid)
    return ok, bad


def validate_audit(out: AuditOutput, alias_to_id: dict[str, str], claims: dict[str, ClaimView]) -> AuditValidation:
    res = AuditValidation(research_gaps=[g for g in out.research_gaps if g.strip()])
    usable = {cid: c for cid, c in claims.items() if c.usable}

    # --- conflicts: >=2 distinct usable claims, each traceable to a validated source, same competitor ---
    conflict_claim_ids: set[str] = set()
    for c in out.conflicts:
        ids, unknown = _map_ids(c.claim_ids, alias_to_id)
        reason = None
        if unknown:
            reason = f"Unknown claim reference(s): {', '.join(unknown)}."
        elif len(ids) < 2:
            reason = "A conflict needs at least two distinct claims."
        elif any(i not in usable for i in ids):
            reason = "A referenced claim is not a validated, non-excluded claim."
        else:
            comps = {usable[i].competitor_id for i in ids}
            if len(comps) > 1:
                reason = "Claims about different competitors are a comparison, not a contradiction."
        rec = {"title": c.title, "claim_ids": ids, "why_they_conflict": c.why_they_conflict,
               "what_can_be_concluded": c.what_can_be_concluded, "what_remains_unknown": c.what_remains_unknown,
               "validation_status": "QUARANTINED" if reason else "VALID", "validation_reason": reason}
        res.conflicts.append(rec)
        if reason:
            res.rejected.append({"kind": "conflict", "title": c.title, "reason": reason})
        else:
            conflict_claim_ids.update(ids)

    # --- conditions ---
    for cond in out.conditions_and_traps:
        ids, unknown = _map_ids(cond.claim_ids, alias_to_id)
        ids = [i for i in ids if i in usable]
        if not ids:
            res.rejected.append({"kind": "condition", "title": cond.condition[:80], "reason": "No valid supporting claim."})
            continue
        res.conditions.append({"claim_ids": ids, "condition": cond.condition, "founder_implication": cond.founder_implication})

    # --- hypothesis assessment: a verdict without evidence is downgraded, never kept ---
    for h in out.hypothesis_assessment:
        ids, _ = _map_ids(h.claim_ids, alias_to_id)
        ids = [i for i in ids if i in usable]
        status, note = h.status, None
        if status != "INSUFFICIENT_EVIDENCE" and not ids:
            status, note = "INSUFFICIENT_EVIDENCE", f"Auditor proposed {h.status} without any valid supporting claim; downgraded."
        elif status in ("SUPPORTED", "CONTRADICTED") and ids and all(usable[i].status != "SOURCE_STATED" for i in ids):
            status, note = "MIXED", f"Auditor proposed {h.status} but every cited claim is an inference/uncertain; downgraded to MIXED."
        res.hypothesis.append({"hypothesis_part": h.hypothesis_part, "status": status, "claim_ids": ids,
                               "reason": h.reason, "validator_note": note})

    # --- per-claim labels ---
    for lab in out.claim_labels:
        cid = alias_to_id.get(lab.claim_id.strip())
        if cid is None or cid not in usable:
            res.rejected.append({"kind": "label", "title": lab.claim_id, "reason": "Unknown or unusable claim."})
            continue
        c, label = usable[cid], lab.label
        if label == "CONFLICT" and cid not in conflict_claim_ids:
            res.rejected.append({"kind": "label", "title": lab.claim_id, "reason": "CONFLICT label without a validated conflict record."})
            continue
        if label == "OUTDATED_SOURCE" and not c.stale:
            res.rejected.append({"kind": "label", "title": lab.claim_id, "reason": "OUTDATED_SOURCE requires a dated source older than the threshold."})
            continue
        if label == "SOURCE_STATED" and c.status != "SOURCE_STATED":
            res.rejected.append({"kind": "label", "title": lab.claim_id, "reason": "An auditor cannot upgrade a claim to SOURCE_STATED."})
            continue
        res.claim_labels[cid] = {"label": label, "reason": lab.reason}
    # Deterministic: any claim in a valid conflict is labelled CONFLICT even if the model forgot to say so.
    for cid in conflict_claim_ids:
        res.claim_labels.setdefault(cid, {"label": "CONFLICT", "reason": "Referenced by a validated conflict record."})
    return res
