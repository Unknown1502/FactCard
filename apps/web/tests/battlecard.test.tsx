import { render, screen } from "@testing-library/react";
import { Suspense } from "react";
import { vi } from "vitest";
import BattlecardPage from "@/app/runs/[id]/battlecard/page";
import TimeSaved from "@/app/runs/[id]/time/page";
import { RunProvider } from "@/components/RunProvider";
import { api, type Battlecard } from "@/lib/api";
import { evidence, run } from "./factories";

const card: Battlecard = {
  id: "b1", revision: 1, created_at: "2026-12-01T00:00:00Z", trigger: "INITIAL", content_hash: "h", analysis: {}, validation_report: { quarantined_items: [], quarantined_count: 0, kept_items: 1 },
  content: { executive_summary: "Acme prices per seat.", executive_summary_warning: null, competitor_overview: [{ statement: "Pro is $29 per user per month.", claim_ids: ["e1"], evidence_grade: "SOURCE_STATED", kind: "EVIDENCE_LINKED" }],
    pricing_and_feature_restrictions: [], competitor_weaknesses: [], where_we_can_differentiate: [], where_competitor_may_be_stronger: [], positioning_opportunities: [], objections: [], do_not_claim: [],
    ideas_needing_founder_evidence: [], discovery_questions: ["Do you need SSO?"], unresolved_questions: [] },
};

function page(ui: React.ReactElement) {
  return render(<RunProvider id="r1"><Suspense fallback="loading">{ui}</Suspense></RunProvider>);
}
// A pre-fulfilled thenable lets React's `use()` read it synchronously (no Suspense flicker in tests).
const params = Object.assign(Promise.resolve({ id: "r1" }), { status: "fulfilled", value: { id: "r1" } }) as Promise<{ id: string }>;

test("export buttons are disabled and explained until the founder approves", async () => {
  vi.spyOn(api, "getRun").mockResolvedValue(run({ export_unlocked: false }));
  vi.spyOn(api, "battlecard").mockResolvedValue(card);
  vi.spyOn(api, "evidence").mockResolvedValue({ items: [evidence()] });
  page(<BattlecardPage params={params} />);
  expect(await screen.findByText("Pro is $29 per user per month.")).toBeInTheDocument();
  for (const name of ["Export Markdown", "Export PDF", "Export JSON"]) expect(screen.getByRole("button", { name })).toBeDisabled();
  expect(screen.getByText(/Export is locked\./)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Open source for evidence E1" })).toBeInTheDocument();
});

test("after approval export links point at the gated export endpoint", async () => {
  vi.spyOn(api, "getRun").mockResolvedValue(run({ status: "APPROVED", export_unlocked: true, approval: { approved: true, approved_at: "2026-12-02T00:00:00Z", revision: 1, note: null, approver: "A" } }));
  vi.spyOn(api, "battlecard").mockResolvedValue(card);
  vi.spyOn(api, "evidence").mockResolvedValue({ items: [evidence()] });
  page(<BattlecardPage params={params} />);
  const md = await screen.findByRole("link", { name: "Export Markdown" });
  expect(md).toHaveAttribute("href", "/api/v1/research-runs/r1/export?format=markdown");
  expect(screen.queryByText(/Export is locked\./)).not.toBeInTheDocument();
});

test("time report shows 'Baseline not recorded' rather than inventing a saving", async () => {
  vi.spyOn(api, "getRun").mockResolvedValue(run());
  vi.spyOn(api, "metrics").mockResolvedValue({
    time: { baseline: { seconds: null, kind: null, label: "Baseline not recorded" }, saving: { status: "NO_BASELINE", message: "Baseline not recorded", seconds: null, percent: null, basis: null },
      assisted: { collection_seconds: 4, agent_processing_seconds: 120, model_inference_seconds: 110, human_review_active_seconds: 300, human_review_wall_clock_seconds: null, total_seconds: 424, workflow_wall_clock_seconds: null, complete: false, notes: ["n"] } },
    ai_usage: { total_calls: 0, replayed_calls: 0, models: [], by_agent: {}, token_note: "" } });
  page(<TimeSaved params={params} />);
  expect(await screen.findByText("Baseline not recorded", { selector: "p" })).toBeInTheDocument();
  expect(screen.queryByText(/%/)).not.toBeInTheDocument();
  expect(screen.getByText("7m 4s so far")).toBeInTheDocument();
});

test("an estimated baseline is labelled as an estimate", async () => {
  vi.spyOn(api, "getRun").mockResolvedValue(run({ status: "APPROVED" }));
  vi.spyOn(api, "metrics").mockResolvedValue({
    time: { baseline: { seconds: 7200, kind: "ESTIMATED", label: "Estimated manual baseline (not timed)" }, saving: { status: "CALCULATED", message: "Estimated saving (baseline is the founder's estimate, not a timed manual run).", seconds: 6000, percent: 83.3, basis: "ESTIMATED" },
      assisted: { collection_seconds: 4, agent_processing_seconds: 600, model_inference_seconds: 500, human_review_active_seconds: 596, human_review_wall_clock_seconds: 900, total_seconds: 1200, workflow_wall_clock_seconds: 1500, complete: true, notes: [] } },
    ai_usage: { total_calls: 3, replayed_calls: 0, models: ["qwen2.5:7b-instruct"], by_agent: { CLAIM_EXTRACTOR: { calls: 1, failed_calls: 0, prompt_tokens: 100, completion_tokens: 50, tokens_reported_calls: 1, duration_ms: 1 } }, token_note: "x" } });
  page(<TimeSaved params={params} />);
  expect((await screen.findAllByText(/Estimated manual baseline \(not timed\)/)).length).toBeGreaterThan(0);
  expect(screen.getByText(/Estimated saving/)).toBeInTheDocument();
});
