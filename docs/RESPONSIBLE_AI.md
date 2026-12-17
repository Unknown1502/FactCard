# Responsible AI

## Equal Access AI
FactCard runs **only local open-weight models through Ollama**. Default: Qwen2.5-7B-Instruct (`qwen2.5:7b-instruct`), configurable via
`OLLAMA_MODEL`. There is no OpenAI, Anthropic, Google, paid-Groq or other paid inference at runtime, no API key to buy, and a test
(`tests/test_llm.py`) fails the build if hosted-provider endpoints appear in the application code. See [AI_DISCLOSURE.md](AI_DISCLOSURE.md).

## Risks and mitigations
| Risk | Mitigation in the product |
|---|---|
| Fabricated or altered quotations | The model's quote is only a *pointer*. Python locates it in the stored source text (Unicode/whitespace normalisation, no fuzzy matching, ≥ 12 chars) and stores the *source's* characters. Not found → `INVALID_QUOTE`, quarantined, never repaired. |
| Invented sources | Source aliases are mapped back by Python; unknown aliases → `INVALID_SOURCE`. |
| Pricing stated without a price | A `PRICE` claim whose quote has no amount ("contact sales") is downgraded to `INSUFFICIENT_EVIDENCE`. Figures in a claim that are not in its quote downgrade it to `INFERENCE`. |
| Stale evidence | Pages with a publication date older than 540 days are labelled `OUTDATED_SOURCE`. Missing dates are shown as "date unknown", never guessed. |
| Prompt injection from web pages | Page text is wrapped as untrusted data, flagged when it contains instruction-like phrases (flag shown to the founder, text not removed), and model output cannot trigger any action: it only fills a schema that Python validates. |
| Overconfident recommendations | Three labelled layers: *evidence* (verified quote), *inference*, *recommendation*. "Where we win" needs founder-supplied facts. |
| Hidden uncertainty | Labels use shape and colour; conflicts, gaps and "do not claim" items have their own sections; every revision keeps its validation report. |
| Unsafe fetching (SSRF) | See [ARCHITECTURE.md](ARCHITECTURE.md#trust-boundaries). |
| Misleading time-saved numbers | See [TIME_SAVED_REPORT.md](TIME_SAVED_REPORT.md): no baseline, no saving. |
| Replay mistaken for live | Snapshot sources carry `origin = SNAPSHOT`, the capture date, and the label "Captured snapshot (not a live fetch)" everywhere they appear, including exports. Replayed model output is a **separate** setting (`inference_mode = REPLAY`): the header says "Replayed recording", exports say "REPLAYED from recorded model calls", and the time report says `REPLAY_NOT_MEASURED` instead of inventing a saving. Replay is only ever chosen explicitly and never replaces a failed live call. |
| Partial analysis presented as complete | Every run stores real coverage. If any chunk was not analysed (failed model call, memory pressure, analysis budget) the run is **PARTIAL**: shown as "Analysis: Partial" in the header, progress page, dashboard and exports, and approval needs an explicit acknowledgement (`409 PARTIAL_COVERAGE_NOT_ACKNOWLEDGED`). Failed chunks are never dropped silently, and a partial run is never marked complete. |
| Transient model failures | Out-of-memory and runtime errors are classified (`RESOURCE_EXHAUSTED`), retried with exponential backoff (bounded to 3 retries), shown as "Retrying" while it happens, and recorded per call (`agent_runs.retries`). After the last retry the failure stands and the chunk is reported as failed. |

## Data handling
Competitor pages and founder inputs stay on the machine (SQLite file + local Ollama). The only outbound traffic is the GET requests
for the public URLs the founder entered (robots.txt honoured, identified by a `FactCardBot` user agent).

## Known limitations
- A 7B model on CPU can miss claims or mislabel nuance. Deterministic validators catch fabricated citations, not every misreading — hence the human review.
- JavaScript-rendered pages may extract poorly; paste or upload text instead (labelled `MANUAL_PASTE`/`UPLOAD`).
- Only English pages are tested.
- A challenge re-runs Agents 2 and 3 on existing claims; it does not collect new sources or re-extract claims, and it needs a live model.
- Single user, no authentication: run it on localhost only.

## Bias
**No bias evaluation was run**, and none is claimed. These are the known sources of bias, listed so a reader can weigh the output:

| Source | How it can distort the result | What the product does about it |
|---|---|---|
| Vendor self-description | Competitor pricing, product and docs pages are the vendor's own marketing, so claims lean favourable to the vendor and can be stale or region-specific. | Evidence is labelled by grade; stale sources are flagged `OUTDATED_SOURCE`; missing dates show "date unknown"; conflicts stay visible. |
| Source selection | The founder chooses the URLs and scope. A page that was not entered is absent from the analysis. | Coverage is recorded; unanalysed chunks make the run `PARTIAL`, shown everywhere and needing explicit acknowledgement. |
| Language | Only English pages were tested. Other languages may extract and be judged worse. | Not mitigated. |
| Model | A 7B model carries its own biases and skews. Observed: on one complete run it labelled 34 of 50 verified claims `PRICE` although most stated no amount; on another it credited a competitor's features to the founder's product. | Deterministic downgrades; `founder_fact` rule; unverified-summary labelling; claim-by-claim human acceptance. |
| Founder framing | The positioning hypothesis can pull the analysis toward the answer the founder wants. | The Auditor tests the hypothesis against evidence and can report it as not supported; the founder's challenges count as context, never as evidence about the competitor. |

These measures reduce bias exposure; they do not remove it, which is why approval is a human decision.

## Failure cases observed
- Fabricated or unlocatable quotations and non-existent sources were produced by the model and quarantined: 5 claims in the first real run and 7 in the second (see [AI_DISCLOSURE.md](AI_DISCLOSURE.md)).
- Two of six extraction batches failed at model load (out of memory) in the first real run; it was marked `PARTIAL`. Retry and backoff were added afterwards; the retry path has not been seen rescuing a real memory failure.
- Semantic errors that validators cannot catch (misattribution, over-generalising a limitation) were observed in the first real run.
- Pages that need JavaScript can extract little or nothing, or only boilerplate.
