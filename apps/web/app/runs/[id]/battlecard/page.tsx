"use client";
import { use, useCallback, useEffect, useState } from "react";
import { api, type BCItem, type Battlecard, type Evidence } from "@/lib/api";
import { Marker } from "@/components/Marker";
import { useRun } from "@/components/RunProvider";
import SourceDialog from "@/components/SourceDialog";
import { EmptyState, ErrorState, Notice, Spinner } from "@/components/ui";

const SECTIONS: [keyof Battlecard["content"], string, string, "evidence" | "analysis"][] = [
  ["competitor_overview", "Competitor summary", "statement", "evidence"],
  ["pricing_and_feature_restrictions", "Pricing and feature restrictions", "restriction", "evidence"],
  ["competitor_weaknesses", "Potential weaknesses", "observation", "evidence"],
  ["where_we_can_differentiate", "Where we win", "recommendation", "analysis"],
  ["where_competitor_may_be_stronger", "Where the competitor wins", "observation", "evidence"],
  ["positioning_opportunities", "Positioning opportunities", "statement", "analysis"],
  ["objections", "Objection handling", "objection", "analysis"],
  ["do_not_claim", "Do not say", "warning", "evidence"],
];

export default function BattlecardPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { run } = useRun();
  const [card, setCard] = useState<Battlecard | null>(null);
  const [evidence, setEvidence] = useState<Evidence[]>([]);
  const [inspect, setInspect] = useState<Evidence | null>(null);
  const [error, setError] = useState<unknown>(null);
  const load = useCallback(async () => {
    try { const [c, e] = await Promise.all([api.battlecard(id, run?.current_revision || undefined), api.evidence(id)]); setCard(c); setEvidence(e.items); setError(null); }
    catch (x) { setError(x); }
  }, [id, run?.current_revision]);
  useEffect(() => { if (run?.has_battlecard) void load(); }, [load, run?.has_battlecard, run?.status]);

  if (!run) return null;
  if (!run.has_battlecard) return <EmptyState title="No battlecard yet">The battlecard is generated after claims are extracted, audited and verified.</EmptyState>;
  if (error) return <ErrorState error={error} retry={() => void load()} />;
  if (!card) return <Spinner label="Loading battlecard" />;
  const byId = new Map(evidence.map((e) => [e.id, e]));
  const c = card.content;
  const locked = !run.export_unlocked;
  const refs = (ids: string[]) => ids.length > 0 && (
    <span className="ml-1.5 inline-flex flex-wrap gap-1 align-baseline">{ids.map((i) => { const e = byId.get(i); return e ? <button key={i} onClick={() => setInspect(e)} className="rounded bg-ink px-1.5 py-px text-xs font-bold text-white hover:bg-action" aria-label={`Open source for evidence ${e.ref}`}>{e.ref}</button> : null; })}</span>);
  const item = (it: BCItem, key: string, kind: "evidence" | "analysis", extra?: string) => {
    const text = String(it[key]);
    return (
      <li key={text} className="px-4 py-3 text-[15px]">
        <p>{text}{refs(it.claim_ids)}</p>
        {extra && <p className="mt-1 text-sm text-slate">{extra}</p>}
        {Boolean(it.qualification) && <p className="mt-1 text-sm text-infer">Qualification: {String(it.qualification)}</p>}
        {Boolean(it.founder_fact) && <p className="mt-1 text-sm text-slate">Our side rests on your own statement: “{String(it.founder_fact)}”</p>}
        <p className="mt-1 text-xs">{it.claim_ids.length === 0 ? <span className="text-slate">Analysis · no competitor facts asserted</span> : it.evidence_grade === "SOURCE_STATED" ? <Marker status="SOURCE_STATED" /> : <span className="font-semibold text-infer">Qualified · rests on inference, conflict or outdated evidence</span>}{kind === "analysis" && it.claim_ids.length > 0 ? <span className="ml-3 text-slate">Recommendation (analysis)</span> : null}</p>
      </li>);
  };
  const exportBtn = (fmt: "markdown" | "pdf" | "json", label: string) => locked
    ? <button key={fmt} className="btn-secondary" disabled aria-describedby="lock-why">{label}</button>
    : <a key={fmt} className="btn-secondary" href={api.exportUrl(id, fmt)}>{label}</a>;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-slate">Revision {card.revision} · {c.executive_summary_warning ? "" : ""}every competitor statement cites a verified quotation (E-numbers). Recommendations are labelled analysis.</p>
        <div className="flex flex-wrap gap-2">{exportBtn("markdown", "Export Markdown")}{exportBtn("pdf", "Export PDF")}{exportBtn("json", "Export JSON")}</div>
      </div>
      {locked && <p id="lock-why" className="rounded-lg border border-rule bg-wash px-4 py-2.5 text-sm"><strong>Export is locked.</strong> The server only exports a battlecard whose current revision you approved. Approve it in the <a className="text-action underline" href={`/runs/${id}/decision`}>decision room</a>.</p>}
      <section className="sheet p-5"><h2 className="text-lg font-bold">Summary <span className="text-sm font-normal text-slate">(analysis)</span></h2><p className="mt-1 text-[16px] leading-relaxed">{c.executive_summary}</p>
        <p className="mt-2 text-sm text-slate">Written by the local model; not verified against sources. Rely on the cited sections below.</p>
        {c.executive_summary_warning && <div className="mt-2"><Notice tone="warn">{c.executive_summary_warning}</Notice></div>}</section>
      {SECTIONS.map(([key, title, field, kind]) => {
        const items = c[key] as BCItem[];
        if (!items?.length) return null;
        return <section key={key} aria-labelledby={`s-${key}`}><h2 id={`s-${key}`} className="mb-2 text-lg font-bold">{title}</h2>
          <ul className="sheet divide-y divide-rule">{items.map((it) => item(it, field, kind, key === "objections" ? `Suggested response: ${String(it.recommended_response)}` : key === "pricing_and_feature_restrictions" ? `Why it matters: ${String(it.why_it_matters)}` : key === "do_not_claim" ? `Why: ${String(it.reason)}` : undefined))}</ul></section>;
      })}
      {c.discovery_questions.length > 0 && <section aria-labelledby="dq"><h2 id="dq" className="mb-2 text-lg font-bold">Sales discovery questions <span className="text-sm font-normal text-slate">(analysis)</span></h2><ul className="sheet divide-y divide-rule">{c.discovery_questions.map((q) => <li key={q} className="px-4 py-3">{q}</li>)}</ul></section>}
      {c.unresolved_questions.length > 0 && <section aria-labelledby="uq"><h2 id="uq" className="mb-2 text-lg font-bold">Unresolved questions</h2><ul className="sheet divide-y divide-rule">{c.unresolved_questions.map((q) => <li key={q} className="px-4 py-3">{q}</li>)}</ul></section>}
      <section aria-labelledby="src"><h2 id="src" className="mb-2 text-lg font-bold">Source references</h2>
        <ul className="sheet divide-y divide-rule text-sm">{evidence.filter((e) => e.validation_status === "VALID" && e.review_status !== "EXCLUDED" && e.review_status !== "DUPLICATE").map((e) => (
          <li key={e.id} className="grid gap-1 px-4 py-2.5 sm:grid-cols-[3rem_1fr]"><span className="font-bold">{e.ref}</span><span><button className="text-left font-medium text-action underline underline-offset-2" onClick={() => setInspect(e)}>{e.claim_text}</button>
            <span className="block text-slate">{e.source?.page_title} · {e.source?.origin_label}</span></span></li>))}</ul></section>
      {inspect?.source && <SourceDialog runId={id} sourceId={inspect.source.id} highlight={inspect.char_start !== null && inspect.char_end !== null ? { start: inspect.char_start!, end: inspect.char_end! } : null} onClose={() => setInspect(null)} />}
    </div>
  );
}
