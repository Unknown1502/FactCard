# Build status

Statuses: NOT_STARTED · IN_PROGRESS · BLOCKED · COMPLETED · VERIFIED (acceptance tests pass).
Evidence levels (see [TEST_RESULTS.md](TEST_RESULTS.md)): Verified · Tested with snapshots · Tested with live inference · Implemented, not tested · Blocked by environment.
Last updated 2026-12-17 (public-release pass: synthetic fixtures; the baseline was rewritten as a sanitized root commit and pushed to GitHub the same day; see RELEASE_AUDIT.md section 6).

## Milestones of the original build

| # | Milestone | Status | Evidence |
|---|---|---|---|
| 0 | Repository audit and plan | VERIFIED | `REPOSITORY_AUDIT.md`, `IMPLEMENTATION_PLAN.md` |
| 1 | Foundation (API, DB, UI shell, config) | VERIFIED | API boots, `/health`, `/runtime`; `next build` passes |
| 2 | Data collection (SSRF-safe fetch, extraction, paste/upload) | VERIFIED | `test_url_safety`, `test_fetcher`, `test_extractor`; real capture of 5 Plausible pages through the same fetcher (development only; those pages are not distributed) |
| 3 | Evidence engine (chunks, quote location, provenance) | VERIFIED | `test_text`, `test_validators`, integration |
| 4 | AI runtime (Ollama, Qwen2.5-7B) | VERIFIED (live) | `test_llm`; two real runs (2026-12-14 partial, 2026-12-16 complete) |
| 5 | Agents (3, separate prompts/schemas) | VERIFIED (live) | both live runs produced valid structured output from all three agents |
| 6 | Deterministic validation | VERIFIED | `test_validators`; live runs quarantined fabricated quotes/sources (5 and 7 claims) |
| 7 | Human checkpoint (challenge, approval, export gate) | VERIFIED | integration tests, **and now in a real browser** (`04-challenge`, `05-approval`, `06-exports`) |
| 8 | Frontend (8 screens) | VERIFIED | 29 Vitest tests, tsc, `next build`, 23 Playwright tests covering every screen incl. conflicts and challenge |
| 9 | Battlecard and reporting (Markdown/PDF/JSON, time report) | VERIFIED | integration tests; real downloads asserted in the browser |
| 10 | Testing and security pass | COMPLETED | see TEST_RESULTS.md; secret scan clean; no third-party security audit |
| 11 | Deployment and demo | PARTIAL | Compose redesigned and statically valid; **images never built, containers never started (blocked by environment)**; replay mode now built (see below) |
| 12 | Final audit | COMPLETED | `RELEASE_AUDIT.md` |

## Finalization pass (2026-12-15/16)

| Milestone | Status | Evidence |
|---|---|---|
| A. Repository and configuration audit | VERIFIED | `RELEASE_AUDIT.md` (gaps G1–G10) |
| B/C. Recorded-output replay | VERIFIED | `app/agents/replay.py`, `test_replay.py` (24), synthetic fixtures, `REPLAY_MODE.md`. Persisted outputs of the 2026-12-14 run existed and were extracted unchanged, and a live recording of all 29 chunks was captured and replayed with all 10 prompt hashes matching; **both recordings are private and not distributed**. The repository's tests use synthetic fixtures built by `scripts/build_synthetic_fixtures.py`, covering the same behaviours (complete and partial recordings, recorded failures, prompt-hash enforcement). Replay cannot reach a model (tests substitute objects that fail if touched) |
| D. Docker | **BLOCKED by environment** | Docker Desktop not installed, firmware virtualization disabled, WSL2 unsupported; compose redesigned (host Ollama default, optional bundled Ollama, health checks, loopback-only ports) and statically validated. Exact steps in `DOCKER_DEPLOYMENT.md`. Not claimed to work |
| E. Browser tests | VERIFIED | 23 Playwright tests, 6 required scenarios + replay + analysis states |
| F. Model reliability | Implemented and unit-tested; full live run complete | memory-pressure classification, bounded backoff retry, single-flight gate, retry/coverage accounting, PARTIAL runs, UI states. A full 29-chunk live run finished (COMPLETE, 0 retries). **The retry path has not been seen rescuing a real memory failure** |
| G. Git | COMPLETED | repository initialised, hygiene and secret scan done. The first local commit (never pushed) was rebuilt as a sanitized root commit for public release; see RELEASE_AUDIT.md section 6 |
| H. Documentation | COMPLETED | this file, `TEST_RESULTS.md`, `REPLAY_MODE.md`, `DOCKER_DEPLOYMENT.md`, `RELEASE_AUDIT.md` and the updated product docs |

