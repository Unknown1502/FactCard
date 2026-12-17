import { expect, test } from "@playwright/test";
import { acceptCited, approveViaApi, APPROVE_BODY, confirmAll, exportStatus, seed } from "./helpers";

const V = "/api/v1/research-runs";

test("unaccepted claims cannot be approved: the interface relays the server's refusal and export stays locked", async ({ page, request }) => {
  const id = await seed(request, "conflict");
  // the backend refuses on its own, whatever the UI does
  const direct = await request.post(`${V}/${id}/approve`, { data: APPROVE_BODY });
  expect(direct.status()).toBe(409);
  expect((await direct.json()).error.code).toBe("CLAIMS_NOT_REVIEWED");
  expect(await exportStatus(request, id)).toBe(403);

  await page.goto(`/runs/${id}/decision`);
  const approve = page.getByRole("button", { name: "Approve battlecard" });
  await expect(approve).toBeDisabled();
  await confirmAll(page);
  await expect(approve).toBeEnabled();
  await approve.click();
  await expect(page.getByRole("alert").filter({ hasText: "Not approved" })).toContainText("have not been accepted");
  await expect(page.getByText("Export locked until you approve")).toBeVisible();
  expect(await exportStatus(request, id)).toBe(403);
});

test("accepting the cited claims lets the founder approve; approval unlocks export", async ({ page, request }) => {
  const id = await seed(request, "conflict");
  await page.goto(`/runs/${id}/decision`);
  await page.getByRole("button", { name: "Accept all cited claims" }).click();
  await expect(page.getByText(/(\d+) of \1 cited claims accepted by you/)).toBeVisible();
  await confirmAll(page);
  await page.getByRole("button", { name: "Approve battlecard" }).click();
  await expect(page.getByText("Approved for revision 1")).toBeVisible();
  await expect(page.getByText("Export unlocked (revision 1)")).toBeVisible();
  expect(await exportStatus(request, id)).toBe(200);
});

test("a new revision withdraws the earlier approval; only the current approved revision exports", async ({ page, request }) => {
  const id = await seed(request, "conflict");
  await approveViaApi(request, id);
  expect(await exportStatus(request, id)).toBe(200);

  await page.goto(`/runs/${id}/decision`);
  await expect(page.getByText("Approved for revision 1")).toBeVisible();
  await page.getByLabel("What is wrong or missing in this interpretation?").fill("Our customers care about EU data residency.");
  await page.getByRole("button", { name: "Re-analyse with my context" }).click();

  await expect(page.getByText("Revised (revision 2)")).toBeVisible({ timeout: 60_000 });
  await expect(page.getByText("Export locked until you approve")).toBeVisible();
  expect(await exportStatus(request, id)).toBe(403);                           // revision 1's approval no longer unlocks anything
  const history = await (await request.get(`${V}/${id}/history`)).json();
  const rev1 = history.approvals.find((a: { revision: number }) => a.revision === 1);
  expect(rev1.valid).toBe(false);
  expect(rev1.invalidated_reason).toBeTruthy();

  // revision 2 needs its own approval record (the founder's confirmations are required again). Claim acceptances carry over,
  // and the server still checks that every claim revision 2 cites is accepted at the moment of approval.
  await acceptCited(request, id);
  expect((await request.post(`${V}/${id}/approve`, { data: { ...APPROVE_BODY, reviewed_positioning: false } })).status()).toBe(409);
  expect((await request.post(`${V}/${id}/approve`, { data: APPROVE_BODY })).status()).toBe(200);
  expect(await exportStatus(request, id)).toBe(200);
  const after = await (await request.get(`${V}/${id}/history`)).json();
  const valid = after.approvals.filter((a: { valid: boolean }) => a.valid);
  expect(valid).toHaveLength(1);
  expect(valid[0].revision).toBe(2);
  const exported = await (await request.get(`${V}/${id}/export?format=json`)).json();
  expect(JSON.stringify(exported)).toContain("EU data residency");               // the exported content is revision 2, not revision 1
});

test("changing a review decision after approval withdraws it", async ({ request }) => {
  const id = await seed(request, "conflict");
  await approveViaApi(request, id);
  const claims = (await (await request.get(`${V}/${id}/evidence`)).json()).items as { id: string; review_status: string }[];
  const accepted = claims.find((c) => c.review_status === "ACCEPTED")!;
  expect((await request.patch(`${V}/${id}/claims/${accepted.id}/review`, { data: { review_status: "EXCLUDED" } })).status()).toBe(200);
  expect(await exportStatus(request, id)).toBe(403);
});
