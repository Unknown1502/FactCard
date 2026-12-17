import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import Dashboard from "@/app/page";
import { ApiRequestError, api } from "@/lib/api";

const summary = { id: "r1", product_name: "Quickly", status: "REVIEW_REQUIRED" as const, mode: "LIVE", created_at: "2026-12-01T00:00:00Z", updated_at: "2026-12-02T00:00:00Z", current_revision: 1, competitor_names: ["Acme"], source_count: 2, claim_count: 5, approved: false };

test("shows an empty state with a call to action and no invented metrics", async () => {
  vi.spyOn(api, "listRuns").mockResolvedValue({ items: [], metrics: { total: 0, awaiting_review: 0, approved: 0, failed: 0, in_progress: 0 } });
  render(<Dashboard />);
  expect(await screen.findByText("No research yet")).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Start your first audit" })).toHaveAttribute("href", "/new");
  expect(screen.getByLabelText("Research overview")).toHaveTextContent("Research projects0");
});

test("lists previous research with status and real counts", async () => {
  vi.spyOn(api, "listRuns").mockResolvedValue({ items: [summary], metrics: { total: 1, awaiting_review: 1, approved: 0, failed: 0, in_progress: 0 } });
  render(<Dashboard />);
  const link = await screen.findByRole("link", { name: /Quickly vs Acme/ });
  expect(link).toHaveAttribute("href", "/runs/r1");
  expect(link).toHaveTextContent("2 sources · 5 verified claims");
  expect(link).toHaveTextContent("Your review needed");
});

test("shows an actionable error and retries", async () => {
  const spy = vi.spyOn(api, "listRuns").mockRejectedValueOnce(new ApiRequestError(0, "NETWORK", "Cannot reach the FactCard API. Check that the backend is running."))
    .mockResolvedValue({ items: [], metrics: { total: 0, awaiting_review: 0, approved: 0, failed: 0, in_progress: 0 } });
  render(<Dashboard />);
  expect(await screen.findByRole("alert")).toHaveTextContent("Cannot reach the FactCard API");
  await userEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByText("No research yet")).toBeInTheDocument();
  expect(spy).toHaveBeenCalledTimes(2);
});
