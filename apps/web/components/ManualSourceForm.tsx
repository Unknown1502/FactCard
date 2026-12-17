"use client";
import { useState } from "react";
import { api, type SourceType } from "@/lib/api";
import { SOURCE_TYPES } from "@/lib/format";
import { Notice } from "@/components/ui";

export default function ManualSourceForm({ runId, competitorId, onAdded }: { runId: string; competitorId: string | null; onAdded: () => void }) {
  const [mode, setMode] = useState<"paste" | "file">("paste");
  const [text, setText] = useState("");
  const [title, setTitle] = useState("");
  const [url, setUrl] = useState("");
  const [type, setType] = useState<SourceType>("PRICING");
  const [file, setFile] = useState<File | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault(); setErr(null); setBusy(true);
    try {
      if (mode === "paste") {
        if (text.trim().length < 40) throw new Error("Paste at least a few sentences of the page text.");
        await api.addPaste(runId, { text, title, url: url || null, source_type: type, competitor_id: competitorId });
      } else {
        if (!file) throw new Error("Choose a .txt, .md or .html file.");
        const f = new FormData(); f.append("file", file); f.append("source_type", type); f.append("title", title); f.append("url", url); if (competitorId) f.append("competitor_id", competitorId);
        await api.upload(runId, f);
      }
      setText(""); setTitle(""); setUrl(""); setFile(null); onAdded();
    } catch (e2) { setErr(e2 instanceof Error ? e2.message : "Could not add the source."); } finally { setBusy(false); }
  }

  return (
    <form onSubmit={submit} className="sheet space-y-3 p-4" aria-label="Add page text manually">
      <p className="text-sm font-semibold">Add the page text yourself</p>
      <p className="hint !mt-0">Supplied text is labelled “not fetched” everywhere, including exports. The URL is only a note about where it came from.</p>
      <div role="radiogroup" aria-label="Input method" className="flex gap-4 text-sm">
        {(["paste", "file"] as const).map((m) => <label key={m} className="flex items-center gap-1.5"><input type="radio" checked={mode === m} onChange={() => setMode(m)} />{m === "paste" ? "Paste text" : "Upload file"}</label>)}
      </div>
      <div className="grid gap-3 sm:grid-cols-3">
        <div><label className="label" htmlFor="ms-title">Title</label><input id="ms-title" className="input" value={title} onChange={(e) => setTitle(e.target.value)} /></div>
        <div><label className="label" htmlFor="ms-url">Origin URL <span className="font-normal text-slate">(note only)</span></label><input id="ms-url" className="input" value={url} onChange={(e) => setUrl(e.target.value)} /></div>
        <div><label className="label" htmlFor="ms-type">Page type</label>
          <select id="ms-type" className="input" value={type} onChange={(e) => setType(e.target.value as SourceType)}>{SOURCE_TYPES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></div>
      </div>
      {mode === "paste" ? (
        <div><label className="label" htmlFor="ms-text">Page text</label><textarea id="ms-text" rows={6} className="input" value={text} onChange={(e) => setText(e.target.value)} /></div>
      ) : (
        <div><label className="label" htmlFor="ms-file">File (.txt, .md, .html, up to 1 MB)</label><input id="ms-file" type="file" accept=".txt,.md,.html,.htm" onChange={(e) => setFile(e.target.files?.[0] ?? null)} /></div>
      )}
      {err && <Notice tone="error">{err}</Notice>}
      <button className="btn-secondary" disabled={busy}>{busy ? "Adding…" : "Add as evidence"}</button>
    </form>
  );
}
