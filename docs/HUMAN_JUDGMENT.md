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

## Exact scope of a challenge
A challenge (`POST /research-runs/{id}/challenges`) is allowed once an analysis exists and the run is `REVIEW_REQUIRED`, `APPROVED`, `REJECTED`, or `FAILED` with a battlecard already produced. It takes free text (up to 4,000 characters), optionally tied to one claim, of one of five kinds: `CHALLENGE_INTERPRETATION`, `CONTEXT_MISMATCH`, `FOUNDER_CONTEXT`, `NATURAL_LANGUAGE`, `APPLY_REVIEW`.

**What it does.**
- Invalidates any existing approval and records a `CHALLENGE_SUBMITTED` audit event with the original revision and its content hash.
- If it names a claim: `CHALLENGE_INTERPRETATION` marks that claim `CHALLENGED`; `CONTEXT_MISMATCH` marks it `CONTEXT_MISMATCH` and, unless the claim was already excluded, flags the analysis as stale.
- Creates revision N+1 by re-running **Agent 2 (Auditor) and Agent 3 (Synthesizer)** with the challenge passed as trusted founder context. The earlier revision is kept and can be compared.
- The new revision must be reviewed and approved again.

**What it does not do.**
- It does **not** fetch new pages, re-run source collection or content extraction, or re-run Agent 1: claims and evidence are reused from the earlier revision (the stages are recorded as "Reused from revision N").
- It cannot establish a fact about a competitor. The prompts say so, and the battlecard validator still requires every competitor-side factual item to cite a verified claim. Challenge text is the founder's own words, so it can be quoted as a `founder_fact` for an *our-side* item.
- It does not run without a model. A `LIVE` project needs Ollama reachable with the model available; a `REPLAY` project is refused with `409 REPLAY_HAS_NO_RESPONSE_FOR_CHALLENGE` unless its recording contains that revision's calls (the bundled synthetic recordings do not).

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
