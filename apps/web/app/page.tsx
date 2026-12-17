"use client";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { api, type RunList } from "@/lib/api";
import { fmtDate } from "@/lib/format";
import { AnalysisBadge, EmptyState, ErrorState, InferenceBadge, LinkButton, PageHeader, Spinner, StatusPill } from "@/components/ui";

export default function Dashboard() {
  const [data, setData] = useState<RunList | null>(null);
  const [error, setError] = useState<unknown>(null);
  const load = useCallback(() => { setError(null); api.listRuns().then(setData).catch(setError); }, []);
  useEffect(load, [load]);

  return (
    <div className="mx-auto max-w-5xl">
      <PageHeader title="Know what competitors actually offer, not just what their marketing claims."
        intro="Add competitor pages, check every claim against the exact text of the page, and approve a battlecard you can stand behind."
        actions={<LinkButton href="/new">New competitor audit</LinkButton>} />
      {error ? <ErrorState error={error} retry={load} /> : !data ? <Spinner label="Loading your research" /> : (
        <>
          <dl className="mb-8 grid grid-cols-2 gap-px overflow-hidden rounded-lg border border-rule bg-rule sm:grid-cols-4" aria-label="Research overview">
            {[["Research projects", data.metrics.total], ["Awaiting your review", data.metrics.awaiting_review], ["Approved", data.metrics.approved], ["Need attention", data.metrics.failed]].map(([k, v]) => (
              <div key={k as string} className="bg-surface px-4 py-3"><dt className="text-[13px] text-slate">{k}</dt><dd className="text-2xl font-bold tabular-nums">{v}</dd></div>
            ))}
          </dl>
          <h2 className="mb-3 text-lg font-bold">Research projects</h2>
          {data.items.length === 0 ? (
            <EmptyState title="No research yet" action={<LinkButton href="/new">Start your first audit</LinkButton>}>
              Describe your product and add one competitor page, for example their pricing page. Nothing is fetched until you start.
            </EmptyState>
          ) : (
            <ul className="sheet divide-y divide-rule">
              {data.items.map((r) => (
                <li key={r.id}>
                  <Link href={`/runs/${r.id}`} className="grid gap-x-6 gap-y-1 px-4 py-3.5 transition-colors hover:bg-wash sm:grid-cols-[1fr_auto] sm:items-center">
                    <span>
                      <span className="block font-semibold">{r.product_name} <span className="font-normal text-slate">vs {r.competitor_names.join(", ") || "competitor"}</span></span>
                      <span className="text-[13px] text-slate">{r.source_count} source{r.source_count === 1 ? "" : "s"} · {r.claim_count} verified claim{r.claim_count === 1 ? "" : "s"} · revision {r.current_revision || "–"} · updated {fmtDate(r.updated_at)}{r.mode === "SNAPSHOT" ? " · snapshot replay" : ""}</span>
                    </span>
                    <span className="flex flex-wrap items-center gap-1.5 sm:justify-end"><StatusPill status={r.status} />{r.inference_mode === "REPLAY" && <InferenceBadge mode="REPLAY" synthetic={r.synthetic_replay} />}{r.coverage_status === "PARTIAL" && <AnalysisBadge state="PARTIAL" />}</span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </div>
  );
}
