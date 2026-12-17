import { expect, test } from "@playwright/test";
import { readFileSync } from "node:fs";
import { approveViaApi, seed } from "./helpers";

test("export buttons are disabled until approval and explain why", async ({ page, request }) => {
  const id = await seed(request, "conflict");
  await page.goto(`/runs/${id}/battlecard`);
  for (const name of ["Export Markdown", "Export PDF", "Export JSON"]) await expect(page.getByRole("button", { name })).toBeDisabled();
  await expect(page.getByText("Export is locked.")).toBeVisible();
});

test("an approved battlecard downloads as Markdown, PDF and JSON with provenance intact", async ({ page, request }) => {
  const id = await seed(request, "conflict");
  await approveViaApi(request, id);
  await page.goto(`/runs/${id}/battlecard`);
  await expect(page.getByText("Export is locked.")).toHaveCount(0);

  const download = async (name: string) => {
    const [d] = await Promise.all([page.waitForEvent("download"), page.getByRole("link", { name }).click()]);
    return { name: d.suggestedFilename(), data: readFileSync((await d.path())!) };
  };

  const md = await download("Export Markdown");
  expect(md.name).toMatch(/\.md$/);
  const text = md.data.toString("utf-8");
  expect(text).toContain("Quickly");
  expect(text).toContain("Pro plan: $29 per user per month, billed annually.");     // verified quotation
  expect(text).toContain("https://acme.test/pricing");                               // source URL
  expect(text).toMatch(/not verified against sources/i);                             // summary is labelled as unverified analysis
  expect(text).not.toContain("Free onboarding is included");                         // quarantined fabrication never reaches an export
  expect(text).not.toContain("Ghost source claim");

  const pdf = await download("Export PDF");
  expect(pdf.name).toMatch(/\.pdf$/);
  expect(pdf.data.subarray(0, 5).toString("latin1")).toBe("%PDF-");
  expect(pdf.data.length).toBeGreaterThan(1500);

  const js = await download("Export JSON");
  expect(js.name).toMatch(/\.json$/);
  const doc = JSON.parse(js.data.toString("utf-8"));
  expect(JSON.stringify(doc)).toContain("Pro plan costs $29 per user per month billed annually");
  expect(JSON.stringify(doc)).not.toContain("Ghost source claim");
});
