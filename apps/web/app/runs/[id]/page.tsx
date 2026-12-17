"use client";
import Link from "next/link";
import { use, useState } from "react";
import { api } from "@/lib/api";
import { OriginBadge } from "@/components/Provenance";
import { useRun } from "@/components/RunProvider";
import ManualSourceForm from "@/components/ManualSourceForm";
import { EmptyState, Notice, Spinner } from "@/components/ui";
import { FAILURE_HELP, fmtDateTime, fmtDuration, STAGE_LABEL, typeLabel } from "@/lib/format";

export default function Progress({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { run, refresh } = useRun();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  if (!run) return null;

  async function start() {
    setBusy(true); setErr(null);
    try { await api.execute(id); await refresh(); } catch (e) { setErr(e instanceof Error ? e.message : "Could not start."); } finally { setBusy(false); }
  }
  const canEditSources = run.status === "CREATED" || (run.status === "FAILED" && run.current_revision <= 1);
  const problemSources = run.sources.filter((s) => s.fetch_status === "FAILED" || s.fetch_status === "PARTIAL");
  const running = run.job_running || ["COLLECTING", "COLLECTION_PARTIAL", "EVIDENCE_READY", "ANALYZING", "VALIDATING", "CHALLENGE_PENDING"].includes(run.status);

  return (
    <div className="space-y-7">
      {run.status === "FAILED" && (
        <Notice tone="error" title="This research stopped" action={<button className="btn-secondary" onClick={start} disabled={busy}>Retry from where it stopped</button>}>
          <p>{run.failure_reason ?? "An error occurred."}</p>
          <p className="mt-1 text-slate">Completed work is kept. Retrying resumes at the first unfinished stage.</p>
        </Notice>
      )}
      {run.status === "CREATED" && !running && (
        <Notice tone="info" title="Ready to collect" action={<button className="btn-primary" onClick={start} disabled={busy}>Start research</button>}>Nothing has been fetched yet.</Notice>
      )}
      {run.status === "REVIEW_REQUIRED" && (
        <Notice tone="good" title="Analysis finished. Your review is needed." action={<Link className="btn-primary" href={`/runs/${id}/decision`}>Open decision room</Link>}>
          {run.counts.claims_valid} claims have verified quotations{run.counts.claims_quarantined ? `; ${run.counts.claims_quarantined} generated claim(s) failed verification and were quarantined` : ""}.
        </Notice>
      )}
      {err && <Notice tone="error">{err}</Notice>}
      {run.coverage && run.coverage.status === "PARTIAL" && (
        <Notice tone="warn" title="Partial analysis: not all evidence was analysed">
          <p>{run.coverage.chunks_analysed_ok} of {run.coverage.chunks_total} page sections were analysed successfully{run.coverage.chunks_failed ? `; ${run.coverage.chunks_failed} failed in ${run.coverage.batches_failed} model call(s)` : ""}{run.coverage.chunks_skipped_budget ? `; ${run.coverage.chunks_skipped_budget} were left out by the analysis budget` : ""}.{run.coverage.retries ? ` ${run.coverage.retries} retr${run.coverage.retries === 1 ? "y" : "ies"} were used.` : ""}</p>
          <p className="mt-1">Claims and conflicts below are based only on the analysed sections. Approval requires you to acknowledge this.</p>
        </Notice>
      )}
      {run.coverage && run.coverage.status === "COMPLETE" && (
        <p className="text-sm text-slate">Analysis complete: {run.coverage.chunks_analysed_ok} of {run.coverage.chunks_total} page sections analysed{run.coverage.retries ? `, ${run.coverage.retries} model retr${run.coverage.retries === 1 ? "y" : "ies"} needed` : ""}.</p>
      )}

      <section aria-labelledby="stages">
        <h2 id="stages" className="mb-3 text-lg font-bold">Workflow</h2>
        <ol className="sheet divide-y divide-rule">
          {run.stages.map((s) => (
            <li key={s.stage} className="grid gap-x-4 gap-y-1 px-4 py-3 sm:grid-cols-[1.2rem_13rem_1fr_6rem] sm:items-start">
              <span aria-hidden className="mt-0.5 text-base leading-none">{{ COMPLETED: "✓", PARTIAL: "◆", RUNNING: "◔", FAILED: "✕", SKIPPED: "–", PENDING: "○" }[s.status]}</span>
              <span className="font-semibold">{STAGE_LABEL[s.stage]}<span className="sr-only"> — {s.status.toLowerCase()}</span></span>
              <span className="text-sm text-slate">
                {s.status === "RUNNING" && <span className="mb-1.5 block"><span className="indeterminate block h-1.5 w-40 rounded-full" role="progressbar" aria-label={`${STAGE_LABEL[s.stage]} in progress`} /><span className="text-xs">In progress. Duration unknown until it finishes.</span></span>}
                {s.status === "PENDING" && "Waiting"}
                {s.status === "SKIPPED" && (s.detail ?? "Skipped")}
                {(s.status === "COMPLETED" || s.status === "PARTIAL") && <span className={s.status === "PARTIAL" ? "font-medium text-infer" : undefined}>{s.status === "PARTIAL" && "Partial. "}{s.detail}</span>}
                {s.status === "FAILED" && <span className="font-medium text-conflict">{s.error}</span>}
              </span>
              <span className="text-sm tabular-nums text-slate sm:text-right">{s.status === "COMPLETED" || s.status === "PARTIAL" ? fmtDuration(s.duration_seconds) : ""}</span>
            </li>
          ))}
        </ol>
        {running && <div className="mt-3"><Spinner label="Working. This page updates from the server" /></div>}
      </section>

      <section aria-labelledby="sources">
        <h2 id="sources" className="mb-3 text-lg font-bold">Sources</h2>
        {run.sources.length === 0 ? <EmptyState title="No sources yet">Add a competitor page URL or paste page text.</EmptyState> : (
          <div className="sheet overflow-x-auto">
            <table className="w-full min-w-[640px] text-left text-sm">
              <caption className="sr-only">Collected sources with provenance</caption>
              <thead className="border-b border-rule text-[13px] text-slate"><tr><th scope="col" className="px-4 py-2 font-semibold">Page</th><th scope="col" className="px-3 py-2 font-semibold">Type</th><th scope="col" className="px-3 py-2 font-semibold">Origin</th><th scope="col" className="px-3 py-2 font-semibold">Retrieved</th><th scope="col" className="px-3 py-2 font-semibold">Status</th></tr></thead>
              <tbody className="divide-y divide-rule">
                {run.sources.map((s) => {
                  const url = s.final_url ?? s.submitted_url;
                  return (
                    <tr key={s.id} className="align-top">
                      <td className="max-w-[22rem] px-4 py-2.5"><span className="block font-medium">{s.page_title ?? (url ? new URL(url).hostname : "Untitled")}</span>
                        {url && <a href={url} target="_blank" rel="noopener noreferrer" className="block truncate text-action underline underline-offset-2" title={url}>{url}</a>}
                        {s.injection_flags.length > 0 && <span className="mt-1 block text-[13px] font-semibold text-infer">Contains text addressed to AI systems. It is treated as page text and ignored.</span>}
                        {s.duplicate_of_source_id && <span className="block text-[13px] text-slate">Duplicate of another source; not analysed twice.</span>}</td>
                      <td className="px-3 py-2.5">{typeLabel(s.source_type)}</td>
                      <td className="px-3 py-2.5"><OriginBadge origin={s.origin} label={s.origin_label} /></td>
                      <td className="px-3 py-2.5 tabular-nums">{fmtDateTime(s.collected_at)}</td>
                      <td className="px-3 py-2.5">
                        {s.fetch_status === "SUCCESS" && <span className="font-semibold text-stated">Collected</span>}
                        {s.fetch_status === "PENDING" && <span className="text-slate">Not fetched yet</span>}
                        {(s.fetch_status === "FAILED" || s.fetch_status === "PARTIAL") && (
                          <span><span className="font-semibold text-conflict">{s.fetch_status === "FAILED" ? "Failed" : "Little text"}{s.failure_category ? ` · ${s.failure_category}` : ""}</span>
                            <span className="block text-[13px] text-slate">{FAILURE_HELP[s.failure_category ?? ""] ?? s.failure_reason}</span></span>)}
                      </td>
                    </tr>);
                })}
              </tbody>
            </table>
          </div>
        )}
        {run.counts.sources_failed > 0 && run.status !== "CREATED" && run.status !== "FAILED" && <p className="mt-2 text-sm text-infer">Partial coverage: {run.counts.sources_failed} source(s) could not be collected, so the analysis does not cover them.</p>}
      </section>

      {canEditSources && (problemSources.length > 0 || run.status === "CREATED") && <ManualSourceForm runId={id} competitorId={run.competitors[0]?.id ?? null} onAdded={() => void refresh()} />}
    </div>
  );
}
