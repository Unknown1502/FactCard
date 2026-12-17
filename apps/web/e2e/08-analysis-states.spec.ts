import { expect, test } from "@playwright/test";
import { seed } from "./helpers";

// A transient model failure cannot be provoked on demand in a deterministic test, so these tests take a REAL run's detail from the
// server and change only the fields the backend sets in each state (status, coverage_status, retrying, failure_reason). They check
// that the interface tells Complete / Partial / Failed / Retrying apart. The backend side of each state is covered by the pytest suite.
async function withPatch(page: import("@playwright/test").Page, id: string, patch: Record<string, unknown>) {
  await page.route(`**/api/v1/research-runs/${id}`, async (route) => {
    const res = await route.fetch();
    await route.fulfill({ response: res, json: { ...(await res.json()), ...patch } });
  });
}

test("Retrying: a pending model retry is announced, with the attempt and wait, and nothing is called complete", async ({ page, request }) => {
  const id = await seed(request, "calm");
  await withPatch(page, id, { status: "ANALYZING", job_running: true, coverage_status: null, coverage: null, has_battlecard: false,
    retrying: { label: "CLAIM_EXTRACTOR:batch-2/8", attempt: 2, of: 3, wait_seconds: 30, category: "RESOURCE_EXHAUSTED", message: "out of memory" } });
  await page.goto(`/runs/${id}`);
  await expect(page.getByText("Analysis: Retrying")).toBeVisible();
  await expect(page.getByText("Retrying a model call")).toBeVisible();
  await expect(page.getByText(/Retry 2 of 3 will start in about 30 s/)).toBeVisible();
  await expect(page.getByText(/resource exhausted/)).toBeVisible();
  await expect(page.getByText("Analysis: Complete")).toHaveCount(0);
});

test("Failed: the run says it failed and offers a retry from where it stopped", async ({ page, request }) => {
  const id = await seed(request, "calm");
  await withPatch(page, id, { status: "FAILED", coverage_status: "PARTIAL", failure_reason: "The model could not be loaded because the machine ran out of memory (after 3 retries).", retrying: null });
  await page.goto(`/runs/${id}`);
  await expect(page.getByText("Analysis: Failed")).toBeVisible();
  await expect(page.getByText("This research stopped")).toBeVisible();
  await expect(page.getByText(/ran out of memory \(after 3 retries\)/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Retry from where it stopped" })).toBeVisible();
  await expect(page.getByText("Analysis: Partial")).toHaveCount(0);       // failure wins over partial; never shown as both
});

test("Partial: chunk counts are shown and the dashboard row carries the badge", async ({ page, request }) => {
  const id = await seed(request, "calm");
  const coverage = { status: "PARTIAL", reasons: ["2 chunk(s) in 1 failed model call(s) were not analysed"], chunks_total: 29, chunks_selected: 29, chunks_analysed_ok: 27,
    chunks_failed: 2, chunks_skipped_budget: 0, batches_total: 8, batches_ok: 7, batches_failed: 1, failed_batches: ["batch-2/8"], retries: 3, skipped_chunks: [] };
  await withPatch(page, id, { coverage_status: "PARTIAL", coverage });
  await page.goto(`/runs/${id}`);
  await expect(page.getByText("Analysis: Partial")).toBeVisible();
  await expect(page.getByText(/27 of 29 page sections were analysed successfully; 2 failed in 1 model call/)).toBeVisible();
  await expect(page.getByText(/3 retries were used/)).toBeVisible();

  await page.route("**/api/v1/research-runs", async (route) => {
    if (route.request().method() !== "GET") return route.continue();
    const res = await route.fetch(); const body = await res.json();
    body.items = body.items.map((r: { id: string }) => r.id === id ? { ...r, coverage_status: "PARTIAL" } : r);
    await route.fulfill({ response: res, json: body });
  });
  await page.goto("/");
  await expect(page.locator(`a[href="/runs/${id}"]`)).toContainText("Analysis: Partial");
});

test("Complete: a normal finished run is labelled complete and live", async ({ page, request }) => {
  const id = await seed(request, "calm");
  await page.goto(`/runs/${id}`);
  await expect(page.getByText("Analysis: Complete")).toBeVisible();
  await expect(page.getByText("Live local model")).toBeVisible();
  await expect(page.getByText(/Analysis complete: \d+ of \d+ page sections analysed/)).toBeVisible();
});
