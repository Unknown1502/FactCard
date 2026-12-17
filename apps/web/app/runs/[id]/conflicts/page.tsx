"use client";
import { use, useCallback, useEffect, useState } from "react";
import { api, type ConflictsResponse, type Evidence } from "@/lib/api";
import EvidenceCard from "@/components/EvidenceCard";
import { useRun } from "@/components/RunProvider";
import SourceDialog from "@/components/SourceDialog";
import { EmptyState, ErrorState, Notice, Spinner } from "@/components/ui";

const HYP: Record<string, string> = { SUPPORTED: "Supported by the evidence", CONTRADICTED: "Contradicted by the evidence", MIXED: "Mixed evidence", INSUFFICIENT_EVIDENCE: "Not enough evidence" };

export default function Conflicts({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { run } = useRun();
  const [data, setData] = useState<ConflictsResponse | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [inspect, setInspect] = useState<Evidence | null>(null);
  const load = useCallback(() => { api.conflicts(id).then(setData).catch(setError); }, [id]);
  useEffect(load, [load, run?.current_revision, run?.status]);
  if (error) return <ErrorState error={error} retry={load} />;
  if (!data) return <Spinner label="Loading conflicts" />;
  const none = !data.conflicts.length && !data.conditions_and_traps.length && !data.hypothesis_assessment.length;
  if (none && !data.research_gaps.length) return <EmptyState title="No conflict analysis yet">Conflicts, conditions and open questions appear once the auditor stage has finished and been verified.</EmptyState>;
  const quote = (c: Evidence) => (
    <figure key={c.id} className="rounded-lg border border-rule bg-surface p-3">
      <figcaption className="mb-1 flex items-center justify-between gap-2 text-[13px] text-slate"><span className="font-bold text-ink">{c.ref}</span><span>{c.source?.page_title ?? "source"} · {c.source?.origin_label}</span></figcaption>
      <p className="font-semibold leading-snug">{c.claim_text}</p>
      <blockquote className="mt-1.5 border-l-[3px] border-conflict bg-wash px-3 py-1.5 text-[14.5px]">{c.quote}</blockquote>
      <button className="btn-quiet mt-1 -ml-2.5" onClick={() => setInspect(c)}>Inspect source</button>
    </figure>
  );
  return (
    <div className="space-y-8">
      <Notice tone="info">Contradictions are reported only when comparable contexts disagree (same plan, region, billing period). Everything here cites verified quotations. FactCard shows both sides and does not pick a winner.</Notice>
      <section aria-labelledby="conf"><h2 id="conf" className="mb-3 text-lg font-bold">Conflicting evidence ({data.conflicts.length})</h2>
        {data.conflicts.length === 0 ? <EmptyState title="No verified conflicts found">That does not prove the sources agree. It means no two verified claims were found to contradict each other.</EmptyState> : (
          <div className="space-y-5">{data.conflicts.map((c) => (
            <article key={c.id} className="sheet p-4"><h3 className="text-[17px] font-bold">{c.title}</h3>
              <div className="mt-3 grid gap-3 md:grid-cols-2">{c.claims.map(quote)}</div>
              <dl className="mt-3 space-y-1.5 text-sm"><div><dt className="inline font-semibold">Why they may conflict: </dt><dd className="inline">{c.why_they_conflict}</dd></div>
                <div><dt className="inline font-semibold">What can be concluded: </dt><dd className="inline">{c.what_can_be_concluded}</dd></div>
                <div><dt className="inline font-semibold text-infer">Still unknown: </dt><dd className="inline">{c.what_remains_unknown}</dd></div></dl>
              <p className="mt-2 text-xs text-slate">Analysis by the auditor model; the quotations above were verified by software.</p></article>))}</div>)}
        {data.quarantined_conflicts.length > 0 && <details className="mt-3 text-sm"><summary className="cursor-pointer font-semibold text-conflict">{data.quarantined_conflicts.length} proposed conflict(s) were quarantined</summary>
          <ul className="mt-2 list-disc space-y-1 pl-5">{data.quarantined_conflicts.map((c) => <li key={c.id}><strong>{c.title}</strong>: {c.validation_reason}</li>)}</ul></details>}
      </section>

      {data.conditions_and_traps.length > 0 && <section aria-labelledby="cond"><h2 id="cond" className="mb-3 text-lg font-bold">Fine print and conditions</h2>
        <ul className="sheet divide-y divide-rule">{data.conditions_and_traps.map((c, i) => <li key={i} className="px-4 py-3 text-sm"><p className="font-semibold">{c.condition}</p><p className="text-slate">Implication for you (analysis): {c.founder_implication}</p></li>)}</ul></section>}

      {data.hypothesis_assessment.length > 0 && <section aria-labelledby="hyp"><h2 id="hyp" className="mb-3 text-lg font-bold">Your hypothesis, tested</h2>
        <ul className="sheet divide-y divide-rule">{data.hypothesis_assessment.map((h, i) => <li key={i} className="px-4 py-3 text-sm"><p className="font-semibold">{h.hypothesis_part} <span className="ml-2 font-normal text-slate">{HYP[h.status] ?? h.status}</span></p><p>{h.reason}</p>{h.validator_note && <p className="mt-1 text-[13px] text-infer">{h.validator_note}</p>}</li>)}</ul></section>}

      {data.insufficient_evidence.length > 0 && <section aria-labelledby="ins"><h2 id="ins" className="mb-3 text-lg font-bold">Insufficient evidence ({data.insufficient_evidence.length})</h2>
        <p className="mb-3 text-sm text-slate">A missing or undisclosed price is not zero, and “contact sales” is neither cheap nor expensive.</p>
        <div className="space-y-3">{data.insufficient_evidence.map((e) => <EvidenceCard key={e.id} e={e} />)}</div></section>}

      {data.research_gaps.length > 0 && <section aria-labelledby="gaps"><h2 id="gaps" className="mb-3 text-lg font-bold">Research gaps</h2><ul className="list-disc space-y-1 pl-5 text-sm">{data.research_gaps.map((g, i) => <li key={i}>{g}</li>)}</ul></section>}
      {inspect?.source && <SourceDialog runId={id} sourceId={inspect.source.id} highlight={inspect.char_start !== null && inspect.char_end !== null ? { start: inspect.char_start!, end: inspect.char_end! } : null} onClose={() => setInspect(null)} />}
    </div>
  );
}
