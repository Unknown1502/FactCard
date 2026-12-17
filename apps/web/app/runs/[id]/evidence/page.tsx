"use client";
import { filterEvidence } from "@/lib/evidence";
import { use, useCallback, useEffect, useMemo, useState } from "react";
import { api, type Evidence } from "@/lib/api";
import ChallengeDialog from "@/components/ChallengeDialog";
import EvidenceCard from "@/components/EvidenceCard";
import { MarkerLegend } from "@/components/Marker";
import { useRun } from "@/components/RunProvider";
import SourceDialog from "@/components/SourceDialog";
import { EmptyState, ErrorState, Notice, Spinner } from "@/components/ui";

export default function EvidenceExplorer({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { run, refresh } = useRun();
  const [items, setItems] = useState<Evidence[] | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [f, setF] = useState({ category: "", label: "", review: "", q: "", showQuarantined: true });
  const [sort, setSort] = useState("ref");
  const [inspect, setInspect] = useState<Evidence | null>(null);
  const [challenge, setChallenge] = useState<Evidence | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const load = useCallback(() => { api.evidence(id).then((r) => { setItems(r.items); setError(null); }).catch(setError); }, [id]);
  useEffect(load, [load, run?.current_revision, run?.status]);

  const shown = useMemo(() => filterEvidence(items ?? [], f, sort), [items, f, sort]);
  const canReview = run?.status === "REVIEW_REQUIRED" || run?.status === "APPROVED";

  async function review(e: Evidence, status: "ACCEPTED" | "EXCLUDED" | "DUPLICATE") {
    try {
      const r = await api.review(id, e.id, status);
      setMsg(r.analysis_stale ? "Saved. This changes which evidence is included, so re-run the analysis from the decision room before approving." : null);
      load(); void refresh();
    } catch (x) { setMsg(x instanceof Error ? x.message : "Could not save."); }
  }

  if (error) return <ErrorState error={error} retry={load} />;
  if (!items) return <Spinner label="Loading evidence" />;
  if (items.length === 0) return <EmptyState title="No evidence yet">Evidence cards appear after claims have been extracted and their quotations verified against the stored sources.</EmptyState>;
  const select = (label: string, key: "category" | "label" | "review", opts: [string, string][]) => (
    <div><label className="label" htmlFor={`f-${key}`}>{label}</label>
      <select id={`f-${key}`} className="input" value={f[key]} onChange={(e) => setF({ ...f, [key]: e.target.value })}><option value="">All</option>{opts.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></div>);

  return (
    <div className="space-y-5">
      <div className="space-y-2"><MarkerLegend /><p className="text-sm text-slate">“Source-stated” means the captured page says it. Each quotation was checked to exist in the stored page text.</p></div>
      {msg && <Notice tone="warn">{msg}</Notice>}
      <form role="search" aria-label="Filter evidence" onSubmit={(e) => e.preventDefault()} className="sheet grid gap-3 p-3 sm:grid-cols-3 lg:grid-cols-6">
        <div className="sm:col-span-3 lg:col-span-2"><label className="label" htmlFor="f-q">Search</label><input id="f-q" className="input" value={f.q} onChange={(e) => setF({ ...f, q: e.target.value })} placeholder="Claim or quotation text" /></div>
        {select("Category", "category", ["PRICE", "FEATURE", "LIMIT", "CONTRACT", "IMPLEMENTATION", "SECURITY", "POSITIONING", "OTHER"].map((c) => [c, c.toLowerCase()]))}
        {select("Evidence label", "label", [["SOURCE_STATED", "Source-stated"], ["INFERENCE", "Inference"], ["CONFLICT", "Conflict"], ["INSUFFICIENT_EVIDENCE", "Insufficient evidence"], ["OUTDATED_SOURCE", "Outdated source"]])}
        {select("Your review", "review", [["PENDING", "Not reviewed"], ["ACCEPTED", "Accepted"], ["EXCLUDED", "Excluded"], ["CHALLENGED", "Challenged"]])}
        <div><label className="label" htmlFor="f-sort">Sort by</label><select id="f-sort" className="input" value={sort} onChange={(e) => setSort(e.target.value)}><option value="ref">Order found</option><option value="category">Category</option><option value="label">Evidence label</option><option value="source">Source</option></select></div>
        <label className="flex items-center gap-2 text-sm sm:col-span-3 lg:col-span-6"><input type="checkbox" checked={f.showQuarantined} onChange={(e) => setF({ ...f, showQuarantined: e.target.checked })} />Show claims that failed verification (quarantined)</label>
      </form>
      <p className="text-sm text-slate" aria-live="polite">{shown.length} of {items.length} shown</p>
      {shown.length === 0 ? <EmptyState title="Nothing matches these filters" action={<button className="btn-secondary" onClick={() => setF({ category: "", label: "", review: "", q: "", showQuarantined: true })}>Clear filters</button>} /> : (
        <div className="space-y-3">{shown.map((e) => <EvidenceCard key={e.id} e={e} actions={{ disabled: !canReview, onInspect: setInspect, onReview: review, onChallenge: setChallenge }} />)}</div>
      )}
      {!canReview && <p className="text-sm text-slate">Review actions unlock when the analysis has finished.</p>}
      {inspect?.source && <SourceDialog runId={id} sourceId={inspect.source.id} highlight={inspect.char_start !== null && inspect.char_end !== null ? { start: inspect.char_start, end: inspect.char_end } : null} onClose={() => setInspect(null)} />}
      {challenge && <ChallengeDialog runId={id} claim={challenge} onClose={() => setChallenge(null)} onSubmitted={() => { setMsg("Challenge recorded. Re-analysing as a new revision."); void refresh(); }} />}
    </div>
  );
}
