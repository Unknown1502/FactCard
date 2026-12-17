"""Approved-battlecard export (Markdown / JSON / PDF). Callers MUST pass the result of `exportable()`.

All untrusted text (competitor quotes, model output, founder input) is escaped so exported
Markdown cannot carry HTML/script injection or smuggle links/formatting.
"""
from __future__ import annotations

import io
import re
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models import ApprovalRecord, Battlecard, ResearchProject
from app.services.views import evidence_cards

_MD_SPECIAL = re.compile(r"([\\`*_{}\[\]()#+\-!|~>])")


def md_escape(text: str | None) -> str:
    t = (text or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    t = re.sub(r"\s*\n\s*", " ", t).strip()
    return _MD_SPECIAL.sub(r"\\\1", t)


@dataclass
class Block:
    kind: str  # h1 h2 h3 p bullet quote meta note
    text: str


LABELS = {"SOURCE_STATED": "Source-stated", "INFERENCE": "Inference", "CONFLICT": "Conflict", "INSUFFICIENT_EVIDENCE": "Insufficient evidence",
          "OUTDATED_SOURCE": "Outdated source"}
SECTIONS = [
    ("competitor_overview", "Competitor overview", "statement", "EVIDENCE"),
    ("pricing_and_feature_restrictions", "Pricing and feature restrictions", "restriction", "EVIDENCE"),
    ("competitor_weaknesses", "Potential weaknesses supported by evidence", "observation", "EVIDENCE"),
    ("where_we_can_differentiate", "Where we may have an advantage (analysis)", "recommendation", "ANALYSIS"),
    ("where_competitor_may_be_stronger", "Where the competitor may be stronger", "observation", "EVIDENCE"),
    ("positioning_opportunities", "Positioning opportunities (analysis)", "statement", "ANALYSIS"),
    ("objections", "Likely objections and recommended responses (analysis)", "objection", "ANALYSIS"),
    ("do_not_claim", "Do not claim", "warning", "EVIDENCE"),
]


def build_blocks(db: Session, run: ResearchProject, card: Battlecard, appr: ApprovalRecord, settings: Settings) -> list[Block]:
    cards = {c["id"]: c for c in evidence_cards(db, run.id, settings)}
    refs = {cid: c["ref"] for cid, c in cards.items()}
    content = card.content_json
    b: list[Block] = [Block("h1", f"Competitive battlecard: {run.product_name}")]
    comps = sorted({c["competitor_name"] for c in cards.values() if c["competitor_name"]})
    b.append(Block("meta", f"Competitor(s): {', '.join(comps) or 'n/a'}"))
    b.append(Block("meta", f"Analysis revision {card.revision} approved by {appr.approver_label} on {appr.created_at.date().isoformat()}"
                           + (f" - note: {appr.note}" if appr.note else "")))
    mode = "SNAPSHOT (replay of previously captured sources, not a live fetch)" if run.mode == "SNAPSHOT" else "LIVE (public pages fetched during this project)"
    b.append(Block("meta", f"Research mode: {mode}"))
    if run.inference_mode == "REPLAY":
        if ((run.replay_json or {}).get("origin") or {}).get("kind") == "SYNTHETIC_SCRIPTED":
            b.append(Block("note", f"SYNTHETIC EXAMPLE: the pages and the model responses in this battlecard were invented for a demonstration ({run.replay_id}). "
                                   "No model ran and no real company was researched. Do not use it as research."))
        b.append(Block("meta", f"Model output: REPLAYED from recorded model calls ({run.replay_id}); no model ran for this project."))
    else:
        b.append(Block("meta", "Model output: LIVE local model run for this project."))
    if run.coverage_status == "PARTIAL":
        b.append(Block("note", "ANALYSIS COVERAGE IS PARTIAL: " + "; ".join((run.coverage_json or {}).get("reasons", [])) + ". The founder acknowledged this at approval."))
    b.append(Block("note", "Facts below are cited to evidence IDs (E#) that link to a verified quotation from a stored source. 'Source-stated' means the "
                           "captured page says it, not that it is independently verified. Items marked analysis are recommendations or interpretations. "
                           "Generated with a local open-weight model and reviewed by the founder."))
    b.append(Block("h2", "Executive summary (analysis)"))
    b.append(Block("p", content.get("executive_summary", "")))
    b.append(Block("note", "This overview is written by a local language model. It is not verified against sources; rely on the cited sections below."))
    if content.get("executive_summary_warning"):
        b.append(Block("note", content["executive_summary_warning"]))

    def cite(ids): return " [" + ", ".join(refs[i] for i in ids if i in refs) + "]" if ids else ""
    for key, title, primary, kind in SECTIONS:
        items = content.get(key, [])
        if not items:
            continue
        b.append(Block("h2", title))
        for it in items:
            line = it[primary] + cite(it.get("claim_ids", []))
            if key == "objections":
                line += f" -> Suggested response: {it.get('recommended_response', '')}"
            if it.get("why_it_matters"):
                line += f" - {it['why_it_matters']}"
            if key == "do_not_claim":
                line += f" Reason: {it.get('reason', '')}"
            if it.get("qualification"):
                line += f" (Qualification: {it['qualification']})"
            if it.get("founder_fact"):
                line += f" (Our side is based on the founder's statement: \"{it['founder_fact']}\")"
            if it.get("evidence_grade") == "QUALIFIED":
                line += " [QUALIFIED: rests on inference, conflict or outdated evidence]"
            b.append(Block("bullet", line))
    if content.get("discovery_questions"):
        b.append(Block("h2", "Sales discovery questions (analysis)"))
        b += [Block("bullet", q) for q in content["discovery_questions"]]
    if content.get("unresolved_questions") or card.analysis_json.get("research_gaps"):
        b.append(Block("h2", "Unresolved questions and evidence gaps"))
        b += [Block("bullet", q) for q in content.get("unresolved_questions", []) + card.analysis_json.get("research_gaps", [])]
    conflicts = card.analysis_json.get("conflicts", [])
    if conflicts:
        b.append(Block("h2", "Conflicting evidence"))
        for c in conflicts:
            b.append(Block("bullet", f"{c['title']}{cite(c['claim_ids'])}: {c['why_they_conflict']} Can conclude: {c['what_can_be_concluded']} Unknown: {c['what_remains_unknown']}"))
    b.append(Block("h2", "Evidence appendix"))
    cited_all = [i for i in content.get("claim_index", []) if i in cards]
    for cid in cited_all:
        c = cards[cid]
        label = LABELS.get(c["audited_label"] or c["epistemic_status"], c["epistemic_status"])
        s = c["source"] or {}
        where = s.get("final_url") or s.get("submitted_url") or "(manually supplied text)"
        b.append(Block("h3", f"{c['ref']} - {c['claim_text']}"))
        b.append(Block("quote", c["quote"] or ""))
        when = f"retrieved {s['collected_at'].date().isoformat()}" if s.get("collected_at") else "retrieval date unknown"
        b.append(Block("meta", f"{label} | {c['claim_category']} | founder review: {c['review_status']} | {s.get('origin_label', 'unknown origin')} | "
                               f"{s.get('page_title') or 'untitled'} | {where} | {when}"))
    q = card.validation_report_json
    b.append(Block("note", f"Automatic validation: {q.get('quarantined_count', 0)} generated item(s) were quarantined and are not part of this document."))
    return b


def to_markdown(blocks: list[Block]) -> str:
    out: list[str] = []
    for blk in blocks:
        t = md_escape(blk.text)
        out.append({"h1": f"# {t}", "h2": f"\n## {t}", "h3": f"\n### {t}", "p": t, "bullet": f"- {t}", "quote": f"> {t}",
                    "meta": f"*{t}*", "note": f"> **Note:** {t}"}[blk.kind])
    return "\n".join(out).strip() + "\n"


def to_pdf(blocks: list[Block]) -> bytes:
    from fpdf import FPDF

    def safe(t: str) -> str:
        return (t or "").replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"') \
            .replace("–", "-").replace("—", "-").encode("latin-1", "replace").decode("latin-1")
    pdf = FPDF(format="A4")
    pdf.set_auto_page_break(True, 15)
    pdf.set_margins(16, 16, 16)
    pdf.add_page()
    styles = {"h1": ("Helvetica", "B", 17), "h2": ("Helvetica", "B", 13), "h3": ("Helvetica", "B", 10.5), "p": ("Helvetica", "", 10.5),
              "bullet": ("Helvetica", "", 10), "quote": ("Helvetica", "I", 9.5), "meta": ("Helvetica", "", 8.5), "note": ("Helvetica", "I", 9)}
    for blk in blocks:
        font, style, size = styles[blk.kind]
        pdf.set_font(font, style, size)
        txt = safe(blk.text)
        if blk.kind == "bullet":
            txt = "- " + txt
        if blk.kind == "quote":
            txt = '"' + txt + '"'
        if blk.kind in ("h2", "h3"):
            pdf.ln(2)
        pdf.set_x(pdf.l_margin)
        pdf.multi_cell(0, size * 0.52, txt, new_x="LMARGIN", new_y="NEXT")
        pdf.ln(1.2)
    buf = io.BytesIO()
    pdf.output(buf)
    return buf.getvalue()
