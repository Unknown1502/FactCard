# AI disclosure

## Runtime AI (what runs when someone uses FactCard)
| Item | Value |
|---|---|
| Policy | **Local open-weight model only, via Ollama.** No OpenAI, Anthropic, Google, paid Groq or other paid/hosted inference at runtime. `/api/v1/runtime` reports `hosted_inference_used: false`; `tests/test_llm.py` scans the application code for hosted-provider hosts. |
| Model | Qwen2.5-7B-Instruct, Ollama tag `qwen2.5:7b-instruct` (configurable with `OLLAMA_MODEL`) |
| Runtime reported | 7.6B parameters, `qwen2` architecture, Q4_K_M quantisation, 32 768-token native context |
| Model digest (as pulled on the build machine) | `845dbda0ea48…` (full digest is read from Ollama and shown by `/runtime`) |
| Ollama version | 0.40.22 |
| License | Apache License 2.0 (as reported by `ollama show`) |
| Configuration | temperature 0, seed 7, `num_ctx` 8192, `num_predict` 2500, JSON-schema constrained output, streaming, one bounded repair attempt per call, up to 3 retries with exponential backoff (15 s, 30 s, 60 s; capped at 120 s) for transient runtime/out-of-memory errors, at most one model call in flight per process |
| Hardware used for the measurements below | CPU only (no GPU), ~19.7 GB RAM |
| Prompt version | `2026-12-14.1` (`app/agents/prompts.py`) |

## Agent roles
| Agent | Job | Output is checked by |
|---|---|---|
| 1. Claim & Fine-Print Extractor | Proposes claims with an exact quote and an evidence label from source chunks | `validation/claims.py`: source exists, quote exists verbatim in stored text, chunk/offsets re-derived, classification only downgraded |
| 2. Contradiction & Uncertainty Auditor | Proposes conflicts, conditions, gaps, hypothesis verdicts and label changes | `validation/audit.py`: ≥ 2 distinct valid claims of one competitor per conflict; cannot upgrade to SOURCE_STATED; unsupported verdicts downgraded |
| 3. Battlecard Synthesizer | Drafts the battlecard from validated claims and the audit | `validation/battlecard.py`: factual items need valid claim ids; unsupported figures and our-side claims without founder facts are quarantined |

A model never verifies its own citations. Model output never triggers an action.

## Calls per run
One research run makes: **N** claim-extraction calls (one per batch of up to ~5 500 characters of selected source text, up to ~30 000 characters per run), **1** auditor call and **1** synthesizer call, plus at most one repair call per agent call that returns invalid JSON. A challenge adds **2** calls (auditor + synthesizer).

## Measured usage (one real run)

> **Public release note.** This repository ships only **synthetic** fixtures (`fixtures/synthetic-acme`: invented pages and scripted responses). The real Plausible Analytics snapshot and the two real recordings behind the measurements in this document were made on the development machine and are **not distributed here**, because the right to redistribute that page text could not be established. The figures are real measurements, but the files behind them are not in a clone, so those particular runs cannot be reproduced from it. See [FIXTURES.md](FIXTURES.md).

**Run 1 (2026-12-14, partial).** Snapshot run `plausible-analytics` (5 captured Plausible pages, 29 chunks) executed on the build machine on 2026-12-14. Token counts are the values **reported by Ollama** (`prompt_eval_count`, `eval_count`); nothing is estimated.

| Call | Status | Prompt tokens | Completion tokens | Duration |
|---|---|---|---|---|
| Extractor batch 1/6 | failed at model load (out of memory; process was competing with a frontend build) | – | – | – |
| Extractor batch 2/6 | failed at model load (same cause) | – | – | – |
| Extractor batch 3/6 | success | 1 705 | 764 | 330.7 s |
| Extractor batch 4/6 | success | 1 709 | 1 166 | 405.9 s |
| Extractor batch 5/6 | success | 1 892 | 1 510 | 504.7 s |
| Extractor batch 6/6 | success | 1 791 | 1 513 | 493.9 s |
| Auditor | success | 3 741 | 1 073 | 552.5 s |
| Synthesizer | success | 3 766 | 420 | 309.8 s |
| **Total (6 successful calls)** | | **14 604** | **6 446** | **2 597.6 s** (run wall-clock 2 618 s) |

Throughput on this CPU was about 2.5 completion tokens per second.

**Correction to earlier wording.** This document and `BUILD_STATUS.md` previously said the run "analysed 21 of 29 chunks". That was wrong. 21 is the number of chunks the per-run character budget (30 000) *selected*; 8 were left out by that budget, and then 2 of the 6 extraction batches failed at model load, so **fewer than 21 chunks were actually analysed** (the exact figure was not stored by that older version, and the stage text it printed overstated coverage). Newer runs compute and store real coverage (`research_runs.coverage_json`: chunks total / analysed OK / failed / skipped by budget, failed batches, retries) and mark any run that did not analyse everything as **PARTIAL**. The persisted outputs of this run were extracted unchanged into a replay fixture (`fixtures/plausible-analytics/replays/original-2026-12-14-partial.json`, see [REPLAY_MODE.md](REPLAY_MODE.md)), which classifies the original run as PARTIAL. After this run the client gained the retry/backoff and single-flight gate described above, covered by `tests/test_llm.py`.

