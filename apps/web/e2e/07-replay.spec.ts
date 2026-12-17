import { expect, test, type Page } from "@playwright/test";
import { confirmAll } from "./helpers";

// Replay is a real feature of the product: recorded model output goes through the same validators, review and approval.
// Nothing is stubbed here: the e2e backend's fake model is never consulted because REPLAY runs cannot reach a model.
async function startReplay(page: Page, recording: RegExp) {
  await page.goto("/new");
  await page.locator("label", { hasText: "Captured snapshot" }).click();
  await page.getByLabel("Snapshot", { exact: true }).selectOption("synthetic-acme");
  await page.getByLabel(/Replay a recorded model run/).check();
  const select = page.getByLabel("Recording");
  const option = select.locator("option", { hasText: recording });
  await select.selectOption(await option.getAttribute("value") as string);
  await page.getByRole("button", { name: "Start research" }).click();
  await expect(page).toHaveURL(/\/runs\/[0-9a-f-]+$/);
  await expect(page.getByText("Analysis finished. Your review is needed.")).toBeVisible({ timeout: 60_000 });
}

test("replaying the complete synthetic recording is labelled synthetic, complete, and goes through the real review gate", async ({ page, request }) => {
  await startReplay(page, /complete scripted run/);
  await expect(page.getByText("Synthetic example", { exact: true }).first()).toBeVisible();
  await expect(page.getByText("Synthetic example, not real research")).toBeVisible();
  await expect(page.getByText("Replayed recording", { exact: true })).toHaveCount(0);
  await expect(page.getByText("Live local model")).toHaveCount(0);
  await expect(page.getByText("Analysis: Complete")).toBeVisible();
  await expect(page.getByText(/10 of 10 page sections analysed/)).toBeVisible();

  const id = page.url().split("/").pop()!;
  const run = await (await request.get(`/api/v1/research-runs/${id}`)).json();
  expect(run.inference_mode).toBe("REPLAY");
  expect(run.replay.origin_kind).toBe("SYNTHETIC_SCRIPTED");
  expect(run.replay.synthetic).toBe(true);

  // time report: no saving is invented for output that was not produced now
  await page.goto(`/runs/${id}/time`);
  await expect(page.getByText("Not measured: replayed recording")).toBeVisible();
  await expect(page.getByText(/replayed from a recording/)).toBeVisible();

  // a challenge needs fresh model calls, which a recording cannot supply: refused, never sent to a live model
  const r = await request.post(`/api/v1/research-runs/${id}/challenge`, { data: { kind: "NATURAL_LANGUAGE", challenge_text: "Our buyers are EU-only." } });
  expect(r.status()).toBe(409);
  expect((await r.json()).error.code).toBe("REPLAY_HAS_NO_RESPONSE_FOR_CHALLENGE");

  // the same approval gate: unaccepted claims are refused
  await page.goto(`/runs/${id}/decision`);
  await confirmAll(page);
  await page.getByRole("button", { name: "Approve battlecard" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "Not approved" })).toBeVisible();
});

test("replaying the partial synthetic run says it is partial and requires an explicit acknowledgement", async ({ page, request }) => {
  await startReplay(page, /partial scripted run/);
  await expect(page.getByText("Analysis: Partial")).toBeVisible();
  await expect(page.getByText("Partial analysis: not all evidence was analysed")).toBeVisible();   // progress page coverage notice
  const id = page.url().split("/").pop()!;
  await page.goto(`/runs/${id}/decision`);
  await page.getByRole("button", { name: "Accept all cited claims" }).click();
  await confirmAll(page);
  const approve = page.getByRole("button", { name: "Approve battlecard" });
  await expect(approve).toBeDisabled();                       // the three confirmations are not enough
  const ack = page.getByLabel(/I understand this analysis is partial/);
  await ack.check();
  await expect(approve).toBeEnabled();
  await approve.click();
  await expect(page.getByText("Approved for revision 1")).toBeVisible();

  const md = await (await request.get(`/api/v1/research-runs/${id}/export?format=markdown`)).text();
  expect(md).toContain("REPLAYED from recorded model calls");
  expect(md).toContain("SYNTHETIC EXAMPLE");
  expect(md).toContain("ANALYSIS COVERAGE IS PARTIAL");
});

test("the setup form does not offer a recording until a snapshot is chosen, and locks the product details to the recording", async ({ page }) => {
  await page.goto("/new");
  await page.locator("label", { hasText: "Captured snapshot" }).click();
  await expect(page.getByLabel(/Replay a recorded model run/)).toHaveCount(0);
  await page.getByLabel("Snapshot", { exact: true }).selectOption("synthetic-acme");
  await page.getByLabel(/Replay a recorded model run/).check();
  await expect(page.getByLabel("Product name")).toHaveAttribute("readonly", "");
  await page.getByRole("button", { name: "Start research" }).click();
  await expect(page.getByText("Choose a recording to replay.")).toBeVisible();
});
