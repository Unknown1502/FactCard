import { expect, test } from "@playwright/test";
import { seed } from "./helpers";

test("a verified conflict shows both quotations; an invented conflict is quarantined", async ({ page, request }) => {
  const id = await seed(request, "conflict");
  await page.goto(`/runs/${id}/conflicts`);
  await expect(page.getByRole("heading", { name: "Conflicting evidence (1)" })).toBeVisible();
  const conflict = page.getByRole("article").filter({ hasText: "Project limits" });
  await expect(conflict.locator("blockquote")).toHaveCount(2);
  await expect(conflict).toContainText("Unlimited projects on every plan.");
  await expect(conflict).toContainText("Projects are limited to 10 per workspace on the Pro plan.");
  await expect(conflict).toContainText("Still unknown");
  // the auditor cited claims that do not exist: it is reported as quarantined, not shown as a conflict
  await expect(page.getByText("1 proposed conflict(s) were quarantined")).toBeVisible();
  await expect(page.getByRole("article").filter({ hasText: "Ghost conflict" })).toHaveCount(0);
});

test("no verified conflicts is stated plainly and nothing is invented", async ({ page, request }) => {
  const id = await seed(request, "calm");
  await page.goto(`/runs/${id}/conflicts`);
  await expect(page.getByRole("heading", { name: "Conflicting evidence (0)" })).toBeVisible();
  await expect(page.getByText("No verified conflicts found")).toBeVisible();
  await expect(page.getByText(/does not prove the sources agree/)).toBeVisible();
  await expect(page.getByRole("article").filter({ has: page.locator("h3", { hasText: "Project limits" }) })).toHaveCount(0);
});

test("insufficient evidence is a separate, distinguishable state from 'no conflict'", async ({ page, request }) => {
  const id = await seed(request, "calm");
  await page.goto(`/runs/${id}/conflicts`);
  const section = page.getByRole("region", { name: /Insufficient evidence \(1\)/ }).or(page.locator("section[aria-labelledby='ins']"));
  await expect(section).toContainText("Enterprise price is not published");
  await expect(section.getByText("Insufficient evidence").first()).toBeVisible();
  await expect(section).toContainText("A missing or undisclosed price is not zero");
  // that claim must not also appear as a conflict
  await expect(page.getByRole("heading", { name: "Conflicting evidence (0)" })).toBeVisible();
});
