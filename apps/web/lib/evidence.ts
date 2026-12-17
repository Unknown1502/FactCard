import type { Evidence } from "./api";

export function filterEvidence(items: Evidence[], f: { category: string; label: string; review: string; q: string; showQuarantined: boolean }, sort: string): Evidence[] {
  const q = f.q.trim().toLowerCase();
  const out = items.filter((e) =>
    (f.showQuarantined || e.validation_status === "VALID") && (!f.category || e.claim_category === f.category) &&
    (!f.label || (e.audited_label ?? e.epistemic_status) === f.label) && (!f.review || e.review_status === f.review) &&
    (!q || e.claim_text.toLowerCase().includes(q) || (e.quote ?? "").toLowerCase().includes(q)));
  const key = (e: Evidence) => sort === "category" ? e.claim_category : sort === "label" ? (e.audited_label ?? e.epistemic_status) : sort === "source" ? (e.source?.page_title ?? "") : e.ref.padStart(6, "0");
  return [...out].sort((a, b) => key(a).localeCompare(key(b), undefined, { numeric: true }));
}
