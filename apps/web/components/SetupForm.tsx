"use client";
import { useEffect, useState } from "react";
import { api, ApiRequestError, type InferenceMode, type Snapshot, type SourceType } from "@/lib/api";
import { SOURCE_TYPES } from "@/lib/format";
import { Notice } from "@/components/ui";

interface UrlRow { url: string; source_type: SourceType; error?: string }
interface CompRow { name: string; urls: UrlRow[] }
export interface SetupValues { product_name: string; product_description: string; target_customer: string; positioning_hypothesis: string }

const EMPTY: SetupValues = { product_name: "", product_description: "", target_customer: "", positioning_hypothesis: "" };
const MIN = { product_name: 1, product_description: 10, target_customer: 5, positioning_hypothesis: 10 } as const;

export function validateSetup(v: SetupValues, comps: CompRow[], mode: "LIVE" | "SNAPSHOT", snapshotId: string, inference: InferenceMode = "LIVE", replayId = ""): Record<string, string> {
  const e: Record<string, string> = {};
  if (v.product_name.trim().length < MIN.product_name) e.product_name = "Enter your product name.";
  if (v.product_description.trim().length < MIN.product_description) e.product_description = "Describe your product in at least a sentence.";
  if (v.target_customer.trim().length < MIN.target_customer) e.target_customer = "Say who you sell to.";
  if (v.positioning_hypothesis.trim().length < MIN.positioning_hypothesis) e.positioning_hypothesis = "State the claim you want to test, for example “We are easier to deploy than X”.";
  if (mode === "SNAPSHOT") { if (!snapshotId) e.snapshot = "Choose a captured snapshot."; else if (inference === "REPLAY" && !replayId) e.replay = "Choose a recording to replay."; }
  else {
    const urls = comps.flatMap((c) => c.urls).filter((u) => u.url.trim());
    if (urls.length === 0) e.urls = "Add at least one competitor page URL.";
    for (const u of urls) if (!/^https?:\/\/\S+\.\S+/i.test(u.url.trim())) e.urls = "Every URL must start with http:// or https://.";
  }
  return e;
}

