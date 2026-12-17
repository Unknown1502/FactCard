# Human judgment by design

FactCard prepares evidence and structured options. The founder decides. This is enforced by the backend, not only by the UI.

## What the agents do
- Fetch founder-supplied **public** competitor URLs (or use pasted/uploaded text, or a captured snapshot).
- Extract claims with an exact supporting quotation (Agent 1).
- Flag conflicts, gaps and stale sources, and test the founder's positioning hypothesis against evidence (Agent 2).
- Draft a battlecard in which every competitor fact cites evidence (Agent 3).
- Deterministic Python then verifies every citation; anything it cannot verify is quarantined and shown as such.

## What the human decides
| Decision | Where | What the server enforces |
|---|---|---|
| Is this claim acceptable, wrong, duplicated or irrelevant? | Evidence explorer / Decision room: **Accept**, **Exclude**, **Duplicate** | Only `ACCEPTED` claims may support an approved battlecard. Quarantined claims cannot be accepted (409 `CLAIM_QUARANTINED`). |
| Is the analysis missing context only the founder has? | **Challenge**: free text or about one claim | Creates revision N+1 (Agents 2 and 3 re-run); the original revision is kept and can be compared. |
| Can *our* product back the differentiation we want to claim? | Battlecard "Where we win" | Our-side items must carry a verbatim `founder_fact` taken from the founder's own input; otherwise they are moved to "ideas needing founder evidence". |
| Is the remaining uncertainty acceptable? | Approval checklist (three confirmations) | `POST /approve` is refused unless all three are confirmed (409 `REVIEW_CHECKLIST_INCOMPLETE`). |
| Approve, revise or reject | Decision room | Approval is bound to **one revision and one content hash**. |
| Accept an analysis that did not cover all the evidence? | Decision room: extra confirmation shown only when coverage is PARTIAL | `POST /approve` is refused (409 `PARTIAL_COVERAGE_NOT_ACKNOWLEDGED`) unless `acknowledge_partial_coverage` is true. The acknowledgement is recorded in the approval audit event (`partial_coverage_acknowledged`); the coverage figures themselves stay on the run. |

Replayed model output goes through exactly the same checkpoints: replay changes where the model's words come from, not who decides.

## What invalidates an approval
- A new challenge or revision.
- Changing any claim's review status after approval (the run drops back to `REVIEW_REQUIRED`).
- Excluding claims (the analysis becomes stale; re-analysis is required, then re-approval).
- Any change to the stored battlecard content (hash mismatch → export refused).

## Why the human stays in charge
Public pages can be stale, partial, regional or ambiguous, and a small local model can misread them. The founder knows their
buyers and their own product. The system therefore never publishes, emails, messages prospects, or changes strategy by itself;
export is a file returned to the founder, and only after approval.

## Audit trail
Every state change, review decision, challenge, approval, rejection and export is written to `audit_events` with a timestamp;
original and revised battlecards are both stored. The history is available at `GET /research-runs/{id}/history` and on the decision-room page.
