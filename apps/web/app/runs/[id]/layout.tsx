"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { use, type ReactNode } from "react";
import { RunProvider, useRun } from "@/components/RunProvider";
import { AnalysisBadge, ErrorState, InferenceBadge, Notice, Spinner, StatusPill } from "@/components/ui";
import { analysisState } from "@/lib/format";

const TABS = [["", "Progress"], ["/evidence", "Evidence"], ["/conflicts", "Conflicts"], ["/decision", "Decision room"], ["/battlecard", "Battlecard"], ["/time", "Time saved"]] as const;

function Frame({ id, children }: { id: string; children: ReactNode }) {
  const { run, error, refresh } = useRun();
  const path = usePathname();
  if (error && !run) return <ErrorState error={error} retry={() => void refresh()} />;
  if (!run) return <Spinner label="Opening research" />;
  const base = `/runs/${id}`;
  const unlocked = run.export_unlocked;
  const state = analysisState(run);
  return (
    <div className="mx-auto max-w-6xl">
      <div className="mb-5 flex flex-wrap items-start justify-between gap-3">
        <div>
          <Link href="/" className="text-[13px] text-slate hover:text-ink">← All research</Link>
          <h1 className="text-[26px] font-bold leading-tight">{run.product_name} <span className="font-normal text-slate">vs {run.competitors.map((c) => c.name).join(", ") || "competitor"}</span></h1>
          <p className="mt-0.5 text-sm text-slate">Revision {run.current_revision || "–"} · {run.mode === "SNAPSHOT" ? "Snapshot replay of saved pages (not live research)" : "Live research"}</p>
        </div>
        <div className="flex flex-col items-end gap-2">
          <StatusPill status={run.status} />
          <span className="flex flex-wrap justify-end gap-1.5"><InferenceBadge mode={run.inference_mode} synthetic={run.replay?.synthetic} />{state && <AnalysisBadge state={state} />}</span>
          <span className={`inline-flex items-center gap-1.5 rounded border px-2 py-1 text-xs font-semibold ${unlocked ? "border-stated/40 bg-[#E3F3EF] text-stated" : "border-rule bg-wash text-slate"}`}>
            <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden>{unlocked ? <path d="M3 5V3.6a3 3 0 0 1 5.8-1M2 5h8v6H2z" fill="none" stroke="currentColor" strokeWidth="1.5" /> : <path d="M3 5V3.6a3 3 0 0 1 6 0V5M2 5h8v6H2z" fill="none" stroke="currentColor" strokeWidth="1.5" />}</svg>
            {unlocked ? `Export unlocked (revision ${run.approval.revision})` : "Export locked until you approve"}
          </span>
        </div>
      </div>
      {run.mode === "SNAPSHOT" && (
        <p className="mb-4 rounded-lg border border-action/30 bg-action-soft px-4 py-2.5 text-sm"><strong>Snapshot mode.</strong> Sources below were captured earlier and keep their original capture dates. Nothing here was fetched live.</p>
      )}
      {run.inference_mode === "REPLAY" && run.replay?.synthetic && (
        <div className="mb-4"><Notice tone="warn" title="Synthetic example, not real research">
          The pages and the model responses in this project were invented for a demonstration. No model ran and no real company was researched. The same verification, review and approval rules still apply, so you can practise the workflow, but do not use the result as research.
        </Notice></div>
      )}
      {run.inference_mode === "REPLAY" && run.replay && !run.replay.synthetic && (
        <div className="mb-4"><Notice tone="info" title="Replayed model output">
          This project replays {run.replay.calls ?? "recorded"} model call(s){run.replay.recorded_at ? ` recorded ${new Date(run.replay.recorded_at).toLocaleDateString()}` : ""}{run.replay.model ? ` with ${run.replay.model}` : ""}. No model ran now. The same verification, review and approval rules apply to it as to a live run.
          {run.replay.recorded_run_partial ? " The recorded run was partial, so this analysis is partial too." : ""}
        </Notice></div>
      )}
      {run.retrying && (
        <div className="mb-4"><Notice tone="warn" title="Retrying a model call">
          The local model hit a temporary problem ({run.retrying.category.toLowerCase().replace(/_/g, " ")}). Retry {run.retrying.attempt} of {run.retrying.of} will start in about {Math.round(run.retrying.wait_seconds)} s. Nothing is skipped silently.
        </Notice></div>
      )}
      <nav aria-label="Research sections" className="mb-6 flex gap-1 overflow-x-auto border-b border-rule">
        {TABS.map(([suffix, label]) => {
          const href = base + suffix;
          const on = suffix === "" ? path === base : path.startsWith(href);
          return <Link key={suffix} href={href} aria-current={on ? "page" : undefined}
            className={`whitespace-nowrap border-b-2 px-3.5 py-2.5 text-sm font-semibold transition-colors ${on ? "border-action text-ink" : "border-transparent text-slate hover:text-ink"}`}>{label}</Link>;
        })}
      </nav>
      {children}
    </div>
  );
}

export default function RunLayout({ children, params }: { children: ReactNode; params: Promise<{ id: string }> }) {
  const { id } = use(params);
  return <RunProvider id={id}><Frame id={id}>{children}</Frame></RunProvider>;
}
