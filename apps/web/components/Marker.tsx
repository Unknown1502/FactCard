import type { ReactElement } from "react";
import type { Epistemic } from "@/lib/api";
import { EPISTEMIC } from "@/lib/format";

// Each epistemic label has its own SHAPE as well as colour, so status never relies on colour alone.
const STYLE: Record<Epistemic, { color: string; shape: ReactElement }> = {
  SOURCE_STATED: { color: "text-stated", shape: <rect x="2" y="2" width="10" height="10" fill="currentColor" /> },
  INFERENCE: { color: "text-infer", shape: <rect x="2.5" y="2.5" width="9" height="9" fill="none" stroke="currentColor" strokeWidth="1.8" strokeDasharray="2.6 1.6" /> },
  CONFLICT: { color: "text-conflict", shape: <><path d="M2 2h10v10z" fill="currentColor" /><path d="M2 2v10h10" fill="none" stroke="currentColor" strokeWidth="1.6" /></> },
  INSUFFICIENT_EVIDENCE: { color: "text-unknown", shape: <circle cx="7" cy="7" r="4.6" fill="none" stroke="currentColor" strokeWidth="1.8" /> },
  OUTDATED_SOURCE: { color: "text-stale", shape: <path d="M7 1.8 12.4 7 7 12.2 1.6 7z" fill="none" stroke="currentColor" strokeWidth="1.8" /> },
};

export function Marker({ status, className = "" }: { status: Epistemic; className?: string }) {
  const s = STYLE[status];
  return (
    <span className={`inline-flex items-center gap-1.5 text-[13px] font-semibold ${s.color} ${className}`} title={EPISTEMIC[status].help}>
      <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden>{s.shape}</svg>
      {EPISTEMIC[status].label}
    </span>
  );
}

export function MarkerLegend() {
  return (
    <ul className="flex flex-wrap gap-x-5 gap-y-1" aria-label="Evidence label key">
      {(Object.keys(EPISTEMIC) as Epistemic[]).map((k) => <li key={k}><Marker status={k} /></li>)}
    </ul>
  );
}
