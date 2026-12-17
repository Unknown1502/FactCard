"use client";
import { useEffect, useRef, useState } from "react";
import { api, type Source } from "@/lib/api";
import { Provenance } from "@/components/Provenance";
import { ErrorState, Spinner } from "@/components/ui";

/** Shows the stored source text with the verified quotation highlighted, so the founder can check it in context. */
export default function SourceDialog({ runId, sourceId, highlight, onClose }: { runId: string; sourceId: string; highlight?: { start: number; end: number } | null; onClose: () => void }) {
  const [src, setSrc] = useState<Source | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const ref = useRef<HTMLDialogElement>(null);
  const mark = useRef<HTMLElement>(null);

  useEffect(() => { ref.current?.showModal(); api.getSource(runId, sourceId).then(setSrc).catch(setErr); }, [runId, sourceId]);
  useEffect(() => { mark.current?.scrollIntoView({ block: "center" }); }, [src]);

  const text = src?.extracted_text ?? "";
  const h = highlight && highlight.end <= text.length ? highlight : null;
  return (
    <dialog ref={ref} onClose={onClose} onClick={(e) => { if (e.target === ref.current) ref.current?.close(); }} aria-labelledby="src-title"
      className="m-auto w-[min(56rem,94vw)] rounded-xl border border-rule p-0 shadow-lift backdrop:bg-ink/50">
      <div className="flex items-start justify-between gap-4 border-b border-rule px-5 py-4">
        <div className="min-w-0"><h2 id="src-title" className="text-lg font-bold">Inspect source</h2>{src && <Provenance source={src} />}</div>
        <button className="btn-secondary" onClick={() => ref.current?.close()}>Close</button>
      </div>
      <div className="max-h-[65vh] overflow-y-auto px-5 py-4">
        {err ? <ErrorState error={err} /> : !src ? <Spinner label="Loading source" /> : (
          <>
            {src.content_hash && <p className="mb-3 font-mono text-xs text-slate">sha256 {src.content_hash.slice(0, 16)}… · {src.text_length.toLocaleString()} characters stored</p>}
            <pre className="whitespace-pre-wrap break-words font-sans text-[15px] leading-relaxed">
              {h ? <>{text.slice(0, h.start)}<mark ref={mark} className="rounded bg-action-soft px-0.5 text-ink ring-2 ring-action/60">{text.slice(h.start, h.end)}</mark>{text.slice(h.end)}</> : text}
            </pre>
          </>
        )}
      </div>
    </dialog>
  );
}