### Bugs and corrections found in this pass
1. **Non-deterministic claim order** (found by replay): Windows' clock has ~15 ms granularity, so claims in one batch tied on `created_at` and were ordered by random UUID. That changed the auditor's `C1..Cn` aliases and the `E#` numbers between identical runs. Fixed with `claims.ordinal` and deterministic source ordering.
2. **Replay used the wrong analysis budget** (found by a failing test): replaying the 100 000-character recording under the default 30 000-character budget selected different chunks and failed with `REPLAY_RESPONSE_MISSING`. Replay now applies the limits stored in the recording.
3. **Wrong coverage claim in earlier docs**: "21 of 29 chunks analysed" was wrong. 21 was the number *selected* by the budget; 2 of 6 batches then failed, so fewer were analysed. Corrected in `AI_DISCLOSURE.md`; runs now store real coverage.
4. **A partial analysis could be approved as if complete**: now `PARTIAL` coverage is shown everywhere and approval requires an explicit acknowledgement.
5. **Test-tool mistake**: my first full recording was killed by a 10-minute tool timeout I had set; it was relaunched detached. No data from the killed run is used.

## Known issues and gaps
1. **Docker not exercised** (blocked by environment, see above).
2. **Model quality is limited**: on the complete 29-chunk run the 7B model labelled 34 of 50 verified claims as `PRICE` with no amount, which the validators (correctly) downgraded to `INSUFFICIENT_EVIDENCE`. The quotations are real; the labels are noisy and the battlecard is thin (2 kept items). The validator was not loosened. On the earlier run the summary credited the competitor's free trial and self-hosting to the fictional product and generalised a Community-Edition limitation to the whole product. Validators cannot catch semantic misreadings; the UI labels the summary as unverified and requires claim-by-claim human acceptance.
3. **CPU inference is slow**: about 106 minutes for the full 29-chunk run (about 1.75 completion tokens/s).
4. A challenge re-runs the Auditor and Synthesizer only (claims are reused), and a replayed project cannot be challenged unless the recording contains the later revision's calls.
5. No authentication, single user. HN/GitHub connectors not built.
6. Live fetching of arbitrary public sites was exercised only for the capture of the snapshot pages (and via mocked transports in tests).
7. Some pages report a render-time `article:published_time`; the capture script drops a timestamp shared by several pages instead of presenting it as a publication date. Remaining snapshot pages have unknown publication dates, shown as "date unknown".
8. `npm audit`: advisories in dev/build tooling (vitest mocker, a postcss copy inside next); fixes need major upgrades and were not applied.
9. Container images and `ollama/ollama:latest` are not pinned by digest.
10. **Fixtures.** The real-page snapshot and the two real recordings (Plausible Analytics) are **not** in this repository: redistribution rights were not established. The repository ships synthetic fixtures instead (`fixtures/synthetic-acme`, see [FIXTURES.md](FIXTURES.md)). The measurements in these documents come from the private runs and cannot be reproduced from a clone.
11. **Public deployment is not verified.** The app has no login and was only run on localhost; do not expose it to the internet.

## Commands run (final)
`pytest -q` (149 passed) · `npx vitest run` (29 passed) · `npx tsc --noEmit` · `npx next build` · `npx playwright test` (23 passed) · `docker compose config -q` (default and profile) · `scripts/record_replay.py` (full live run) · `scripts/extract_replay_from_db.py` · secret scan · `git init` / initial commit (no push).

## Acceptance checklist (condensed)
Delivered and verified: product reachable end to end; 3 agents; strict JSON; deterministic validators; fabricated-quote quarantine; no silent repair; export gate and invalidation; challenge/revision; 8 screens with loading/empty/error states; honest time report; local-model-only policy + disclosure; SSRF defences; replay mode; partial-coverage handling; browser coverage of conflicts, challenge, approval, exports; docs set.
**Not delivered/verified:** Docker build/run (blocked by environment); a live demonstration of the retry rescuing a real out-of-memory failure; a fully measured time-saved example (no baseline was recorded in either live run, so the product correctly shows "Baseline not recorded"; replayed projects show "Not measured").
