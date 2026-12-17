"use client";
import { useState } from "react";
import type { Evidence } from "@/lib/api";
import { Marker } from "@/components/Marker";
import { Provenance } from "@/components/Provenance";

const REVIEW_LABEL: Record<string, string> = { PENDING: "Not reviewed", ACCEPTED: "Accepted", EXCLUDED: "Excluded", DUPLICATE: "Marked duplicate", CHALLENGED: "Challenged", UNVERIFIED: "Marked unverified", CONTEXT_MISMATCH: "Context mismatch" };

export interface CardActions {
  onInspect: (e: Evidence) => void;
  onReview: (e: Evidence, status: "ACCEPTED" | "EXCLUDED" | "DUPLICATE") => void;
  onChallenge: (e: Evidence) => void;
  disabled?: boolean;
}

export default function EvidenceCard({ e, actions }: { e: Evidence; actions?: CardActions }) {
  const [open, setOpen] = useState(false);
  const label = e.audited_label ?? e.epistemic_status;
  const quarantined = e.validation_status !== "VALID";
  const dim = e.review_status === "EXCLUDED" || e.review_status === "DUPLICATE" || e.review_status === "CONTEXT_MISMATCH";
  return (
    <article className={`sheet p-4 ${dim ? "opacity-60" : ""} ${quarantined ? "border-conflict/50 bg-[#FDF5F7]" : ""}`} aria-label={`Evidence ${e.ref}`}>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
        <span className="rounded bg-ink px-1.5 py-px text-xs font-bold text-white">{e.ref}</span>
        {quarantined ? <span className="text-[13px] font-bold text-conflict">Quarantined: failed verification</span> : <Marker status={label} />}
        <span className="text-[13px] text-slate">{e.claim_category.toLowerCase()}{e.competitor_name ? ` · ${e.competitor_name}` : ""}</span>
        {!quarantined && <span className={`ml-auto rounded-full border px-2 py-px text-xs font-semibold ${e.review_status === "ACCEPTED" ? "border-stated/40 text-stated" : "border-rule text-slate"}`}>{REVIEW_LABEL[e.review_status]}</span>}
      </div>
      <h3 className="mt-2 text-[17px] font-semibold leading-snug">{e.claim_text}</h3>

      {quarantined ? (
        <div className="mt-2 text-sm">
          <p className="text-conflict">{e.validation_reason}</p>
          {e.submitted_quote && <p className="mt-1 text-slate">The model supplied this quotation, which could not be found in the source: <q>{e.submitted_quote}</q></p>}
          <p className="mt-1 text-slate">It is excluded from the analysis and the battlecard. FactCard never repairs a quotation.</p>
        </div>
      ) : (
        <>
          <blockquote className="mt-2.5 border-l-[3px] border-action bg-wash px-3.5 py-2 text-[15px] leading-relaxed">
            <span className="sr-only">Exact quotation: </span>{e.quote}
          </blockquote>
          <div className="mt-2"><Provenance source={e.source} /></div>
          {label !== e.agent_epistemic_status && <p className="mt-2 text-[13px] text-infer">Label changed after verification: the model said “{e.agent_epistemic_status.toLowerCase().replace(/_/g, " ")}”.{e.audited_reason ? ` ${e.audited_reason}` : ""} {e.validation_reason}</p>}
          <button className="btn-quiet mt-1 -ml-2.5" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? "Hide" : "Show"} analysis notes</button>
          {open && (
            <dl className="mt-1 space-y-1 text-sm">
              <div><dt className="inline font-semibold">Interpretation (analysis, not fact): </dt><dd className="inline">{e.interpretation || "None"}</dd></div>
              <div><dt className="inline font-semibold">Model confidence ({e.confidence_label.toLowerCase()}): </dt><dd className="inline">{e.confidence_rationale}</dd></div>
              {e.duplicate_evidence && <div className="text-infer">The same passage appears in another source.</div>}
              {e.review_note && <div><dt className="inline font-semibold">Your note: </dt><dd className="inline">{e.review_note}</dd></div>}
            </dl>
          )}
          {actions && (
            <div className="mt-3 flex flex-wrap gap-2 border-t border-rule pt-3" role="group" aria-label={`Review actions for ${e.ref}`}>
              <button className="btn-quiet" onClick={() => actions.onInspect(e)}>Inspect source</button>
              <button className="btn-secondary" disabled={actions.disabled || e.review_status === "ACCEPTED"} onClick={() => actions.onReview(e, "ACCEPTED")}>Accept evidence</button>
              <button className="btn-secondary" disabled={actions.disabled || e.review_status === "EXCLUDED"} onClick={() => actions.onReview(e, "EXCLUDED")}>Exclude</button>
              <button className="btn-secondary" disabled={actions.disabled || e.review_status === "DUPLICATE"} onClick={() => actions.onReview(e, "DUPLICATE")}>Mark duplicate</button>
              <button className="btn-secondary" disabled={actions.disabled} onClick={() => actions.onChallenge(e)}>Challenge or add context</button>
            </div>
          )}
        </>
      )}
    </article>
  );
}
