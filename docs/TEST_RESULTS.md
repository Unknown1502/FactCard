# Test results

Every number below comes from a command that was run on the development machine (Windows 11 Home, CPU only, ~19.7 GB RAM, Python 3.11.1, Node 26, Chromium headless shell 160.0.8195.19 via Playwright 1.66) on 2026-12-15/16, and re-run on 2026-12-17 after the fixtures were replaced with synthetic ones (the figures below are from that re-run, except the live-inference section, which is from 2026-12-16). Nothing is estimated. Commands to reproduce are in [TESTING.md](TESTING.md).

## Evidence level used in this document

| Label | Meaning |
|---|---|
| **Verified** | Automated check run and passing, against the real code path |
| **Tested with snapshots** | Run on a captured snapshot. In this repository the snapshot is synthetic (`fixtures/synthetic-acme`: invented pages); model output is either fake or a replayed synthetic recording |
| **Tested with live inference** | Run with the real local model (Ollama + Qwen2.5-7B-Instruct) |
| **Implemented, not tested** | Written, but not exercised here |
| **Blocked by environment** | Could not be run on this machine; reason given |

## Summary

| Area | Result | Level |
|---|---|---|
| Backend `pytest` | **149 passed** (2 warnings: Starlette/httpx deprecation) | Verified (fake model + mocked web, replayed recordings) |
| Frontend `vitest` | **29 passed** in 6 files | Verified |
| `tsc --noEmit` (app, unit tests and e2e specs) | clean | Verified |
| `next build` | succeeds (routes listed in the build output; app + API proxy) | Verified |
| Browser tests (Playwright, Chromium) | **23 passed**, 0 failed, 0 flaky. An earlier 16-test version also passed 2 consecutive repeats (32/32) | Verified (fake model + mocked web, replay fixtures) |
| Replay of the complete synthetic recording | passes, including SHA-256 verification of all 7 recorded prompts; the committed fixtures equal a fresh build by the generator | Verified (scripted responses, not a model) |
| Replay of the real 29-chunk live recording | passed on 2026-12-16 with all 10 prompt hashes matching. **That file is private and not distributed**, so this is not reproducible from a clone | Tested with live inference (local only) |
| Full live inference, all 29 chunks | **Finished**: COMPLETE coverage, 10 calls, 0 retries, 6 389 s wall-clock | Tested with live inference |
| Transient-error retry path under real memory pressure | **Not exercised live** (the successful run needed 0 retries); unit-tested with simulated failures only | Implemented, unit-tested |
| Docker image build / container start | not run | **Blocked by environment** (see [DOCKER_DEPLOYMENT.md](DOCKER_DEPLOYMENT.md)) |
| `docker compose config` | valid (default and `bundled-ollama` profile) | Verified (static) |
| Git | sanitized root commit prepared for public release; see [RELEASE_AUDIT.md](RELEASE_AUDIT.md) section 6 for the scan results and the push outcome | see RELEASE_AUDIT |

## Backend (149 tests)

| File | Focus |
|---|---|
| `test_replay.py` (24) | fixture integrity and tamper detection; schema-incompatible and malformed fixtures; founder/snapshot mismatch; strict order, missing and unexpected calls; recorded failure replay; recording round trip with prompt-mismatch detection; recorded prompts enforced; **full pipeline replay with the live model and fetcher replaced by objects that raise if touched**; determinism; partial-coverage acknowledgement; export labelling incl. the synthetic notice; `REPLAY_NOT_MEASURED`; challenge refusal; no invented tokens or timings; **committed synthetic fixtures equal a fresh generator build**. All run against `fixtures/synthetic-acme`; none is skipped |
| `test_llm.py` | streaming, token reporting, repair, `RESOURCE_EXHAUSTED` classification, exponential backoff `[15, 30, 60]`, backoff cap, `on_retry` events, non-transient errors not retried, single in-flight call gate, no hosted-provider hosts in `app/` |
| `test_migrations.py` | schema v1 database upgraded in place to v2 without data loss |
| `test_integration.py`, `test_validators.py`, `test_fetcher.py`, `test_url_safety.py`, `test_extractor.py`, `test_text.py`, `test_snapshot.py` | unchanged areas from the first build: end-to-end workflow, validators, SSRF defences, extraction, snapshot loading |

## Frontend unit tests (29)

Dashboard, setup form (including replay selection: recording required, founder fields locked, `inference_mode`/`replay_id` sent, live default sends no replay id), evidence cards, review/challenge/approval (including the partial-coverage acknowledgement), battlecard/export state, `analysisState()` precedence (Retrying > Failed > Partial > Complete), mode and analysis badges.

## Browser tests (23, Playwright + Chromium)

The browser tests run the **real** production frontend build and the **real** backend application (routes, state machine, validators, approval and export gates, SQLite). Only two boundaries are replaced, both inside `services/api/tests/e2e_server.py`: the local model (the deterministic `FakeLLM` from the integration tests) and the public web (an in-memory HTTP transport). The fake model deliberately proposes a fabricated quotation and a ghost source, which the real validators must quarantine: no fake "verified" evidence is produced. Each server start uses a fresh SQLite file. The 29-chunk live run is not used by any browser test.

