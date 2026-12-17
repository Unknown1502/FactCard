"use client";
import { use, useCallback, useEffect, useState } from "react";
import { api, type AiUsage, type TimeReport } from "@/lib/api";
import { useRun } from "@/components/RunProvider";
import { ErrorState, Notice, Spinner } from "@/components/ui";
import { fmtDuration } from "@/lib/format";

function Stopwatch({ runId, onSaved }: { runId: string; onSaved: () => void }) {
  const key = `factcard-baseline-${runId}`;
  const [startedAt, setStartedAt] = useState<number | null>(null);
  const [now, setNow] = useState(Date.now());
  useEffect(() => { const v = localStorage.getItem(key); if (v) setStartedAt(Number(v)); }, [key]);
  useEffect(() => { if (!startedAt) return; const t = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(t); }, [startedAt]);
  const start = () => { const t = Date.now(); localStorage.setItem(key, String(t)); setStartedAt(t); setNow(t); };
  async function stop() {
    if (!startedAt) return;
    const seconds = Math.max(1, Math.round((Date.now() - startedAt) / 1000));
    await api.setBaseline(runId, seconds, "MEASURED", "Founder-timed manual run (stopwatch)");
    localStorage.removeItem(key); setStartedAt(null); onSaved();
  }
  return (
    <div className="space-y-2">
      <p className="text-sm text-slate">Do the same job by hand (open the pages, find pricing and limits, write the battlecard) with this timer running. Only a timed run is called “measured”.</p>
      <p className="text-2xl font-bold tabular-nums" role="timer" aria-live="off">{startedAt ? fmtDuration((now - startedAt) / 1000) : "0s"}</p>
      {startedAt ? <button className="btn-primary" onClick={stop}>Stop and save as measured baseline</button> : <button className="btn-secondary" onClick={start}>Start manual timer</button>}
    </div>);
}

