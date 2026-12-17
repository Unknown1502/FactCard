// Typed client for the FactCard API. All business rules live in the backend; this file only moves data.

export type RunStatus = "CREATED" | "COLLECTING" | "COLLECTION_PARTIAL" | "EVIDENCE_READY" | "ANALYZING" | "VALIDATING" | "REVIEW_REQUIRED" | "CHALLENGE_PENDING" | "APPROVED" | "REJECTED" | "FAILED";
export type SourceType = "PRICING" | "PRODUCT" | "DOCS" | "FAQ" | "CHANGELOG" | "OTHER";
export type Epistemic = "SOURCE_STATED" | "INFERENCE" | "CONFLICT" | "INSUFFICIENT_EVIDENCE" | "OUTDATED_SOURCE";
export type ReviewStatus = "PENDING" | "ACCEPTED" | "EXCLUDED" | "DUPLICATE" | "CHALLENGED" | "UNVERIFIED" | "CONTEXT_MISMATCH";

export interface ApiErrorBody { error: { code: string; message: string; details?: Record<string, unknown> } }
export class ApiRequestError extends Error {
  constructor(public status: number, public code: string, message: string, public details: Record<string, unknown> = {}) { super(message); }
}

export interface Source {
  id: string; competitor_id: string | null; submitted_url: string | null; final_url: string | null; page_title: string | null; source_type: SourceType;
  origin: "LIVE_FETCH" | "MANUAL_PASTE" | "UPLOAD" | "SNAPSHOT"; origin_label: string; collected_at: string | null; published_at: string | null;
  http_status: number | null; content_hash: string | null; fetch_status: "PENDING" | "SUCCESS" | "PARTIAL" | "FAILED"; failure_category: string | null;
  failure_reason: string | null; robots_status: string | null; text_length: number; injection_flags: { snippet: string }[]; snapshot_note: string | null;
  snapshot_original_collected_at: string | null; stale: boolean; manual_fallback_available: boolean; duplicate_of_source_id: string | null;
  extracted_text?: string; claim_spans?: { claim_id: string; start: number; end: number }[];
}
export type InferenceMode = "LIVE" | "REPLAY";
export type CoverageStatus = "COMPLETE" | "PARTIAL";
export interface Coverage {
  status: CoverageStatus; reasons: string[]; chunks_total: number; chunks_selected: number; chunks_analysed_ok: number; chunks_failed: number; chunks_skipped_budget: number;
  batches_total: number; batches_ok: number; batches_failed: number; failed_batches: string[]; retries: number; skipped_chunks: string[];
}
export interface RetryState { label: string; attempt: number; of: number; wait_seconds: number; category: string; message: string }
export interface ReplayInfo {
  replay_id: string | null; title: string | null; origin_kind: string | null; input_recorded: boolean | null; recorded_at: string | null; model: string | null;
  recorded_run_partial: boolean | null; calls: number | null; consumed_calls: number[]; unused_calls: number[]; statement: string; synthetic?: boolean;
}
export interface ReplaySummary {
  id: string; title?: string; snapshot_id?: string; origin_kind?: string; input_recorded?: boolean; recorded_at?: string | null; model?: string; calls?: number; successful_calls?: number;
  failed_calls?: number; coverage?: { status?: CoverageStatus } | null; partial?: boolean; revisions?: number[]; prompt_tokens?: number; completion_tokens?: number;
  invalid?: boolean; error?: string;
}
export interface Stage { stage: string; status: "PENDING" | "RUNNING" | "COMPLETED" | "PARTIAL" | "FAILED" | "SKIPPED"; started_at: string | null; completed_at: string | null; duration_seconds: number | null; detail: string | null; error: string | null }
export interface RunDetail {
  id: string; status: RunStatus; mode: "LIVE" | "SNAPSHOT"; snapshot_id: string | null; created_at: string; updated_at: string; product_name: string; product_description: string;
  target_customer: string; positioning_hypothesis: string; scope: SourceType[]; current_revision: number; analysis_stale: boolean; failure_reason: string | null; job_running: boolean;
  inference_mode: InferenceMode; replay: ReplayInfo | null; coverage_status: CoverageStatus | null; coverage: Coverage | null; retrying: RetryState | null;
  competitors: { id: string; name: string }[]; sources: Source[]; stages: Stage[];
  counts: { sources: number; sources_usable: number; sources_failed: number; claims: number; claims_valid: number; claims_quarantined: number; claims_accepted: number; pending_challenges: number };
  has_battlecard: boolean; approval: { approved: boolean; approved_at: string | null; revision: number | null; note: string | null; approver: string | null };
  export_unlocked: boolean; baseline: { seconds: number | null; kind: "MEASURED" | "ESTIMATED" | null }; review_active_seconds: number;
}
export interface RunSummary { id: string; product_name: string; status: RunStatus; mode: string; created_at: string; updated_at: string; current_revision: number; competitor_names: string[]; source_count: number; claim_count: number; approved: boolean; inference_mode?: InferenceMode; coverage_status?: CoverageStatus | null; synthetic_replay?: boolean }
export interface RunList { items: RunSummary[]; metrics: { total: number; awaiting_review: number; approved: number; failed: number; in_progress: number } }
export interface Evidence {
  id: string; ref: string; competitor_name: string | null; claim_text: string; claim_category: string; epistemic_status: Epistemic; agent_epistemic_status: string;
  audited_label: Epistemic | null; audited_reason: string | null; quote: string | null; submitted_quote: string | null; char_start: number | null; char_end: number | null;
  interpretation: string; confidence_label: "HIGH" | "MEDIUM" | "LOW"; confidence_rationale: string; validation_status: "VALID" | "INVALID_SOURCE" | "INVALID_QUOTE" | "QUARANTINED";
  validation_reason: string | null; review_status: ReviewStatus; review_note: string | null; source_stale: boolean; source: Source | null; duplicate_evidence: boolean;
}
export interface ConflictItem { id: string; title: string; claims: Evidence[]; why_they_conflict: string; what_can_be_concluded: string; what_remains_unknown: string; validation_status: string; validation_reason: string | null }
export interface ConflictsResponse {
  revision: number; conflicts: ConflictItem[]; quarantined_conflicts: ConflictItem[]; conditions_and_traps: { claim_ids: string[]; condition: string; founder_implication: string }[];
  hypothesis_assessment: { hypothesis_part: string; status: string; claim_ids: string[]; reason: string; validator_note?: string | null }[]; research_gaps: string[]; insufficient_evidence: Evidence[];
}
export interface BCItem { claim_ids: string[]; evidence_grade: "SOURCE_STATED" | "QUALIFIED" | "ANALYSIS"; kind: string; qualification?: string; [k: string]: unknown }
export interface BattlecardContent {
  executive_summary: string; executive_summary_warning: string | null; competitor_overview: BCItem[]; pricing_and_feature_restrictions: BCItem[]; competitor_weaknesses: BCItem[];
  where_we_can_differentiate: BCItem[]; where_competitor_may_be_stronger: BCItem[]; positioning_opportunities: BCItem[]; objections: BCItem[]; do_not_claim: BCItem[];
  ideas_needing_founder_evidence: { recommendation: string; reason: string; claim_ids: string[] }[]; discovery_questions: string[]; unresolved_questions: string[];
}
export interface Battlecard { id: string; revision: number; created_at: string; trigger: string; content: BattlecardContent; analysis: Record<string, unknown>; validation_report: { quarantined_items: { section: string; item: string; reason: string }[]; quarantined_count: number; kept_items: number }; content_hash: string }
export interface Diff { executive_summary_changed: boolean; old_executive_summary: string; new_executive_summary: string; changed: boolean; sections: Record<string, { added: string[]; removed: string[]; unchanged: number }> }
export interface History {
  events: { id: string; type: string; actor: string; revision: number; payload: Record<string, unknown>; created_at: string }[];
  revisions: { revision: number; created_at: string; trigger: string; content_hash: string; executive_summary: string }[];
  challenges: { id: string; kind: string; text: string; claim_id: string | null; from_revision: number; to_revision: number; status: string; resolution_summary: string | null; created_at: string }[];
  approvals: { id: string; revision: number; decision: string; note: string; created_at: string; valid: boolean; invalidated_reason: string | null }[];
}
export interface TimeReport {
  baseline: { seconds: number | null; kind: "MEASURED" | "ESTIMATED" | null; label: string };
  assisted: { collection_seconds: number; agent_processing_seconds: number; model_inference_seconds: number; human_review_active_seconds: number; human_review_wall_clock_seconds: number | null; total_seconds: number; workflow_wall_clock_seconds: number | null; complete: boolean; notes: string[] };
  saving: { status: "NO_BASELINE" | "WORKFLOW_INCOMPLETE" | "REPLAY_NOT_MEASURED" | "CALCULATED"; message: string; seconds: number | null; percent: number | null; basis: string | null };
}
export interface AiUsage { total_calls: number; replayed_calls: number; models: string[]; by_agent: Record<string, { calls: number; failed_calls: number; prompt_tokens: number; completion_tokens: number; tokens_reported_calls: number; duration_ms: number }>; token_note: string }
export interface Runtime { provider: string; model: string; ollama_reachable: boolean; model_available: boolean; ollama_version: string | null; model_digest: string | null; model_license: string | null; parameter_size: string | null; quantization: string | null; detail: string | null; setup_hint: string | null; hosted_inference_used: boolean; snapshots: Snapshot[] }
export interface Snapshot { id: string; title: string; competitor_name: string; description: string; source_count: number; captured: string | null; replays: ReplaySummary[]; suggested_founder?: { product_name: string; product_description: string; target_customer: string; positioning_hypothesis: string } | null }

