"use client";
import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { api, type RunDetail } from "@/lib/api";
import { isBusy } from "@/lib/format";

interface Ctx { run: RunDetail | null; error: unknown; refresh: () => Promise<void> }
const RunCtx = createContext<Ctx | null>(null);
export const useRun = () => { const c = useContext(RunCtx); if (!c) throw new Error("useRun outside RunProvider"); return c; };

const ACTIVE_WINDOW_MS = 45_000;

export function RunProvider({ id, children }: { id: string; children: ReactNode }) {
  const [run, setRun] = useState<RunDetail | null>(null);
  const [error, setError] = useState<unknown>(null);
  const lastActivity = useRef(Date.now());

  const refresh = useCallback(async () => {
    try { setRun(await api.getRun(id)); setError(null); } catch (e) { setError(e); }
  }, [id]);

  useEffect(() => { void refresh(); }, [refresh]);

  // Poll real server state while work is running (no simulated progress anywhere).
  useEffect(() => {
    if (!run || !(isBusy(run.status) || run.job_running)) return;
    const t = setInterval(() => void refresh(), 2500);
    return () => clearInterval(t);
  }, [run, refresh]);

  // Honest review-time measurement: only count while the page is visible AND the founder was recently active.
  useEffect(() => {
    const mark = () => { lastActivity.current = Date.now(); };
    const evts = ["pointermove", "keydown", "scroll", "click"] as const;
    evts.forEach((e) => window.addEventListener(e, mark, { passive: true }));
    return () => evts.forEach((e) => window.removeEventListener(e, mark));
  }, []);
  const reviewing = run?.status === "REVIEW_REQUIRED";
  useEffect(() => {
    if (!reviewing) return;
    const beat = () => { if (document.visibilityState === "visible" && Date.now() - lastActivity.current < ACTIVE_WINDOW_MS) void api.heartbeat(id).catch(() => undefined); };
    beat();
    const t = setInterval(beat, 15_000);
    return () => clearInterval(t);
  }, [reviewing, id]);

  return <RunCtx.Provider value={{ run, error, refresh }}>{children}</RunCtx.Provider>;
}
