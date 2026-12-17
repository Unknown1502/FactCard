"use client";
import { useEffect, useState } from "react";
import { api, type Runtime } from "@/lib/api";
import { MarkerLegend } from "@/components/Marker";
import { ErrorState, Notice, PageHeader, Spinner } from "@/components/ui";

export default function About() {
  const [rt, setRt] = useState<Runtime | null>(null);
  const [err, setErr] = useState<unknown>(null);
  useEffect(() => { api.runtime().then(setRt).catch(setErr); }, []);
  return (
    <div className="mx-auto max-w-3xl space-y-8">
      <PageHeader title="How FactCard works" intro="A founder-controlled workflow: collect, extract, verify, challenge, approve." />
      <section className="space-y-2 text-[15px] leading-relaxed"><h2 className="text-lg font-bold">What is checked by software, and what is not</h2>
        <p>Three local model roles read the pages you provide: one extracts claims, one looks for contradictions and uncertainty, one drafts the battlecard. <strong>Software, not the model, verifies every citation:</strong> a quotation must appear in the stored page text, a source must exist in your project, and a figure in a recommendation must appear in the evidence. Anything that fails is quarantined, never repaired.</p>
        <p>A verified quotation proves the page says something. It does not prove the statement is true. Recommendations are analysis, and you decide what to say.</p></section>
      <section><h2 className="mb-2 text-lg font-bold">Evidence labels</h2><MarkerLegend /></section>
      <section><h2 className="mb-2 text-lg font-bold">Local AI runtime</h2>
        {err ? <ErrorState error={err} /> : !rt ? <Spinner /> : (
          <>
            {!rt.ollama_reachable || !rt.model_available ? <Notice tone="warn" title="Local model not ready">{rt.detail} {rt.setup_hint}</Notice> : <Notice tone="good" title="Local model ready">{rt.model} is available through Ollama on this machine.</Notice>}
            <dl className="sheet mt-3 divide-y divide-rule text-sm">{[["Provider", "Ollama, running locally"], ["Model", rt.model], ["Parameters", rt.parameter_size ?? "unknown"], ["Quantization", rt.quantization ?? "unknown"], ["Digest", rt.model_digest ?? "unknown"], ["Ollama version", rt.ollama_version ?? "unknown"], ["Hosted or paid inference", rt.hosted_inference_used ? "Yes" : "None"]].map(([k, v]) => <div key={k} className="grid grid-cols-[11rem_1fr] px-4 py-2"><dt className="font-semibold">{k}</dt><dd className="break-all">{v}</dd></div>)}</dl>
          </>)}
      </section>
      <section className="space-y-1 text-[15px]"><h2 className="text-lg font-bold">Limits to keep in mind</h2>
        <ul className="list-disc space-y-1 pl-5"><li>Only public pages you provide are read. FactCard follows robots.txt and never logs in or bypasses blocks.</li><li>Pages that need JavaScript may yield little text. Paste the text instead; it is labelled as not fetched.</li><li>Pages can be stale or region-specific. Dated pages older than the threshold are flagged.</li><li>The model can miss contradictions. Absence of a flagged conflict is not proof of agreement.</li></ul></section>
    </div>
  );
}
