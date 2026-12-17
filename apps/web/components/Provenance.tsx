import type { Source } from "@/lib/api";
import { fmtDate, typeLabel } from "@/lib/format";

export function OriginBadge({ origin, label }: { origin: Source["origin"]; label: string }) {
  const style = origin === "LIVE_FETCH" ? "border-stated/40 text-stated" : origin === "SNAPSHOT" ? "border-action/40 text-action-dark" : "border-infer/50 text-infer";
  return <span className={`inline-block rounded border px-1.5 py-0.5 text-xs font-semibold leading-snug ${style}`}>{label}</span>;
}

export function Provenance({ source }: { source: Source | null }) {
  if (!source) return <p className="text-xs text-slate">No source attached.</p>;
  const url = source.final_url ?? source.submitted_url;
  return (
    <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-[13px] text-slate">
      <OriginBadge origin={source.origin} label={source.origin_label} />
      <span className="font-medium text-ink">{source.page_title ?? "Untitled page"}</span>
      <span>{typeLabel(source.source_type)}</span>
      {url ? <a className="max-w-[28ch] truncate text-action underline underline-offset-2 hover:text-action-dark" href={url} target="_blank" rel="noopener noreferrer" title={url}>{url.replace(/^https?:\/\//, "")}</a> : <span>no URL (supplied text)</span>}
      <span>retrieved {fmtDate(source.collected_at)}{source.origin === "SNAPSHOT" ? " (original capture)" : ""}</span>
      {source.published_at && <span>page dated {fmtDate(source.published_at)}</span>}
      {source.stale && <span className="font-semibold text-stale">may be outdated</span>}
    </p>
  );
}