export default function SetupForm({ onCreated }: { onCreated: (id: string) => void }) {
  const [v, setV] = useState<SetupValues>(EMPTY);
  const [comps, setComps] = useState<CompRow[]>([{ name: "", urls: [{ url: "", source_type: "PRICING" }] }]);
  const [scope, setScope] = useState<SourceType[]>(SOURCE_TYPES.map(([k]) => k));
  const [mode, setMode] = useState<"LIVE" | "SNAPSHOT">("LIVE");
  const [snapshots, setSnapshots] = useState<Snapshot[]>([]);
  const [snapshotId, setSnapshotId] = useState("");
  const [inference, setInference] = useState<InferenceMode>("LIVE");
  const [replayId, setReplayId] = useState("");
  const [baselineMin, setBaselineMin] = useState("");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [fatal, setFatal] = useState<string | null>(null);

  useEffect(() => { api.runtime().then((r) => setSnapshots(r.snapshots)).catch(() => undefined); }, []);

  const set = (k: keyof SetupValues) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => setV((p) => ({ ...p, [k]: e.target.value }));
  const patchUrl = (ci: number, ui: number, patch: Partial<UrlRow>) => setComps((p) => p.map((c, i) => i !== ci ? c : { ...c, urls: c.urls.map((u, j) => j === ui ? { ...u, ...patch } : u) }));

  async function checkUrl(ci: number, ui: number) {
    const url = comps[ci].urls[ui].url.trim();
    if (!url) return patchUrl(ci, ui, { error: undefined });
    try { await api.checkUrl(url); patchUrl(ci, ui, { error: undefined }); }
    catch (err) { patchUrl(ci, ui, { error: err instanceof ApiRequestError ? err.message : "Could not check this URL." }); }
  }

  function chooseSnapshot(id: string) {
    setSnapshotId(id); setReplayId(""); setInference("LIVE");
    const s = snapshots.find((x) => x.id === id);
    if (s?.suggested_founder) setV(s.suggested_founder);
  }

  async function submit(ev: React.FormEvent) {
    ev.preventDefault();
    setFatal(null);
    const errs = validateSetup(v, comps, mode, snapshotId, inference, replayId);
    setErrors(errs);
    if (Object.keys(errs).length) return;
    setBusy(true);
    try {
      const body = {
        ...v, scope, mode, snapshot_id: mode === "SNAPSHOT" ? snapshotId : undefined,
        inference_mode: mode === "SNAPSHOT" ? inference : "LIVE", replay_id: mode === "SNAPSHOT" && inference === "REPLAY" ? replayId : undefined,
        competitors: mode === "LIVE" ? comps.map((c) => ({ name: c.name, sources: c.urls.filter((u) => u.url.trim()).map((u) => ({ url: u.url.trim(), source_type: u.source_type })) })).filter((c) => c.sources.length) : [],
        manual_baseline_seconds: baselineMin ? Math.round(Number(baselineMin) * 60) : undefined, baseline_kind: baselineMin ? "ESTIMATED" : undefined,
      };
      const { research_run_id } = await api.createRun(body);
      await api.execute(research_run_id);
      onCreated(research_run_id);
    } catch (err) {
      if (err instanceof ApiRequestError && err.code === "INVALID_SOURCE_URLS") {
        const problems = (err.details.problems ?? []) as { url: string; message: string }[];
        setComps((p) => p.map((c) => ({ ...c, urls: c.urls.map((u) => ({ ...u, error: problems.find((x) => x.url === u.url.trim())?.message ?? u.error })) })));
        setFatal("Some URLs cannot be used. Fix the highlighted fields.");
      } else if (err instanceof ApiRequestError && err.code === "REPLAY_INPUT_MISMATCH") {
        setFatal(`${err.message} A recording can only be replayed with the founder details it was recorded with.`);
      } else setFatal(err instanceof Error ? err.message : "Could not create the research project.");
      setBusy(false);
    }
  }

  const locked = mode === "SNAPSHOT" && inference === "REPLAY";
  const field = (k: keyof SetupValues, label: string, hint: string, rows?: number) => (
    <div>
      <label className="label" htmlFor={k}>{label}</label>
      {rows ? <textarea id={k} rows={rows} className="input" value={v[k]} onChange={set(k)} readOnly={locked} aria-invalid={!!errors[k]} aria-describedby={`${k}-h`} />
        : <input id={k} className="input" value={v[k]} onChange={set(k)} readOnly={locked} aria-invalid={!!errors[k]} aria-describedby={`${k}-h`} />}
      <p id={`${k}-h`} className={errors[k] ? "mt-1 text-[13px] font-semibold text-conflict" : "hint"}>{errors[k] ?? hint}</p>
    </div>
  );

  return (
    <form onSubmit={submit} noValidate className="grid gap-8 lg:grid-cols-[1fr_1fr]">
      <section className="space-y-5" aria-labelledby="your-product">
        <h2 id="your-product" className="text-lg font-bold">Your product</h2>
        {field("product_name", "Product name", "Used throughout the battlecard.")}
        {field("product_description", "What it does", "Plain facts about your own product. The battlecard can only claim an advantage your description supports.", 4)}
        {field("target_customer", "Ideal customer", "Who you sell to, for example “accounting firms with 5–30 staff”.", 2)}
        {field("positioning_hypothesis", "Positioning hypothesis to test", "FactCard will try to contradict this using the competitor’s own pages.", 2)}
      </section>

      <section className="space-y-5" aria-labelledby="research-inputs">
        <h2 id="research-inputs" className="text-lg font-bold">Research</h2>
        <fieldset className="sheet p-1">
          <legend className="sr-only">Research mode</legend>
          <div className="grid grid-cols-2 gap-1">
            {([["LIVE", "Live research", "Fetch the public pages now"], ["SNAPSHOT", "Captured snapshot", "Replay saved, dated pages"]] as const).map(([m, t, d]) => (
              <label key={m} className={`cursor-pointer rounded-md px-3 py-2 ${mode === m ? "bg-action-soft ring-2 ring-action" : "hover:bg-wash"}`}>
                <input type="radio" name="mode" className="sr-only" checked={mode === m} onChange={() => setMode(m)} />
                <span className="block text-sm font-semibold">{t}</span><span className="text-[13px] text-slate">{d}</span>
              </label>
            ))}
          </div>
        </fieldset>

        {mode === "SNAPSHOT" ? (
          <div>
            <label className="label" htmlFor="snapshot">Snapshot</label>
            <select id="snapshot" className="input" value={snapshotId} onChange={(e) => chooseSnapshot(e.target.value)} aria-invalid={!!errors.snapshot}>
              <option value="">Choose a snapshot…</option>
              {snapshots.map((s) => <option key={s.id} value={s.id}>{s.title}</option>)}
            </select>
            <p className={errors.snapshot ? "mt-1 text-[13px] font-semibold text-conflict" : "hint"}>{errors.snapshot ?? (snapshots.length ? "Sources keep their original capture date and are always labelled as snapshots, never as live fetches." : "No snapshots are installed on this server.")}</p>
            {snapshots.find((s) => s.id === snapshotId) && <p className="mt-2 text-sm text-slate">{snapshots.find((s) => s.id === snapshotId)!.description}</p>}
            {snapshotId && (() => {
              const replays = (snapshots.find((s) => s.id === snapshotId)?.replays ?? []).filter((x) => !x.invalid);
              const bad = (snapshots.find((s) => s.id === snapshotId)?.replays ?? []).filter((x) => x.invalid);
              return (
                <fieldset className="sheet mt-4 space-y-2 p-3">
                  <legend className="px-1 text-sm font-bold">Model output</legend>
                  <label className="flex items-start gap-2 text-sm"><input type="radio" name="inference" className="mt-1" checked={inference === "LIVE"} onChange={() => { setInference("LIVE"); setReplayId(""); }} /><span><strong>Run the local model now</strong><span className="block text-[13px] text-slate">Slow on a CPU. Results can differ from run to run.</span></span></label>
                  <label className={`flex items-start gap-2 text-sm ${replays.length ? "" : "opacity-60"}`}><input type="radio" name="inference" className="mt-1" disabled={!replays.length} checked={inference === "REPLAY"} onChange={() => setInference("REPLAY")} /><span><strong>Replay a recorded model run</strong><span className="block text-[13px] text-slate">{replays.length ? "Uses saved model output. No model runs. The same verification and approval rules still apply." : "No recordings are installed for this snapshot."}</span></span></label>
                  {inference === "REPLAY" && (
                    <div>
                      <label className="label" htmlFor="replay">Recording</label>
                      <select id="replay" className="input" value={replayId} onChange={(e) => setReplayId(e.target.value)} aria-invalid={!!errors.replay}>
                        <option value="">Choose a recording…</option>
                        {replays.map((x) => <option key={x.id} value={x.id}>{x.title ?? x.id}{x.partial ? " (partial)" : ""}</option>)}
                      </select>
                      <p className={errors.replay ? "mt-1 text-[13px] font-semibold text-conflict" : "hint"}>{errors.replay ?? "Product details are fixed to what the recording was made with."}</p>
                    </div>
                  )}
                  {bad.length > 0 && <p className="text-[13px] font-semibold text-conflict">{bad.length} recording(s) failed integrity checks and are not offered.</p>}
                </fieldset>
              );
            })()}
          </div>
        ) : (
          <>
            {comps.map((c, ci) => (
              <fieldset key={ci} className="sheet space-y-3 p-4">
                <legend className="px-1 text-sm font-bold">Competitor {ci + 1}</legend>
                <div>
                  <label className="label" htmlFor={`cn-${ci}`}>Name <span className="font-normal text-slate">(optional)</span></label>
                  <input id={`cn-${ci}`} className="input" value={c.name} onChange={(e) => setComps((p) => p.map((x, i) => i === ci ? { ...x, name: e.target.value } : x))} />
                </div>
                {c.urls.map((u, ui) => (
                  <div key={ui} className="grid gap-2 sm:grid-cols-[1fr_9.5rem]">
                    <div>
                      <label className="label" htmlFor={`u-${ci}-${ui}`}>Public page URL</label>
                      <input id={`u-${ci}-${ui}`} type="url" inputMode="url" placeholder="https://example.com/pricing" className="input" value={u.url} aria-invalid={!!u.error}
                        onChange={(e) => patchUrl(ci, ui, { url: e.target.value, error: undefined })} onBlur={() => checkUrl(ci, ui)} />
                      {u.error && <p className="mt-1 text-[13px] font-semibold text-conflict">{u.error}</p>}
                    </div>
                    <div>
                      <label className="label" htmlFor={`t-${ci}-${ui}`}>Page type</label>
                      <select id={`t-${ci}-${ui}`} className="input" value={u.source_type} onChange={(e) => patchUrl(ci, ui, { source_type: e.target.value as SourceType })}>
                        {SOURCE_TYPES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
                      </select>
                    </div>
                  </div>
                ))}
                {c.urls.length < 5 && <button type="button" className="btn-quiet" onClick={() => setComps((p) => p.map((x, i) => i === ci ? { ...x, urls: [...x.urls, { url: "", source_type: "DOCS" }] } : x))}>Add another page</button>}
              </fieldset>
            ))}
            {errors.urls && <p className="text-[13px] font-semibold text-conflict" role="alert">{errors.urls}</p>}
            {comps.length < 3 && <button type="button" className="btn-secondary" onClick={() => setComps((p) => [...p, { name: "", urls: [{ url: "", source_type: "PRICING" }] }])}>Add a competitor</button>}
            <p className="hint">Only public pages are fetched. FactCard follows robots.txt, never logs in, and blocks private network addresses. If a page can’t be fetched you can paste its text instead.</p>

            <fieldset>
              <legend className="label">Research scope</legend>
              <div className="flex flex-wrap gap-x-4 gap-y-1">
                {SOURCE_TYPES.map(([k, l]) => (
                  <label key={k} className="flex items-center gap-2 text-sm"><input type="checkbox" checked={scope.includes(k)} onChange={(e) => setScope((p) => e.target.checked ? [...p, k] : p.filter((x) => x !== k))} />{l}</label>
                ))}
              </div>
              <p className="hint">Pages whose type is not selected are rejected, so every source stays inside the scope you chose.</p>
            </fieldset>
          </>
        )}
        <div>
          <label className="label" htmlFor="baseline">Manual baseline, in minutes <span className="font-normal text-slate">(optional)</span></label>
          <input id="baseline" type="number" min="1" className="input max-w-40" value={baselineMin} onChange={(e) => setBaselineMin(e.target.value)} />
          <p className="hint">Your <em>estimate</em> of how long this research takes by hand. It will be labelled “estimated”. You can time a real manual run later instead.</p>
        </div>
      </section>

      <div className="space-y-3 lg:col-span-2">
        {fatal && <Notice tone="error" title="Could not start research">{fatal}</Notice>}
        <button className="btn-primary" disabled={busy}>{busy ? "Starting…" : "Start research"}</button>
      </div>
    </form>
  );
}