const BASE = "/api/v1";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${BASE}${path}`, { ...init, headers: { ...(init?.body && !(init.body instanceof FormData) ? { "Content-Type": "application/json" } : {}), ...init?.headers }, cache: "no-store" });
  } catch {
    throw new ApiRequestError(0, "NETWORK", "Cannot reach the FactCard API. Check that the backend is running.");
  }
  if (!res.ok) {
    let body: ApiErrorBody | null = null;
    try { body = await res.json(); } catch { /* non-JSON error */ }
    throw new ApiRequestError(res.status, body?.error.code ?? "HTTP_ERROR", body?.error.message ?? `Request failed (${res.status}).`, body?.error.details ?? {});
  }
  return (res.status === 204 ? undefined : await res.json()) as T;
}
const json = (method: string, body?: unknown): RequestInit => ({ method, body: body === undefined ? undefined : JSON.stringify(body) });

export const api = {
  runtime: () => request<Runtime>("/runtime"),
  checkUrl: (url: string) => request<{ ok: true }>("/urls/check", json("POST", { url })),
  listRuns: () => request<RunList>("/research-runs"),
  createRun: (body: unknown) => request<{ research_run_id: string }>("/research-runs", json("POST", body)),
  getRun: (id: string) => request<RunDetail>(`/research-runs/${id}`),
  execute: (id: string) => request<{ status: string }>(`/research-runs/${id}/execute`, json("POST")),
  evidence: (id: string) => request<{ items: Evidence[] }>(`/research-runs/${id}/evidence`),
  getSource: (id: string, sid: string) => request<Source>(`/research-runs/${id}/sources/${sid}`),
  addPaste: (id: string, body: unknown) => request<Source>(`/research-runs/${id}/sources`, json("POST", body)),
  upload: (id: string, form: FormData) => request<Source>(`/research-runs/${id}/sources/upload`, { method: "POST", body: form }),
  review: (id: string, cid: string, review_status: string, review_note = "") => request<{ analysis_stale: boolean; status: string; claim: Evidence }>(`/research-runs/${id}/claims/${cid}/review`, json("PATCH", { review_status, review_note })),
  conflicts: (id: string) => request<ConflictsResponse>(`/research-runs/${id}/conflicts`),
  battlecard: (id: string, revision?: number) => request<Battlecard>(`/research-runs/${id}/battlecard${revision ? `?revision=${revision}` : ""}`),
  compare: (id: string, from: number, to: number) => request<{ diff: Diff }>(`/research-runs/${id}/battlecard/compare?from=${from}&to=${to}`),
  challenge: (id: string, body: { kind: string; claim_id?: string | null; challenge_text: string }) => request<{ challenge_id: string; new_revision: number }>(`/research-runs/${id}/challenges`, json("POST", body)),
  history: (id: string) => request<History>(`/research-runs/${id}/history`),
  approve: (id: string, body: unknown) => request<{ approved: boolean }>(`/research-runs/${id}/approve`, json("POST", body)),
  reject: (id: string, reason: string) => request<{ rejected: boolean }>(`/research-runs/${id}/reject`, json("POST", { reason })),
  heartbeat: (id: string) => request<{ review_active_seconds: number }>(`/research-runs/${id}/review/heartbeat`, json("POST")),
  setBaseline: (id: string, seconds: number, kind: "MEASURED" | "ESTIMATED", note = "") => request<unknown>(`/research-runs/${id}/baseline`, json("PUT", { seconds, kind, note })),
  timeReport: (id: string) => request<TimeReport>(`/research-runs/${id}/time-report`),
  metrics: (id: string) => request<{ time: TimeReport; ai_usage: AiUsage }>(`/research-runs/${id}/metrics`),
  exportUrl: (id: string, format: "markdown" | "pdf" | "json") => `${BASE}/research-runs/${id}/export?format=${format}`,
};
