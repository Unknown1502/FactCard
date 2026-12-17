import { expect, type APIRequestContext, type Page } from "@playwright/test";

export const FOUNDER = {
  product_name: "Quickly", product_description: "Quickly sets up in under ten minutes for small accounting teams.",
  target_customer: "Accounting firms with 5-30 employees", positioning_hypothesis: "We are easier to deploy than Acme and cheaper per seat.",
};
export const SCENARIOS = {
  // pricing + docs pages that disagree about project limits -> one verified conflict
  conflict: [{ name: "Acme", sources: [{ url: "https://acme.test/pricing", source_type: "PRICING" }, { url: "https://acme.test/docs/limits", source_type: "DOCS" }] }],
  // a single page with no contradiction and an undisclosed price -> no verified conflict, one insufficient-evidence claim
  calm: [{ name: "Calm", sources: [{ url: "https://calm.test/pricing", source_type: "PRICING" }] }],
};
export const APPROVE_BODY = { approval_note: "e2e", reviewed_key_claims: true, reviewed_uncertainty: true, reviewed_positioning: true, approver_label: "E2E founder" };
const V = "/api/v1/research-runs";

/** Create and run a project through the real API (via the frontend proxy). The fake model + mocked web are server-side. */
export async function seed(request: APIRequestContext, scenario: keyof typeof SCENARIOS = "conflict"): Promise<string> {
  const created = await request.post(V, { data: { ...FOUNDER, competitors: SCENARIOS[scenario] } });
  expect(created.status()).toBe(201);
  const { research_run_id: id } = await created.json();
  expect((await request.post(`${V}/${id}/execute`)).status()).toBe(202);
  await expect.poll(async () => (await (await request.get(`${V}/${id}`)).json()).status, { timeout: 60_000 }).toBe("REVIEW_REQUIRED");
  return id;
}

export async function citedClaimIds(request: APIRequestContext, id: string): Promise<string[]> {
  const card = (await (await request.get(`${V}/${id}/battlecard`)).json()).content as Record<string, unknown>;
  const ids = new Set<string>();
  for (const v of Object.values(card)) if (Array.isArray(v)) for (const it of v) if (it && typeof it === "object" && "claim_ids" in it) (it as { claim_ids: string[] }).claim_ids.forEach((c) => ids.add(c));
  return [...ids];
}

export async function acceptCited(request: APIRequestContext, id: string) {
  for (const cid of await citedClaimIds(request, id)) expect((await request.patch(`${V}/${id}/claims/${cid}/review`, { data: { review_status: "ACCEPTED" } })).status()).toBe(200);
}

export async function approveViaApi(request: APIRequestContext, id: string) {
  await acceptCited(request, id);
  expect((await request.post(`${V}/${id}/approve`, { data: APPROVE_BODY })).status()).toBe(200);
}

export const exportStatus = async (request: APIRequestContext, id: string, fmt = "json") => (await request.get(`${V}/${id}/export?format=${fmt}`)).status();

/** Ticks the three standard review confirmations (never the partial-coverage acknowledgement, which is a separate decision). */
export async function confirmAll(page: Page) {
  const boxes = page.getByRole("group", { name: "Review confirmations" }).getByRole("checkbox");
  await expect(boxes.first()).toBeVisible();
  for (let i = 0; i < 3; i++) await boxes.nth(i).check();
}
