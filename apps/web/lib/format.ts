import type { Epistemic, RunDetail, RunStatus } from "./api";

export const fmtDate = (iso: string | null | undefined) => (iso ? new Date(iso).toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" }) : "unknown");
export const fmtDateTime = (iso: string | null | undefined) => (iso ? new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "unknown");

export function fmtDuration(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined) return "Not measured";
  const s = Math.round(Math.abs(seconds));
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), r = s % 60;
  const out = h ? `${h}h ${m}m` : m ? `${m}m ${r}s` : `${r}s`;
  return seconds < 0 ? `-${out}` : out;
}

export const EPISTEMIC: Record<Epistemic, { label: string; help: string }> = {
  SOURCE_STATED: { label: "Source-stated", help: "The captured page says this. It is not independently verified." },
  INFERENCE: { label: "Inference", help: "An interpretation, not something the source states outright." },
  CONFLICT: { label: "Conflict", help: "Another claim about a comparable context contradicts this." },
  INSUFFICIENT_EVIDENCE: { label: "Insufficient evidence", help: "The source does not establish this (for example, a price hidden behind 'contact sales')." },
  OUTDATED_SOURCE: { label: "Outdated source", help: "The page date is older than the staleness threshold." },
};

export const RUN_STATUS: Record<RunStatus, { label: string; tone: "idle" | "busy" | "attention" | "good" | "bad" }> = {
  CREATED: { label: "Ready to start", tone: "idle" }, COLLECTING: { label: "Collecting sources", tone: "busy" }, COLLECTION_PARTIAL: { label: "Partial collection", tone: "busy" },
  EVIDENCE_READY: { label: "Evidence ready", tone: "busy" }, ANALYZING: { label: "Analysing", tone: "busy" }, VALIDATING: { label: "Verifying", tone: "busy" },
  REVIEW_REQUIRED: { label: "Your review needed", tone: "attention" }, CHALLENGE_PENDING: { label: "Re-analysing", tone: "busy" }, APPROVED: { label: "Approved", tone: "good" },
  REJECTED: { label: "Rejected", tone: "bad" }, FAILED: { label: "Needs attention", tone: "bad" },
};
export const isBusy = (s: RunStatus) => RUN_STATUS[s].tone === "busy";

export const STAGE_LABEL: Record<string, string> = {
  SOURCE_COLLECTION: "Source collection", CONTENT_EXTRACTION: "Content extraction", CLAIM_EXTRACTION: "Claim extraction",
  CONFLICT_ANALYSIS: "Conflict analysis", VERIFICATION: "Verification", BATTLECARD_SYNTHESIS: "Battlecard synthesis",
};
export const SOURCE_TYPES = [["PRICING", "Pricing"], ["PRODUCT", "Product"], ["DOCS", "Documentation"], ["FAQ", "FAQ"], ["CHANGELOG", "Changelog"], ["OTHER", "Other"]] as const;
export const typeLabel = (t: string) => SOURCE_TYPES.find(([k]) => k === t)?.[1] ?? t;
export const FAILURE_HELP: Record<string, string> = {
  ROBOTS_DISALLOWED: "The site's robots.txt does not allow automated access. FactCard respects that. Paste the page text instead.",
  UNSAFE_URL: "This address points to a private or internal network and is blocked.",
  UNSAFE_REDIRECT: "The page redirected somewhere unsafe, so the fetch was stopped.",
  NO_READABLE_TEXT: "Almost no text could be read (the page may need JavaScript). Paste the page text instead.",
};

export type AnalysisState = "RETRYING" | "FAILED" | "PARTIAL" | "COMPLETE";
/** One honest summary of how complete the analysis is. null = analysis has not produced anything yet. */
export function analysisState(run: Pick<RunDetail, "status" | "coverage_status" | "retrying">): AnalysisState | null {
  if (run.retrying) return "RETRYING";
  if (run.status === "FAILED") return "FAILED";
  if (run.coverage_status === "PARTIAL") return "PARTIAL";
  if (run.coverage_status === "COMPLETE") return "COMPLETE";
  return null;
}
export const ANALYSIS_STATE: Record<AnalysisState, { label: string; help: string; tone: "good" | "attention" | "bad" | "busy" }> = {
  COMPLETE: { label: "Complete", help: "Every collected page section was analysed.", tone: "good" },
  PARTIAL: { label: "Partial", help: "Some page sections were not analysed. The result covers only part of the evidence.", tone: "attention" },
  FAILED: { label: "Failed", help: "The run stopped before finishing.", tone: "bad" },
  RETRYING: { label: "Retrying", help: "A model call failed temporarily and is being retried.", tone: "busy" },
};
