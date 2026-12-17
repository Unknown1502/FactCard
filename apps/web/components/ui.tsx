"use client";
import Link from "next/link";
import type { ReactNode } from "react";
import { ApiRequestError } from "@/lib/api";
import { ANALYSIS_STATE, RUN_STATUS, type AnalysisState } from "@/lib/format";
import type { InferenceMode, RunStatus } from "@/lib/api";

export function Spinner({ label = "Loading" }: { label?: string }) {
  return (
    <div role="status" aria-live="polite" className="flex items-center gap-3 text-sm text-slate">
      <span aria-hidden className="indeterminate inline-block h-2 w-16 rounded-full" />
      <span>{label}…</span>
    </div>
  );
}

export function Notice({ tone = "info", title, children, action }: { tone?: "info" | "warn" | "error" | "good"; title?: string; children?: ReactNode; action?: ReactNode }) {
  const tones = { info: "border-action/30 bg-action-soft", warn: "border-infer/40 bg-[#FBF1DE]", error: "border-conflict/40 bg-[#FBE9ED]", good: "border-stated/40 bg-[#E3F3EF]" };
  return (
    <div role={tone === "error" ? "alert" : "status"} className={`flex flex-wrap items-start justify-between gap-3 rounded-lg border px-4 py-3 text-sm ${tones[tone]}`}>
      <div className="min-w-0 flex-1">
        {title && <p className="font-semibold">{title}</p>}
        {children && <div className="mt-0.5 text-ink/90">{children}</div>}
      </div>
      {action}
    </div>
  );
}

export function ErrorState({ error, retry }: { error: unknown; retry?: () => void }) {
  const e = error instanceof ApiRequestError ? error : null;
  return (
    <Notice tone="error" title={e?.status === 404 ? "Not found" : "Something went wrong"} action={retry && <button className="btn-secondary" onClick={retry}>Try again</button>}>
      {e?.message ?? (error instanceof Error ? error.message : "Unexpected error.")}
    </Notice>
  );
}

export function EmptyState({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="rounded-lg border border-dashed border-slate/40 bg-wash px-6 py-10 text-center">
      <p className="text-base font-semibold">{title}</p>
      {children && <p className="mx-auto mt-1 max-w-prose text-sm text-slate">{children}</p>}
      {action && <div className="mt-4 flex justify-center">{action}</div>}
    </div>
  );
}

const TONE: Record<string, string> = { idle: "bg-wash text-slate border-rule", busy: "bg-action-soft text-action-dark border-action/30", attention: "bg-[#FBF1DE] text-infer border-infer/40", good: "bg-[#E3F3EF] text-stated border-stated/40", bad: "bg-[#FBE9ED] text-conflict border-conflict/40" };
export function StatusPill({ status }: { status: RunStatus }) {
  const s = RUN_STATUS[status];
  const glyph = { idle: "○", busy: "◔", attention: "◆", good: "✓", bad: "!" }[s.tone];
  return <span className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-semibold ${TONE[s.tone]}`}><span aria-hidden>{glyph}</span>{s.label}</span>;
}

export function InferenceBadge({ mode, synthetic = false }: { mode: InferenceMode; synthetic?: boolean }) {
  if (mode === "REPLAY" && synthetic) {
    return <span className="inline-flex items-center gap-1.5 rounded border border-conflict/40 bg-[#FBE9ED] px-2 py-0.5 text-xs font-semibold text-conflict" title="Invented pages and scripted responses, replayed for a demonstration. No model ran and this is not real research.">Synthetic example</span>;
  }
  return mode === "REPLAY"
    ? <span className="inline-flex items-center gap-1.5 rounded border border-action/40 bg-action-soft px-2 py-0.5 text-xs font-semibold text-action-dark" title="The model output was recorded earlier and replayed. No model ran for this project.">Replayed recording</span>
    : <span className="inline-flex items-center gap-1.5 rounded border border-rule bg-wash px-2 py-0.5 text-xs font-semibold text-slate" title="A local model produced this analysis.">Live local model</span>;
}

export function AnalysisBadge({ state }: { state: AnalysisState }) {
  const s = ANALYSIS_STATE[state];
  const glyph = { good: "✓", attention: "◆", bad: "!", busy: "◔" }[s.tone];
  return <span title={s.help} className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-semibold ${TONE[s.tone]}`}><span aria-hidden>{glyph}</span>Analysis: {s.label}</span>;
}

export function PageHeader({ title, intro, actions }: { title: string; intro?: ReactNode; actions?: ReactNode }) {
  return (
    <header className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div className="max-w-2xl">
        <h1 className="text-[28px] font-bold leading-tight">{title}</h1>
        {intro && <p className="mt-1 text-[15px] text-slate">{intro}</p>}
      </div>
      {actions && <div className="flex gap-2">{actions}</div>}
    </header>
  );
}

export function LinkButton({ href, children, variant = "primary" }: { href: string; children: ReactNode; variant?: "primary" | "secondary" }) {
  return <Link href={href} className={variant === "primary" ? "btn-primary" : "btn-secondary"}>{children}</Link>;
}
