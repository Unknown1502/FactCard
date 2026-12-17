import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import ApprovalPanel from "@/components/ApprovalPanel";
import SetupForm, { validateSetup } from "@/components/SetupForm";
import { AnalysisBadge, InferenceBadge } from "@/components/ui";
import { api, type Coverage } from "@/lib/api";
import { analysisState } from "@/lib/format";
import { run } from "./factories";

const partial: Coverage = {
  status: "PARTIAL", reasons: ["2 chunk(s) in 2 failed model call(s) were not analysed"], chunks_total: 29, chunks_selected: 21, chunks_analysed_ok: 19, chunks_failed: 2, chunks_skipped_budget: 8,
  batches_total: 6, batches_ok: 4, batches_failed: 2, failed_batches: ["batch-1/6", "batch-2/6"], retries: 0, skipped_chunks: [],
};

test("analysisState reports retrying before anything else, then failed, partial, complete", () => {
  const retry = { label: "x", attempt: 1, of: 3, wait_seconds: 15, category: "RESOURCE_EXHAUSTED", message: "oom" };
  expect(analysisState({ status: "ANALYZING", coverage_status: null, retrying: retry })).toBe("RETRYING");
  expect(analysisState({ status: "FAILED", coverage_status: "PARTIAL", retrying: null })).toBe("FAILED");
  expect(analysisState({ status: "REVIEW_REQUIRED", coverage_status: "PARTIAL", retrying: null })).toBe("PARTIAL");
  expect(analysisState({ status: "REVIEW_REQUIRED", coverage_status: "COMPLETE", retrying: null })).toBe("COMPLETE");
  expect(analysisState({ status: "CREATED", coverage_status: null, retrying: null })).toBeNull();
});

test("badges name the inference mode and analysis state in words", () => {
  render(<><InferenceBadge mode="REPLAY" /><InferenceBadge mode="LIVE" /><AnalysisBadge state="PARTIAL" /></>);
  expect(screen.getByText("Replayed recording")).toBeInTheDocument();
  expect(screen.getByText("Live local model")).toBeInTheDocument();
  expect(screen.getByText("Analysis: Partial")).toBeInTheDocument();
});

test("a synthetic replay is badged as a synthetic example, never as a plain recording or a real run", () => {
  render(<><InferenceBadge mode="REPLAY" synthetic /><InferenceBadge mode="LIVE" synthetic /></>);
  expect(screen.getByText("Synthetic example")).toBeInTheDocument();
  expect(screen.queryByText("Replayed recording")).not.toBeInTheDocument();
  expect(screen.getByText("Live local model")).toBeInTheDocument();   // the flag only applies to replays
});

test("partial analysis cannot be approved until the founder acknowledges it", async () => {
  const approve = vi.spyOn(api, "approve").mockResolvedValue({ approved: true });
  render(<ApprovalPanel run={run({ coverage_status: "PARTIAL", coverage: partial })} onChanged={() => undefined} />);
  const btn = screen.getByRole("button", { name: "Approve battlecard" });
  const boxes = screen.getAllByRole("checkbox");
  expect(boxes).toHaveLength(4);
  for (const box of boxes.slice(0, 3)) await userEvent.click(box);
  expect(btn).toBeDisabled();
  await userEvent.click(boxes[3]);
  expect(btn).toBeEnabled();
  await userEvent.click(btn);
  await waitFor(() => expect(approve).toHaveBeenCalledWith("r1", expect.objectContaining({ acknowledge_partial_coverage: true })));
});

test("complete analysis shows no partial acknowledgement", () => {
  render(<ApprovalPanel run={run()} onChanged={() => undefined} />);
  expect(screen.getAllByRole("checkbox")).toHaveLength(3);
});

const snap = { id: "synthetic-acme", title: "Acme (synthetic)", competitor_name: "Acme (synthetic)", description: "d", source_count: 5, captured: null,
  suggested_founder: { product_name: "Quickly", product_description: "Quickly sets up in ten minutes.", target_customer: "Small firms", positioning_hypothesis: "We are easier to deploy" },
  replays: [{ id: "r-ok", title: "Recorded run", partial: true }, { id: "r-bad", invalid: true, error: "hash mismatch" }] };

test("replay needs a chosen recording, locks the founder fields and sends replay ids", async () => {
  vi.spyOn(api, "runtime").mockResolvedValue({ snapshots: [snap] } as never);
  const create = vi.spyOn(api, "createRun").mockResolvedValue({ research_run_id: "r9" });
  vi.spyOn(api, "execute").mockResolvedValue({ status: "x" });
  const created = vi.fn();
  render(<SetupForm onCreated={created} />);
  await userEvent.click(screen.getByLabelText(/Captured snapshot/));
  await userEvent.selectOptions(await screen.findByLabelText("Snapshot"), "synthetic-acme");
  await userEvent.click(screen.getByLabelText(/Replay a recorded model run/));
  expect(screen.getByLabelText("Product name")).toHaveAttribute("readonly");
  await userEvent.click(screen.getByRole("button", { name: "Start research" }));
  expect(await screen.findByText("Choose a recording to replay.")).toBeInTheDocument();
  expect(create).not.toHaveBeenCalled();
  expect(screen.getByText(/1 recording\(s\) failed integrity checks/)).toBeInTheDocument();
  await userEvent.selectOptions(screen.getByLabelText("Recording"), "r-ok");
  await userEvent.click(screen.getByRole("button", { name: "Start research" }));
  await waitFor(() => expect(created).toHaveBeenCalledWith("r9"));
  expect(create).toHaveBeenCalledWith(expect.objectContaining({ mode: "SNAPSHOT", inference_mode: "REPLAY", replay_id: "r-ok", snapshot_id: "synthetic-acme" }));
});

test("live inference is the default for snapshots and never sends a replay id", async () => {
  vi.spyOn(api, "runtime").mockResolvedValue({ snapshots: [snap] } as never);
  const create = vi.spyOn(api, "createRun").mockResolvedValue({ research_run_id: "r9" });
  vi.spyOn(api, "execute").mockResolvedValue({ status: "x" });
  render(<SetupForm onCreated={() => undefined} />);
  await userEvent.click(screen.getByLabelText(/Captured snapshot/));
  await userEvent.selectOptions(await screen.findByLabelText("Snapshot"), "synthetic-acme");
  await userEvent.click(screen.getByRole("button", { name: "Start research" }));
  await waitFor(() => expect(create).toHaveBeenCalled());
  expect(create.mock.calls[0][0]).toMatchObject({ inference_mode: "LIVE", replay_id: undefined });
});

test("validateSetup still validates replay selection only for replays", () => {
  const ok = { product_name: "Q", product_description: "Quickly sets up in ten minutes.", target_customer: "Small firms", positioning_hypothesis: "We are easier to deploy" };
  expect(validateSetup(ok, [], "SNAPSHOT", "s", "REPLAY", "").replay).toMatch(/recording/);
  expect(validateSetup(ok, [], "SNAPSHOT", "s", "REPLAY", "r")).toEqual({});
  expect(validateSetup(ok, [], "SNAPSHOT", "s", "LIVE", "")).toEqual({});
});
