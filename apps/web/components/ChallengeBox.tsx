"use client";
import { useState } from "react";
import { api } from "@/lib/api";
import { Notice } from "@/components/ui";

export default function ChallengeBox({ runId, disabled, onDone }: { runId: string; disabled: boolean; onDone: () => void }) {
  const [kind, setKind] = useState<"NATURAL_LANGUAGE" | "FOUNDER_CONTEXT">("NATURAL_LANGUAGE");
  const [text, setText] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!text.trim()) { setErr("Write what is wrong or missing first."); return; }
    setBusy(true); setErr(null);
    try { await api.challenge(runId, { kind, challenge_text: text }); setText(""); onDone(); }
    catch (x) { setErr(x instanceof Error ? x.message : "Could not submit."); } finally { setBusy(false); }
  }
  return (
    <form onSubmit={submit} className="sheet space-y-3 p-4" aria-labelledby="chal-h">
      <h3 id="chal-h" className="text-base font-bold">Challenge the conclusion</h3>
      <div role="radiogroup" aria-label="Type" className="flex flex-wrap gap-4 text-sm">
        <label className="flex items-center gap-1.5"><input type="radio" checked={kind === "NATURAL_LANGUAGE"} onChange={() => setKind("NATURAL_LANGUAGE")} />Challenge the analysis</label>
        <label className="flex items-center gap-1.5"><input type="radio" checked={kind === "FOUNDER_CONTEXT"} onChange={() => setKind("FOUNDER_CONTEXT")} />Add founder context</label>
      </div>
      <div><label className="label" htmlFor="chal-text">What is wrong or missing in this interpretation?</label>
        <textarea id="chal-text" rows={3} className="input" value={text} onChange={(e) => setText(e.target.value)} disabled={disabled}
          placeholder="For example: pricing is not our main concern. Our customers care much more about EU data residency." /></div>
      <p className="hint">Your original analysis is preserved. FactCard re-runs the audit and battlecard as a new revision using your context, validates it again, and withdraws any earlier approval. Your context steers emphasis; it never counts as evidence about the competitor.</p>
      {err && <Notice tone="error">{err}</Notice>}
      <button className="btn-primary" disabled={disabled || busy}>{busy ? "Submitting…" : "Re-analyse with my context"}</button>
    </form>
  );
}
