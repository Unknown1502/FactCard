import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import EvidenceCard from "@/components/EvidenceCard";
import { filterEvidence } from "@/lib/evidence";
import { evidence, source } from "./factories";

const noFilter = { category: "", label: "", review: "", q: "", showQuarantined: true };

test("an evidence card shows the exact quotation, source link, retrieval date and label", () => {
  render(<EvidenceCard e={evidence()} />);
  expect(screen.getByText("Pro plan: $29 per user per month, billed annually.")).toBeInTheDocument();
  const link = screen.getByRole("link", { name: /acme.test\/pricing/ });
  expect(link).toHaveAttribute("href", "https://acme.test/pricing");
  expect(link).toHaveAttribute("target", "_blank");
  expect(link).toHaveAttribute("rel", expect.stringContaining("noopener"));
  expect(screen.getByText("Source-stated")).toBeInTheDocument();
  expect(screen.getByText(/retrieved/)).toBeInTheDocument();
});

test("snapshot and pasted sources are labelled as not live", () => {
  render(<><EvidenceCard e={evidence({ source: source({ origin: "SNAPSHOT", origin_label: "Captured snapshot (not a live fetch)" }) })} />
    <EvidenceCard e={evidence({ id: "e2", ref: "E2", source: source({ origin: "MANUAL_PASTE", origin_label: "Pasted by founder (not fetched)" }) })} /></>);
  expect(screen.getByText("Captured snapshot (not a live fetch)")).toBeInTheDocument();
  expect(screen.getByText("Pasted by founder (not fetched)")).toBeInTheDocument();
});

test("a quarantined claim is clearly marked and offers no review actions", () => {
  const q = evidence({ validation_status: "INVALID_QUOTE", quote: null, submitted_quote: "Invented sentence", validation_reason: "The quoted text does not appear in the stored source text." });
  render(<EvidenceCard e={q} actions={{ onInspect: vi.fn(), onReview: vi.fn(), onChallenge: vi.fn() }} />);
  expect(screen.getByText(/Quarantined: failed verification/)).toBeInTheDocument();
  expect(screen.getByText(/Invented sentence/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Accept evidence" })).not.toBeInTheDocument();
});

test("review buttons call the handlers", async () => {
  const a = { onInspect: vi.fn(), onReview: vi.fn(), onChallenge: vi.fn() };
  const e = evidence();
  render(<EvidenceCard e={e} actions={a} />);
  await userEvent.click(screen.getByRole("button", { name: "Accept evidence" }));
  await userEvent.click(screen.getByRole("button", { name: "Exclude" }));
  await userEvent.click(screen.getByRole("button", { name: "Inspect source" }));
  await userEvent.click(screen.getByRole("button", { name: "Challenge or add context" }));
  expect(a.onReview).toHaveBeenNthCalledWith(1, e, "ACCEPTED");
  expect(a.onReview).toHaveBeenNthCalledWith(2, e, "EXCLUDED");
  expect(a.onInspect).toHaveBeenCalledWith(e);
  expect(a.onChallenge).toHaveBeenCalledWith(e);
});

test("filtering and sorting", () => {
  const items = [evidence(), evidence({ id: "e2", ref: "E2", claim_category: "FEATURE", claim_text: "SSO is Enterprise only", epistemic_status: "INFERENCE", review_status: "ACCEPTED" }),
    evidence({ id: "e3", ref: "E3", validation_status: "INVALID_QUOTE", quote: null }), evidence({ id: "e4", ref: "E10", claim_category: "LIMIT", audited_label: "CONFLICT" })];
  expect(filterEvidence(items, noFilter, "ref").map((e) => e.id)).toEqual(["e1", "e2", "e3", "e4"]);
  expect(filterEvidence(items, { ...noFilter, showQuarantined: false }, "ref").map((e) => e.id)).toEqual(["e1", "e2", "e4"]);
  expect(filterEvidence(items, { ...noFilter, category: "FEATURE" }, "ref").map((e) => e.id)).toEqual(["e2"]);
  expect(filterEvidence(items, { ...noFilter, label: "CONFLICT" }, "ref").map((e) => e.id)).toEqual(["e4"]);
  expect(filterEvidence(items, { ...noFilter, review: "ACCEPTED" }, "ref").map((e) => e.id)).toEqual(["e2"]);
  expect(filterEvidence(items, { ...noFilter, q: "sso" }, "ref").map((e) => e.id)).toEqual(["e2"]);
  expect(filterEvidence(items, noFilter, "category").map((e) => e.claim_category)).toEqual(["FEATURE", "LIMIT", "PRICE", "PRICE"]);
});
