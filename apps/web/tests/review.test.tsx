import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import ApprovalPanel from "@/components/ApprovalPanel";
import ChallengeBox from "@/components/ChallengeBox";
import { ApiRequestError, api } from "@/lib/api";
import { run } from "./factories";

test("challenge requires text, then submits natural language to the API", async () => {
  const challenge = vi.spyOn(api, "challenge").mockResolvedValue({ challenge_id: "c1", new_revision: 2 });
  const done = vi.fn();
  render(<ChallengeBox runId="r1" disabled={false} onDone={done} />);
  await userEvent.click(screen.getByRole("button", { name: "Re-analyse with my context" }));
  expect(screen.getByText("Write what is wrong or missing first.")).toBeInTheDocument();
  expect(challenge).not.toHaveBeenCalled();
  await userEvent.type(screen.getByLabelText(/What is wrong or missing/), "Our customers care about EU data residency.");
  await userEvent.click(screen.getByRole("button", { name: "Re-analyse with my context" }));
  await waitFor(() => expect(done).toHaveBeenCalled());
  expect(challenge).toHaveBeenCalledWith("r1", { kind: "NATURAL_LANGUAGE", challenge_text: "Our customers care about EU data residency." });
});

test("approval needs all three confirmations before the button enables", async () => {
  const approve = vi.spyOn(api, "approve").mockResolvedValue({ approved: true });
  const changed = vi.fn();
  render(<ApprovalPanel run={run()} onChanged={changed} />);
  const btn = screen.getByRole("button", { name: "Approve battlecard" });
  expect(btn).toBeDisabled();
  for (const box of screen.getAllByRole("checkbox")) await userEvent.click(box);
  expect(btn).toBeEnabled();
  await userEvent.click(btn);
  await waitFor(() => expect(changed).toHaveBeenCalled());
  expect(approve).toHaveBeenCalledWith("r1", expect.objectContaining({ reviewed_key_claims: true, reviewed_uncertainty: true, reviewed_positioning: true }));
});

test("a backend refusal is shown verbatim and approval is not claimed", async () => {
  vi.spyOn(api, "approve").mockRejectedValue(new ApiRequestError(409, "CLAIMS_NOT_REVIEWED", "2 claim(s) used in the battlecard have not been accepted by the founder."));
  const changed = vi.fn();
  render(<ApprovalPanel run={run()} onChanged={changed} />);
  for (const box of screen.getAllByRole("checkbox")) await userEvent.click(box);
  await userEvent.click(screen.getByRole("button", { name: "Approve battlecard" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("have not been accepted by the founder");
  expect(changed).not.toHaveBeenCalled();
});

test("approval is unavailable while the analysis is still running", () => {
  render(<ApprovalPanel run={run({ status: "ANALYZING" })} onChanged={vi.fn()} />);
  expect(screen.getByRole("button", { name: "Approve battlecard" })).toBeDisabled();
  expect(screen.getByText(/Approval opens when the analysis is finished/)).toBeInTheDocument();
});

test("an approved run shows the approval and no approve button", () => {
  render(<ApprovalPanel run={run({ status: "APPROVED", approval: { approved: true, approved_at: "2026-12-02T00:00:00Z", revision: 2, note: null, approver: "Priya" } })} onChanged={vi.fn()} />);
  expect(screen.getByText("Approved for revision 2")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Approve battlecard" })).not.toBeInTheDocument();
});
