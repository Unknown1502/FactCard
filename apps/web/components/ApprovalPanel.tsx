"use client";
import { useState } from "react";
import { api, ApiRequestError, type RunDetail } from "@/lib/api";
import { Notice } from "@/components/ui";

export default function ApprovalPanel({ run, onChanged }: { run: RunDetail; onChanged: () => void }) {
  const [c, setC] = useState({ reviewed_key_claims: false, reviewed_uncertainty: false, reviewed_positioning: false });
  const [note, setNote] = useState("");
  const [who, setWho] = useState("Founder");
  const [ackPartial, setAckPartial] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const open = run.status === "REVIEW_REQUIRED";
  const partial = run.coverage_status === "PARTIAL";
  const all = c.reviewed_key_claims && c.reviewed_uncertainty && c.reviewed_positioning && (!partial || ackPartial);

  async function act(kind: "approve" | "reject") {
    setBusy(true); setErr(null);
    try {
      if (kind === "approve") await api.approve(run.id, { ...c, approval_note: note, approver_label: who, acknowledge_partial_coverage: ackPartial });
      else await api.reject(run.id, note);
      onChanged();
    } catch (e) { setErr(e instanceof ApiRequestError ? e.message : "Could not record your decision."); } finally { setBusy(false); }
  }
  if (run.status === "APPROVED") return <Notice tone="good" title={`Approved for revision ${run.approval.revision}`}>Approved by {run.approval.approver} on {new Date(run.approval.approved_at ?? "").toLocaleString()}. Export is unlocked. A challenge or a change to your review decisions withdraws this approval.</Notice>;
  return (
    <section className="sheet space-y-3 p-4" aria-labelledby="appr-h">
      <h3 id="appr-h" className="text-base font-bold">Approve for export</h3>
      <p className="text-sm text-slate">Export stays locked until you confirm each point below. The server enforces this; it cannot be skipped from the interface.</p>
      <fieldset disabled={!open} className="space-y-2">
        <legend className="sr-only">Review confirmations</legend>
        {([["reviewed_key_claims", "I reviewed the key factual claims and their quotations."], ["reviewed_uncertainty", "I reviewed the uncertainty: conflicts, inferences, gaps and things not to claim."], ["reviewed_positioning", "I reviewed the recommended positioning and I stand behind it."]] as const).map(([k, l]) => (
          <label key={k} className="flex items-start gap-2 text-sm"><input type="checkbox" className="mt-1" checked={c[k]} onChange={(e) => setC({ ...c, [k]: e.target.checked })} />{l}</label>))}
        {partial && (
          <label className="flex items-start gap-2 rounded-md border border-infer/40 bg-[#FBF1DE] p-2.5 text-sm">
            <input type="checkbox" className="mt-1" checked={ackPartial} onChange={(e) => setAckPartial(e.target.checked)} />
            <span>I understand this analysis is <strong>partial</strong>: {(run.coverage?.reasons ?? ["not all evidence was analysed"]).join("; ")}. The battlecard says nothing about the parts that were not analysed.</span>
          </label>
        )}
        <div className="grid gap-3 sm:grid-cols-[1fr_12rem]">
          <div><label className="label" htmlFor="appr-note">Note <span className="font-normal text-slate">(optional)</span></label><input id="appr-note" className="input" value={note} onChange={(e) => setNote(e.target.value)} /></div>
          <div><label className="label" htmlFor="appr-who">Approved by</label><input id="appr-who" className="input" value={who} onChange={(e) => setWho(e.target.value)} /></div>
        </div>
      </fieldset>
      {!open && <p className="text-sm text-infer">Approval opens when the analysis is finished and waiting for your review (current status: {run.status.toLowerCase().replace(/_/g, " ")}).</p>}
      {err && <Notice tone="error" title="Not approved">{err}</Notice>}
      <div className="flex gap-2"><button className="btn-primary" disabled={!open || !all || busy} onClick={() => act("approve")}>Approve battlecard</button>
        <button className="btn-danger" disabled={!open || busy} onClick={() => act("reject")}>Reject</button></div>
    </section>
  );
}
