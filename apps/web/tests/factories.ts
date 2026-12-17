import type { Evidence, RunDetail, Source } from "@/lib/api";

export const source = (o: Partial<Source> = {}): Source => ({
  id: "s1", competitor_id: "c1", submitted_url: "https://acme.test/pricing", final_url: "https://acme.test/pricing", page_title: "Acme Pricing", source_type: "PRICING",
  origin: "LIVE_FETCH", origin_label: "Live fetch", collected_at: "2026-12-01T10:00:00Z", published_at: null, http_status: 200, content_hash: "abc", fetch_status: "SUCCESS",
  failure_category: null, failure_reason: null, robots_status: "ALLOWED", text_length: 500, injection_flags: [], snapshot_note: null, snapshot_original_collected_at: null,
  stale: false, manual_fallback_available: false, duplicate_of_source_id: null, ...o,
});

export const evidence = (o: Partial<Evidence> = {}): Evidence => ({
  id: "e1", ref: "E1", competitor_name: "Acme", claim_text: "Pro costs $29 per user per month", claim_category: "PRICE", epistemic_status: "SOURCE_STATED",
  agent_epistemic_status: "SOURCE_STATED", audited_label: null, audited_reason: null, quote: "Pro plan: $29 per user per month, billed annually.", submitted_quote: null,
  char_start: 10, char_end: 60, interpretation: "Per-seat pricing", confidence_label: "HIGH", confidence_rationale: "Direct", validation_status: "VALID", validation_reason: null,
  review_status: "PENDING", review_note: null, source_stale: false, source: source(), duplicate_evidence: false, ...o,
});

export const run = (o: Partial<RunDetail> = {}): RunDetail => ({
  id: "r1", status: "REVIEW_REQUIRED", mode: "LIVE", snapshot_id: null, created_at: "2026-12-01T10:00:00Z", updated_at: "2026-12-01T10:05:00Z", product_name: "Quickly",
  product_description: "Quickly sets up in ten minutes.", target_customer: "Small firms", positioning_hypothesis: "Easier than Acme", scope: ["PRICING"], current_revision: 1,
  analysis_stale: false, failure_reason: null, job_running: false, competitors: [{ id: "c1", name: "Acme" }], sources: [source()], stages: [], inference_mode: "LIVE", replay: null, coverage_status: "COMPLETE", coverage: null, retrying: null,
  counts: { sources: 1, sources_usable: 1, sources_failed: 0, claims: 2, claims_valid: 2, claims_quarantined: 0, claims_accepted: 0, pending_challenges: 0 },
  has_battlecard: true, approval: { approved: false, approved_at: null, revision: null, note: null, approver: null }, export_unlocked: false,
  baseline: { seconds: null, kind: null }, review_active_seconds: 0, ...o,
});
