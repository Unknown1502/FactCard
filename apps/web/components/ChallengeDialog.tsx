"use client";
import { useEffect, useRef, useState } from "react";
import { api, type Evidence } from "@/lib/api";
import { Notice } from "@/components/ui";

const KINDS = [
  ["CHALLENGE_INTERPRETATION", "This interpretation is wrong or incomplete"],
  ["CONTEXT_MISMATCH", "This claim doesn’t apply to my customer or context"],
  ["FOUNDER_CONTEXT", "Add context about my product or customers"],
] as const;

/** Challenge about one claim. The same endpoint powers the free-form challenge on the decision room. */
export default function ChallengeDialog({ runId, claim, onClose, onSubmitted }: { runId: string; claim: Evidence; onClose: () => void; onSubmitted: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  const [kind, setKind] = useState<(typeof KINDS)[number][0]>("CHALLENGE_INTERPRETATION");
  const [text, setText] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { ref.current?.showModal(); }, []);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (kind !== "CONTEXT_MISMATCH" && !text.trim()) { setErr("Explain what is wrong or missing so the analysis can be re-evaluated."); return; }
    setBusy(true); setErr(null);
    try { await api.challenge(runId, { kind, claim_id: claim.id, challenge_text: text }); ref.current?.close(); onSubmitted(); }
    catch (x) { setErr(x instanceof Error ? x.message : "Could not submit."); setBusy(false); }
  }
  return (
    <dialog ref={ref} onClose={onClose} aria-labelledby="ch-title" className="m-auto w-[min(34rem,94vw)] rounded-xl border border-rule p-0 shadow-lift backdrop:bg-ink/50">
      <form onSubmit={submit} className="space-y-4 p-5">
        <h2 id="ch-title" className="text-lg font-bold">Challenge {claim.ref}</h2>
        <p className="rounded bg-wash px-3 py-2 text-sm">{claim.claim_text}</p>
        <fieldset className="space-y-1.5"><legend className="label">What is the issue?</legend>
          {KINDS.map(([k, l]) => <label key={k} className="flex items-start gap-2 text-sm"><input type="radio" name="kind" className="mt-1" checked={kind === k} onChange={() => setKind(k)} />{l}</label>)}</fieldset>
        <div><label className="label" htmlFor="ch-text">Your explanation</label><textarea id="ch-text" rows={4} className="input" value={text} onChange={(e) => setText(e.target.value)} /></div>
        <p className="hint">Your original analysis is kept. FactCard re-runs the audit and battlecard as a new revision using your context, then shows the old and new versions side by side. Any earlier approval is withdrawn.</p>
        {err && <Notice tone="error">{err}</Notice>}
        <div className="flex justify-end gap-2"><button type="button" className="btn-secondary" onClick={() => ref.current?.close()}>Cancel</button><button className="btn-primary" disabled={busy}>{busy ? "Submitting…" : "Re-analyse with my context"}</button></div>
      </form>
    </dialog>
  );
}
