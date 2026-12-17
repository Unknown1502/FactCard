import { expect, test } from "@playwright/test";
import { seed } from "./helpers";

test("evidence cards show exact quotations, provenance, verification state and openable sources", async ({ page, request, context }) => {
  const id = await seed(request, "conflict");
  await page.goto(`/runs/${id}/evidence`);
  const card = page.getByRole("article", { name: /^Evidence E\d+$/ }).filter({ hasText: "Pro plan costs $29 per user per month billed annually" });
  await expect(card).toBeVisible();
  await expect(card.getByText("Source-stated")).toBeVisible();                        // verification badge
  await expect(card.locator("blockquote")).toContainText("Pro plan: $29 per user per month, billed annually.");
  await expect(card.getByText("Not reviewed")).toBeVisible();

  // fabricated quotations proposed by the (fake) model must be quarantined by the REAL validators, never shown as evidence
  const bad = page.getByRole("article").filter({ hasText: "Pro plan includes free onboarding" });
  await expect(bad).toContainText("Quarantined: failed verification");
  await expect(bad).toContainText("never repairs a quotation");
  await expect(bad.locator("blockquote")).toHaveCount(0);
  await expect(page.getByRole("article").filter({ hasText: "Ghost source claim" })).toContainText("Quarantined");

  // the source link opens the original page in a new tab (the public web is mocked at the browser boundary)
  await context.route("https://acme.test/**", (r) => r.fulfill({ contentType: "text/html", body: "<title>Acme Pricing</title><h1>Mock Acme</h1>" }));
  const link = card.getByRole("link", { name: /acme\.test\/pricing/ });
  await expect(link).toHaveAttribute("href", "https://acme.test/pricing");
  await expect(link).toHaveAttribute("target", "_blank");
  const [popup] = await Promise.all([context.waitForEvent("page"), link.click()]);
  await expect(popup).toHaveURL("https://acme.test/pricing");
  await popup.close();

  // "Inspect source" shows the stored text with the verified quotation highlighted in place
  await card.getByRole("button", { name: "Inspect source" }).click();
  const dialog = page.getByRole("dialog", { name: "Inspect source" });
  await expect(dialog.locator("mark")).toContainText("Pro plan: $29 per user per month, billed annually.");
  await expect(dialog).toContainText("sha256");
  await dialog.getByRole("button", { name: "Close" }).click();
  await expect(dialog).toBeHidden();
});

test("filters narrow the list and say how many are shown", async ({ page, request }) => {
  const id = await seed(request, "conflict");
  await page.goto(`/runs/${id}/evidence`);
  await expect(page.getByRole("article").first()).toBeVisible();
  const total = await page.getByRole("article").count();
  expect(total).toBeGreaterThan(3);
  await page.getByRole("textbox", { name: "Search" }).fill("SSO");
  await expect(page.getByText(new RegExp(`^1 of ${total} shown`))).toBeVisible();
  await page.getByRole("textbox", { name: "Search" }).fill("zzzz-no-such-text");
  await expect(page.getByText("Nothing matches these filters")).toBeVisible();
  await page.getByRole("button", { name: "Clear filters" }).click();
  await expect(page.getByText(new RegExp(`^${total} of ${total} shown`))).toBeVisible();
});
