"use client";
import { use, useCallback, useEffect, useState } from "react";
import { api, type Battlecard, type Diff, type Evidence, type History } from "@/lib/api";
import ApprovalPanel from "@/components/ApprovalPanel";
import ChallengeBox from "@/components/ChallengeBox";
import { useRun } from "@/components/RunProvider";
import { EmptyState, ErrorState, Notice, Spinner } from "@/components/ui";
import { fmtDateTime } from "@/lib/format";

const SECTION_LABEL: Record<string, string> = { competitor_overview: "Competitor overview", pricing_and_feature_restrictions: "Pricing and feature restrictions", competitor_weaknesses: "Potential weaknesses", where_we_can_differentiate: "Where we may win", where_competitor_may_be_stronger: "Where the competitor may win", positioning_opportunities: "Positioning opportunities", objections: "Objections", do_not_claim: "Do not claim", discovery_questions: "Discovery questions", unresolved_questions: "Unresolved questions" };

function citedIds(c: Battlecard["content"]): string[] {
  const ids = new Set<string>();
  Object.values(c).forEach((v) => { if (Array.isArray(v)) v.forEach((it) => { if (it && typeof it === "object" && "claim_ids" in it) (it as { claim_ids: string[] }).claim_ids.forEach((i) => ids.add(i)); }); });
  return [...ids];
}

