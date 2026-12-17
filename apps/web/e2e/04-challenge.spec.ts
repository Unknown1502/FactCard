import { expect, test } from "@playwright/test";
import { seed } from "./helpers";

const V = "/api/v1/research-runs";

test("challenging a claim creates a revised analysis and keeps the original", async ({ page, request }) => {
  const id = await seed(request, "conflict");
  const original = await (await request.get(`${V}/${id}/battlecard?revision=1`)).json();

  await page.goto(`/runs/${id}/evidence`);
  const card = page.getByRole("article", { name: /^Evidence E\d+$/ }).filter({ hasText: "Every plan includes unlimited projects" });
  await card.getByRole("button", { name: "Challenge or add context" }).click();
  const dialog = page.getByRole("dialog", { name: /^Challenge E\d+$/ });
  await expect(dialog).toContainText("Every plan includes unlimited projects");
  await dialog.getByRole("button", { name: "Re-analyse with my context" }).click();
  await expect(dialog.getByText("Explain what is wrong or missing so the analysis can be re-evaluated.")).toBeVisible();  // empty submit is refused
  await dialog.getByLabel("Your explanation").fill("Our customers care about EU data residency, not project limits.");
  await dialog.getByRole("button", { name: "Re-analyse with my context" }).click();
  await expect(page.getByText("Challenge recorded. Re-analysing as a new revision.")).toBeVisible();

  await expect.poll(async () => (await (await request.get(`${V}/${id}`)).json()).current_revision, { timeout: 60_000 }).toBe(2);
  await expect.poll(async () => (await (await request.get(`${V}/${id}`)).json()).status, { timeout: 60_000 }).toBe("REVIEW_REQUIRED");

  await page.goto(`/runs/${id}/decision`);
  await expect(page.getByText("Original (revision 1)")).toBeVisible();
  await expect(page.getByText("Revised (revision 2)")).toBeVisible();
  // the revised summary sits in the "Revised" column of the comparison; the original column keeps the old text
  const revised = page.getByText("Revised (revision 2)").locator("xpath=following-sibling::p");
  const originalCol = page.getByText("Original (revision 1)").locator("xpath=following-sibling::p");
  await expect(revised).toContainText("Emphasis moved to EU data residency per founder challenge.");
  await expect(originalCol).not.toContainText("EU data residency");
  await expect(page.getByText("“Our customers care about EU data residency, not project limits.”")).toBeVisible();   // in the review history

  // the original revision is untouched and still retrievable, byte for byte
  const again = await (await request.get(`${V}/${id}/battlecard?revision=1`)).json();
  expect(again.content_hash).toBe(original.content_hash);
  expect(again.content.executive_summary).toBe(original.content.executive_summary);
  const rev2 = await (await request.get(`${V}/${id}/battlecard?revision=2`)).json();
  expect(rev2.content.executive_summary).not.toBe(original.content.executive_summary);
});

test("the decision room challenge box needs text before it submits", async ({ page, request }) => {
  const id = await seed(request, "calm");
  await page.goto(`/runs/${id}/decision`);
  await page.getByRole("button", { name: "Re-analyse with my context" }).click();
  await expect(page.getByText("Write what is wrong or missing first.")).toBeVisible();
  expect((await (await request.get(`${V}/${id}`)).json()).current_revision).toBe(1);
});