Result of that run: 33 claims proposed — 28 with verified quotes, 5 quarantined (4 `INVALID_SOURCE`, 1 `INVALID_QUOTE`); 15 of the 28 verified claims ended as `INSUFFICIENT_EVIDENCE` (by the agent's own label or by the deterministic downgrade of price claims whose quote states no amount); 7 auditor items were rejected by validation (the reasons shown were mostly "an auditor cannot upgrade a claim to SOURCE_STATED"); 2 battlecard items were quarantined.

Observed model-quality problems in that run (why human review is mandatory): the executive summary credited Plausible's "free trial and self-hosting" to the founder's fictional product, and one statement generalised a limitation of Plausible's self-hosted Community Edition ("SSO … not available") to the whole product. Both are semantic errors that deterministic validators cannot catch; the UI labels the summary as unverified and the founder reviews each cited claim.

## Measured usage (full 29-chunk run, 2026-12-16)
A second real run, recorded with `scripts/record_replay.py` (all 29 chunks selected, `analysis_max_chars_per_run = 100000`), on the same CPU-only machine with no other heavy program running. Token counts are the values **reported by Ollama**. It finished with status `REVIEW_REQUIRED`, **coverage COMPLETE** (29 of 29 chunks analysed, 8 of 8 batches succeeded, **0 retries needed**, 0 failed calls). It is stored as `fixtures/plausible-analytics/replays/full-2026-12-16.json` with prompts.

| Call | Status | Prompt tokens | Completion tokens | Duration |
|---|---|---|---|---|
| Extractor batch 1/8 | success | 2 034 | 1 703 | 782.4 s |
| Extractor batch 2/8 | success | 1 732 | 936 | 375.7 s |
| Extractor batch 3/8 | success | 1 980 | 588 | 279.8 s |
| Extractor batch 4/8 | success | 2 009 | 1 172 | 472.5 s |
| Extractor batch 5/8 | success | 1 671 | 1 290 | 434.0 s |
| Extractor batch 6/8 | success | 1 722 | 637 | 263.9 s |
| Extractor batch 7/8 | success | 1 797 | 1 890 | 929.6 s |
| Extractor batch 8/8 | success | 1 898 | 1 393 | 669.5 s |
| Auditor | success | 7 313 | 1 033 | 1 328.6 s |
| Synthesizer | success | 7 331 | 525 | 850.2 s |
| **Total (10 calls)** | | **29 487** | **11 167** | **6 386.2 s** (run wall-clock 6 389 s, about 106 min) |

Completion throughput over the whole run was about 1.75 tokens per second.

Outcome: 57 claims proposed, **50 with verified quotations**, 7 quarantined (3 `INVALID_QUOTE`, 4 `INVALID_SOURCE`); 0 conflicts; 0 auditor items rejected; the battlecard kept 2 items and quarantined 3 (all three "no valid supporting claim").

What this run shows about model quality (observed, not tuned away): the 7B model labelled **34 of the 50 verified claims as `PRICE`** although most are ordinary product or billing statements with no amount in the quote (for example a tagline, or how plan tiers are counted). The deterministic rule "a PRICE claim whose quote states no amount is `INSUFFICIENT_EVIDENCE`" then downgraded all 34. The quotations themselves are real; the labels are conservative and noisy, not fabricated. The resulting battlecard is thin (2 kept items), which is the intended failure direction (say little rather than invent). Improving category assignment is future work; the validator was deliberately not loosened. The executive summary of this run did not misattribute features to the competitor, but it is still unverified analysis text and is labelled so.

## Replayed model output
A project can run in `REPLAY` inference mode: the model output is read from a versioned recording and no model runs. Replayed calls are stored with `replayed = true`, show the **original** recorded token counts and durations (never new or estimated ones), and are labelled "Replayed recording" in the UI and "REPLAYED from recorded model calls" in exports. Details: [REPLAY_MODE.md](REPLAY_MODE.md).

## Development-time AI assistance
This repository was built with Claude Code (Anthropic) acting as a coding agent under human direction: it wrote the application code, tests and documentation. The project was also planned from a pre-existing starter kit: a specification (product brief, architecture, data model, agent contracts, UI spec) and ten staged prompts for a coding agent. It contains no application code and is not distributed in this repository (see [REPOSITORY_AUDIT.md](REPOSITORY_AUDIT.md)). That is development tooling only; **no hosted model is called by the shipped product.** All behaviour described in these docs was verified by running the tests and the application, and the limits above are as observed.

## What is not claimed
No exact token counts exist for runs that were not measured. Any token figure shown by the product comes from the runtime; when the runtime does not report one, the product shows "not reported".