export default function DecisionRoom({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { run, refresh } = useRun();
  const [card, setCard] = useState<Battlecard | null>(null);
  const [evidence, setEvidence] = useState<Evidence[]>([]);
  const [history, setHistory] = useState<History | null>(null);
  const [diff, setDiff] = useState<Diff | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const [h, ev] = await Promise.all([api.history(id), api.evidence(id)]);
      setHistory(h); setEvidence(ev.items);
      const rev = run?.current_revision || 1;
      if (run?.has_battlecard) setCard(await api.battlecard(id, rev));
      if (rev > 1 && h.revisions.some((r) => r.revision === rev - 1) && h.revisions.some((r) => r.revision === rev)) setDiff((await api.compare(id, rev - 1, rev)).diff); else setDiff(null);
      setError(null);
    } catch (e) { setError(e); }
  }, [id, run?.current_revision, run?.has_battlecard, run?.status]);
  useEffect(() => { void load(); }, [load]);

  if (error) return <ErrorState error={error} retry={() => void load()} />;
  if (!run || !history) return <Spinner label="Opening decision room" />;
  if (!card && !["ANALYZING", "CHALLENGE_PENDING", "VALIDATING"].includes(run.status)) return <EmptyState title="Nothing to decide yet">The decision room opens when the first battlecard has been generated and verified.</EmptyState>;
  if (!card) return <Spinner label="Analysis in progress" />;

  const cited = citedIds(card.content);
  const byId = new Map(evidence.map((e) => [e.id, e]));
  const acceptedCount = cited.filter((c) => byId.get(c)?.review_status === "ACCEPTED").length;
  const working = ["ANALYZING", "CHALLENGE_PENDING", "VALIDATING"].includes(run.status);

  async function acceptAll() {
    setBusy(true);
    try { for (const cid of cited) if (byId.get(cid)?.review_status !== "ACCEPTED") await api.review(id, cid, "ACCEPTED"); await refresh(); await load(); } finally { setBusy(false); }
  }
  async function reapply() { setBusy(true); try { await api.challenge(id, { kind: "APPLY_REVIEW", challenge_text: "" }); await refresh(); } finally { setBusy(false); } }
  const changed = () => { void refresh(); void load(); };

  return (
    <div className="grid gap-7 lg:grid-cols-[1.25fr_1fr]">
      <div className="space-y-6">
        {working && <Notice tone="info" title="Re-analysing with your context"><Spinner label="Running the auditor and synthesizer, then verifying" /></Notice>}
        {run.status === "FAILED" && <Notice tone="error" title="Re-analysis stopped">{run.failure_reason}<p className="mt-1">Your previous revision is intact. Retry from the Progress tab.</p></Notice>}
        {run.analysis_stale && <Notice tone="warn" title="Your review decisions changed the evidence set" action={<button className="btn-secondary" onClick={reapply} disabled={busy || run.status !== "REVIEW_REQUIRED"}>Re-run analysis</button>}>The current battlecard was written before you excluded or changed claims. Re-run it before approving.</Notice>}

        <section aria-labelledby="kf"><h2 id="kf" className="mb-2 text-lg font-bold">Key findings <span className="text-sm font-normal text-slate">(revision {card.revision}, analysis)</span></h2>
          <p className="sheet p-4 text-[15px] leading-relaxed">{card.content.executive_summary}</p>
          {card.content.executive_summary_warning && <Notice tone="warn">{card.content.executive_summary_warning}</Notice>}
          {(card.analysis.hypothesis_assessment as { hypothesis_part: string; status: string; reason: string }[] | undefined)?.length ? (
            <ul className="sheet mt-3 divide-y divide-rule">{(card.analysis.hypothesis_assessment as { hypothesis_part: string; status: string; reason: string }[]).map((h, i) => <li key={i} className="px-4 py-2.5 text-sm"><strong>{h.hypothesis_part}</strong> <span className="text-slate">· {h.status.toLowerCase().replace(/_/g, " ")}</span><p>{h.reason}</p></li>)}</ul>) : null}
        </section>

        <section aria-labelledby="unc"><h2 id="unc" className="mb-2 text-lg font-bold">Uncertainty to accept</h2>
          <ul className="sheet divide-y divide-rule text-sm">
            <li className="px-4 py-2.5">{((card.analysis.conflicts as unknown[]) ?? []).length} verified conflict(s) · {((card.analysis.research_gaps as unknown[]) ?? []).length} research gap(s) · {card.content.do_not_claim.length} “do not claim” warning(s)</li>
            {card.content.unresolved_questions.map((q, i) => <li key={i} className="px-4 py-2.5">{q}</li>)}
            {card.content.ideas_needing_founder_evidence.map((x, i) => <li key={`i${i}`} className="px-4 py-2.5"><strong>Idea needing your evidence:</strong> {x.recommendation}<br /><span className="text-slate">{x.reason}</span></li>)}
          </ul>
          {card.validation_report.quarantined_count > 0 && <details className="mt-2 text-sm"><summary className="cursor-pointer font-semibold">{card.validation_report.quarantined_count} generated item(s) were removed by validation</summary>
            <ul className="mt-1 list-disc space-y-1 pl-5">{card.validation_report.quarantined_items.map((q, i) => <li key={i}><span className="text-slate">{SECTION_LABEL[q.section] ?? q.section}:</span> “{q.item}” — {q.reason}</li>)}</ul></details>}
        </section>

        <section aria-labelledby="rv"><h2 id="rv" className="mb-2 text-lg font-bold">Original vs revised</h2>
          {!diff ? <p className="text-sm text-slate">No revision yet. When you challenge the analysis, the original and revised recommendations are compared here and both are kept.</p> : (
            <div className="sheet space-y-3 p-4 text-sm">
              <div className="grid gap-3 md:grid-cols-2"><div><p className="font-semibold text-slate">Original (revision {card.revision - 1})</p><p>{diff.old_executive_summary}</p></div><div><p className="font-semibold text-action-dark">Revised (revision {card.revision})</p><p>{diff.new_executive_summary}</p></div></div>
              {!diff.changed && <p className="text-slate">The revised analysis is the same as the original in every section.</p>}
              {Object.entries(diff.sections).filter(([, v]) => v.added.length || v.removed.length).map(([k, v]) => (
                <div key={k}><p className="font-semibold">{SECTION_LABEL[k] ?? k}</p>
                  <ul className="mt-1 space-y-1">{v.removed.map((t) => <li key={"r" + t} className="rounded bg-[#FBE9ED] px-2 py-1"><span className="font-semibold">Removed:</span> {t}</li>)}{v.added.map((t) => <li key={"a" + t} className="rounded bg-[#E3F3EF] px-2 py-1"><span className="font-semibold">Added:</span> {t}</li>)}</ul></div>))}
            </div>)}
        </section>
      </div>

      <div className="space-y-6">
        <section className="sheet space-y-2 p-4" aria-labelledby="chk"><h3 id="chk" className="text-base font-bold">Evidence you are relying on</h3>
          <p className="text-sm"><strong className="tabular-nums">{acceptedCount} of {cited.length}</strong> cited claims accepted by you.</p>
          <div className="flex flex-wrap gap-2"><button className="btn-secondary" onClick={acceptAll} disabled={busy || run.status !== "REVIEW_REQUIRED" || acceptedCount === cited.length}>Accept all cited claims</button>
            <a className="btn-quiet" href={`/runs/${id}/evidence`}>Review one by one</a></div>
          <p className="hint">Approval requires every claim used in the battlecard to be accepted by you.</p></section>
        <ChallengeBox runId={id} disabled={run.status !== "REVIEW_REQUIRED" && run.status !== "APPROVED"} onDone={changed} />
        <ApprovalPanel run={run} onChanged={changed} />
        <section aria-labelledby="trail"><h3 id="trail" className="mb-2 text-base font-bold">Review history</h3>
          {history.events.length === 0 ? <p className="text-sm text-slate">No activity yet.</p> : (
            <ol className="sheet max-h-80 divide-y divide-rule overflow-y-auto text-[13px]">{[...history.events].reverse().map((e) => <li key={e.id} className="px-3 py-2"><span className="font-semibold">{e.type.toLowerCase().replace(/_/g, " ")}</span> <span className="text-slate">· {e.actor.toLowerCase()} · rev {e.revision} · {fmtDateTime(e.created_at)}</span>
              {e.type === "CHALLENGE_SUBMITTED" && <p className="mt-0.5 text-ink">“{String(e.payload.text)}”</p>}</li>)}</ol>)}
        </section>
      </div>
    </div>
  );
}