| Required test | Spec | What is asserted |
|---|---|---|
| 1 Dashboard | `01-dashboard` (3) | real project listed with status; creating research through the form reaches "review needed"; empty state (the one stubbed list response, labelled in the spec); invalid input and an SSRF URL are refused client-side/server-side |
| 2 Evidence | `02-evidence` (2) | exact verified quotation, "Source-stated" badge, "not reviewed" state; quarantined claims shown as such with no quote block; source link has `href`/`target=_blank` and **opens in a new tab**; "Inspect source" highlights the quotation in the stored text; filters and counts |
| 3 Conflicts | `03-conflicts` (3) | a verified conflict shows both quotations and "still unknown"; an invented conflict is quarantined; the **no-conflict** state is stated plainly ("does not prove the sources agree") with nothing fabricated; **insufficient evidence** is a separate section from "no conflict" |
| 4 Challenge | `04-challenge` (2) | open a claim → enter challenge → empty submit refused → submit → revision 2 appears → original vs revised shown side by side → **revision 1's content hash and text unchanged** |
| 5 Approval | `05-approval` (4) | unaccepted claims: backend 409 `CLAIMS_NOT_REVIEWED`, UI shows the server's refusal, export 403; accept → approve → export unlocked; **a new revision withdraws the earlier approval** (history shows it invalid), export locked again, revision 2 needs its own approval and exports revision 2's content; changing a review decision after approval withdraws it |
| 6 Exports | `06-exports` (2) | buttons disabled and explained before approval; after approval real downloads: Markdown (quotation, source URL, "not verified against sources" label, no quarantined text), PDF (`%PDF-` header, >1.5 KB), JSON (parses, no quarantined text) |
| (replay) | `07-replay` (3) | choose a recording in the setup form; the header says "Synthetic example" with a banner that it is not real research; complete vs partial; partial needs the acknowledgement checkbox beyond the three confirmations; export says "SYNTHETIC EXAMPLE", "REPLAYED from recorded model calls" and "ANALYSIS COVERAGE IS PARTIAL"; time report "Not measured: replayed recording"; a challenge is refused and never sent to a live model |
| (states) | `08-analysis-states` (4) | Retrying / Failed / Partial / Complete are distinguishable. **Limitation:** a transient failure cannot be provoked on demand, so these tests patch the run-detail response of a real run with the fields the backend sets for each state; the backend side is covered by pytest |

Not covered by browser tests: the setup form's live-fetch of arbitrary real sites (the web is mocked), keyboard/screen-reader flows beyond roles and labels used in selectors, other browsers than Chromium, and any mobile viewport.

## Full live inference run (2026-12-16)

> **Public release note.** This repository ships only **synthetic** fixtures (`fixtures/synthetic-acme`: invented pages and scripted responses). The real Plausible Analytics snapshot and the two real recordings behind the measurements in this document were made on the development machine and are **not distributed here**, because the right to redistribute that page text could not be established. The figures are real measurements, but the files behind them are not in a clone, so those particular runs cannot be reproduced from it. See [FIXTURES.md](FIXTURES.md).


Recorded with `scripts/record_replay.py`: the real pipeline with real Ollama, all 29 chunks, nothing else heavy running.

| Metric | Value |
|---|---|
| Final status / coverage | `REVIEW_REQUIRED` / **COMPLETE** (29 of 29 chunks, 8 of 8 extraction batches) |
| Model calls | 10 (8 extraction, 1 audit, 1 synthesis), 0 failed, **0 retries** |
| Tokens (reported by Ollama) | 29 487 prompt, 11 167 completion |
| Model time | 6 386.2 s; run wall-clock 6 389 s (about 106 min) |
| Claims | 57 proposed: 50 verified, 3 `INVALID_QUOTE`, 4 `INVALID_SOURCE` |
| Labels of the 50 verified | 16 `SOURCE_STATED`, 34 `INSUFFICIENT_EVIDENCE` (all 34 are `PRICE`-category claims whose quote has no amount, downgraded by a deterministic rule) |
| Conflicts / auditor rejections | 0 / 0 |
| Battlecard | 2 items kept, 3 quarantined (no supporting claim) |

Details and per-call figures: [AI_DISCLOSURE.md](AI_DISCLOSURE.md). The first live recording attempt the same day was killed by a tool-side 10-minute timeout after 3 batches (my launch error, unrelated to the model); it produced no fixture and none of its numbers are used.

## Model reliability (Milestone F) status

| Item | Status |
|---|---|
| Out-of-memory classification (`RESOURCE_EXHAUSTED`) with actionable message | Implemented, unit-tested |
| Bounded retries (3) with exponential backoff (15, 30, 60 s; cap 120 s); non-transient errors not retried | Implemented, unit-tested with a recorded (not real) sleep |
| One model call in flight per process (`ollama_max_concurrent = 1`) | Implemented, unit-tested |
| Retry visibility (`retry_state_json`, "Retrying" badge/banner), retries persisted per call | Implemented; backend unit-tested; UI tested with patched responses |
| Chunk and batch accounting, `PARTIAL` coverage, approval acknowledgement | Implemented; tested end to end through the original partial recording |
| Original failure reproduced | The 2 failed calls of the 2026-12-14 run are stored in the replay fixture and replay as the same `RUNTIME_ERROR`, producing PARTIAL coverage |
| Real-world proof that the retry rescues a memory failure | **Not obtained**: the 2026-12-16 run met no transient error. The original failure (`failed to allocate buffer of size 3121348608`) happened while a Next.js build competed for memory; that condition was deliberately not recreated |

## Known gaps

- Docker build/start/connectivity: blocked (virtualization disabled; Docker Desktop not installed).
- Linux and macOS were not exercised.
- `npm audit` reports advisories in dev/build tooling (`vitest` mocker, a `postcss` copy inside `next`); fixes require major-version upgrades (`vitest` 5, `next` 16) and were not applied in this pass.
- No third-party security audit; no external code audit was run (it would send the code to outside services).
