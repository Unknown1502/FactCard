import { expect, test } from "@playwright/test";
import { seed } from "./helpers";

test("dashboard lists real projects, shows the overview and starts research from the form", async ({ page, request }) => {
  const id = await seed(request, "conflict");
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Know what competitors actually offer");
  await expect(page.getByRole("link", { name: "New competitor audit" })).toBeVisible();
  const overview = page.getByRole("list", { name: "Research overview" }).or(page.locator("dl[aria-label='Research overview']"));
  await expect(overview).toContainText("Awaiting your review");
  const row = page.locator(`a[href="/runs/${id}"]`);
  await expect(row).toContainText("Quickly");
  await expect(row).toContainText("vs Acme");
  await expect(row).toContainText("Your review needed");

  // create a second project through the real form (live research mode, mocked public web)
  await page.getByRole("link", { name: "New competitor audit" }).click();
  await page.getByLabel("Product name").fill("Quickly");
  await page.getByLabel("What it does").fill("Quickly sets up in under ten minutes for small accounting teams.");
  await page.getByLabel("Ideal customer").fill("Accounting firms with 5-30 employees");
  await page.getByLabel("Positioning hypothesis to test").fill("We are easier to deploy than Acme and cheaper per seat.");
  await page.getByLabel("Public page URL").fill("https://calm.test/pricing");
  await page.getByLabel("Public page URL").blur();
  await page.getByRole("button", { name: "Start research" }).click();
  await expect(page).toHaveURL(/\/runs\/[0-9a-f-]+$/);
  await expect(page.getByText("Analysis finished. Your review is needed.")).toBeVisible({ timeout: 60_000 });
  await expect(page.getByText("Live local model")).toBeVisible();
});

test("an empty account shows guidance instead of a blank table", async ({ page }) => {
  // The one place the API is stubbed: an empty list cannot be produced on a shared database without deleting data.
  await page.route("**/api/v1/research-runs", (r) => r.request().method() === "GET"
    ? r.fulfill({ json: { items: [], metrics: { total: 0, awaiting_review: 0, approved: 0, failed: 0, in_progress: 0 } } }) : r.continue());
  await page.goto("/");
  await expect(page.getByText("No research yet")).toBeVisible();
  await expect(page.getByRole("link", { name: "Start your first audit" })).toBeVisible();
});

test("the new-research form reports invalid input without calling the server", async ({ page }) => {
  await page.goto("/new");
  await page.getByRole("button", { name: "Start research" }).click();
  await expect(page.getByText("Enter your product name.")).toBeVisible();
  await expect(page.getByText("Add at least one competitor page URL.")).toBeVisible();
  await page.getByLabel("Public page URL").fill("http://169.254.169.254/latest/meta-data");
  await page.getByLabel("Public page URL").blur();
  await expect(page.getByText(/non-public|private|not allowed|blocked/i).first()).toBeVisible();
});