export default function TimeSaved({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { run, refresh } = useRun();
  const [t, setT] = useState<TimeReport | null>(null);
  const [ai, setAi] = useState<AiUsage | null>(null);
  const [est, setEst] = useState("");
  const [error, setError] = useState<unknown>(null);
  const load = useCallback(() => { api.metrics(id).then((m) => { setT(m.time); setAi(m.ai_usage); setError(null); }).catch(setError); }, [id]);
  useEffect(load, [load, run?.status, run?.review_active_seconds]);
  if (error) return <ErrorState error={error} retry={load} />;
  if (!t || !ai) return <Spinner label="Loading time report" />;
  const a = t.assisted;
  const rows: [string, string, string][] = [
    ["Automated collection", fmtDuration(a.collection_seconds), "Measured: fetching and extracting pages"],
    ["Agent processing", fmtDuration(a.agent_processing_seconds), `Measured, includes re-analysis after challenges. Model inference alone: ${fmtDuration(a.model_inference_seconds)}`],
    ["Your review (active)", fmtDuration(a.human_review_active_seconds), "Measured while the review screens are open and you are active"],
  ];
  return (
    <div className="max-w-4xl space-y-7">
      <section aria-labelledby="sav" className="sheet p-5">
        <h2 id="sav" className="text-lg font-bold">Time saved</h2>
        {t.saving.status === "CALCULATED" ? (
          <><p className="mt-2 text-3xl font-bold tabular-nums">{t.saving.seconds! >= 0 ? "" : "−"}{fmtDuration(Math.abs(t.saving.seconds!))} <span className="text-lg font-semibold text-slate">({t.saving.percent}%)</span></p>
            <p className="mt-1 text-sm"><strong>{t.baseline.label}</strong>. {t.saving.message} {t.saving.seconds! < 0 && "The assisted workflow took longer than your baseline; this is reported as measured."}</p></>
        ) : <p className="mt-2 text-xl font-semibold">{t.saving.status === "NO_BASELINE" ? "Baseline not recorded" : t.saving.status === "REPLAY_NOT_MEASURED" ? "Not measured: replayed recording" : "Not yet calculated"}<span className="block text-sm font-normal text-slate">{t.saving.message === "Baseline not recorded" ? "Record a manual baseline below to compare. FactCard will not invent one." : t.saving.message}</span></p>}
        <p className="mt-3 text-xs text-slate">Time saved = manual baseline − total assisted time. Baselines are labelled measured (timed) or estimated (your guess) and are never mixed.</p>
      </section>
      <section aria-labelledby="brk"><h2 id="brk" className="mb-2 text-lg font-bold">Assisted workflow</h2>
        <table className="sheet w-full text-left text-sm"><caption className="sr-only">Assisted time breakdown</caption><thead className="border-b border-rule text-[13px] text-slate"><tr><th scope="col" className="px-4 py-2">Step</th><th scope="col" className="px-3 py-2">Time</th><th scope="col" className="px-3 py-2">Basis</th></tr></thead>
          <tbody className="divide-y divide-rule">{rows.map(([k, v, b]) => <tr key={k}><th scope="row" className="px-4 py-2.5 font-semibold">{k}</th><td className="px-3 py-2.5 tabular-nums">{v}</td><td className="px-3 py-2.5 text-slate">{b}</td></tr>)}
            <tr className="bg-wash"><th scope="row" className="px-4 py-2.5 font-bold">Total assisted time</th><td className="px-3 py-2.5 font-bold tabular-nums">{a.complete ? fmtDuration(a.total_seconds) : `${fmtDuration(a.total_seconds)} so far`}</td><td className="px-3 py-2.5 text-slate">{a.complete ? "Workflow approved" : "Review not finished"}</td></tr></tbody></table>
        <ul className="mt-2 list-disc space-y-0.5 pl-5 text-[13px] text-slate">{a.notes.map((n) => <li key={n}>{n}</li>)}{a.workflow_wall_clock_seconds !== null && <li>Wall-clock from start to approval (including idle time): {fmtDuration(a.workflow_wall_clock_seconds)}. Not used in the saving.</li>}</ul>
      </section>
      <section aria-labelledby="bl" className="sheet space-y-4 p-5"><h2 id="bl" className="text-lg font-bold">Manual baseline</h2>
        <p className="text-sm">Current: <strong>{t.baseline.label}</strong>{t.baseline.seconds ? ` · ${fmtDuration(t.baseline.seconds)}` : ""}</p>
        <Stopwatch runId={id} onSaved={() => { load(); void refresh(); }} />
        <form className="flex flex-wrap items-end gap-2 border-t border-rule pt-4" onSubmit={async (e) => { e.preventDefault(); const m = Number(est); if (m > 0) { await api.setBaseline(id, Math.round(m * 60), "ESTIMATED", "Founder estimate"); setEst(""); load(); void refresh(); } }}>
          <div><label className="label" htmlFor="est">Or enter an estimate (minutes)</label><input id="est" type="number" min="1" className="input w-40" value={est} onChange={(e) => setEst(e.target.value)} /></div>
          <button className="btn-secondary">Save as estimate</button><p className="hint w-full">Estimates are labelled “estimated” everywhere and are not treated as measured.</p></form>
      </section>
      <section aria-labelledby="ai"><h2 id="ai" className="mb-2 text-lg font-bold">Local model usage</h2>
        {ai.total_calls === 0 ? <Notice tone="info">No model calls yet.</Notice> : (
          <><p className="text-sm">{ai.total_calls} call(s) to <strong>{ai.models.join(", ")}</strong>{ai.replayed_calls ? ` (${ai.replayed_calls} replayed from a recording)` : ", run locally"}.</p>
            <table className="sheet mt-2 w-full text-left text-sm"><thead className="border-b border-rule text-[13px] text-slate"><tr><th scope="col" className="px-4 py-2">Agent</th><th scope="col" className="px-3 py-2">Calls</th><th scope="col" className="px-3 py-2">Prompt tokens</th><th scope="col" className="px-3 py-2">Output tokens</th></tr></thead>
              <tbody className="divide-y divide-rule">{Object.entries(ai.by_agent).map(([k, v]) => <tr key={k}><th scope="row" className="px-4 py-2 font-semibold">{k.toLowerCase().replace(/_/g, " ")}</th><td className="px-3 py-2">{v.calls}{v.failed_calls ? ` (${v.failed_calls} failed)` : ""}</td><td className="px-3 py-2 tabular-nums">{v.tokens_reported_calls ? v.prompt_tokens.toLocaleString() : "Not reported"}</td><td className="px-3 py-2 tabular-nums">{v.tokens_reported_calls ? v.completion_tokens.toLocaleString() : "Not reported"}</td></tr>)}</tbody></table>
            <p className="mt-1 text-xs text-slate">{ai.token_note}</p></>)}
      </section>
    </div>
  );
}
