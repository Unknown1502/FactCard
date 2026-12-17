# Testing

## Commands
```bash
cd services/api && pytest -q                 # backend
cd apps/web && npm test                      # frontend (Vitest + Testing Library)
cd apps/web && npm run typecheck && npm run build
```

## Latest recorded results (2026-12-17, build machine)
Full table with evidence levels: [TEST_RESULTS.md](TEST_RESULTS.md).

| Suite | Result |
|---|---|
| Backend `pytest` | **149 passed** |
| Frontend `vitest` | **29 passed** in 6 files |
| `tsc --noEmit` | clean (app, unit tests, e2e specs) |
| `next build` | succeeds |
| Playwright (Chromium) | **23 passed** |
| `docker compose config` | valid. Images were **not built and nothing was started**: blocked by environment, see [DOCKER_DEPLOYMENT.md](DOCKER_DEPLOYMENT.md) |
| Live model runs | two real runs with Ollama + Qwen2.5-7B: 2026-12-14 (partial) and 2026-12-16 (all 29 chunks, COMPLETE), see [AI_DISCLOSURE.md](AI_DISCLOSURE.md). Their recordings are private and not part of this repository; tests use the synthetic fixtures ([FIXTURES.md](FIXTURES.md)) |

## Browser tests
```bash
cd apps/web
npm run build                                   # the tests run against the production build
npx playwright install chromium                 # once
FACTCARD_PYTHON=<path to the backend venv python> npm run e2e     # PowerShell: $env:FACTCARD_PYTHON = "C:/.../python.exe"
```
`playwright.config.ts` starts two servers on ports 8100 and 3100 (so it does not collide with development servers): the backend harness `services/api/tests/e2e_server.py` (fake model, mocked public web, a fresh SQLite file per start) and `next start` pointed at it. Reports: `apps/web/playwright-report/`, failures keep a screenshot and a trace in `apps/web/test-results/`. Both folders are git-ignored. The suite does not need Ollama and finishes in well under a minute.

## Recording a live fixture
`python ../../scripts/record_replay.py ...` (see [REPLAY_MODE.md](REPLAY_MODE.md)). Needs Ollama and, on CPU, over an hour. Close memory-heavy programs first; do not run `next build` at the same time (that is what ran the machine out of memory during the first live run).

## What the backend tests cover
| File | Focus |
|---|---|
| `test_text.py` | quote normalisation, offset mapping, no fuzzy match, ellipsis/short quotes rejected, hashing |
| `test_url_safety.py` | schemes, ports, credentials, private/loopback/link-local/metadata IPs (IPv4, IPv6, mapped, 6to4, Teredo, NAT64 by embedded address), DNS64 hosts allowed, mixed-record poisoning |
| `test_fetcher.py` | IP pinning, redirect re-validation (including redirect to a private IP), size/decoded-size cap, timeouts, content types, robots.txt semantics, politeness delay |
| `test_extractor.py` | script/style stripping, metadata and date extraction, low-content detection |
| `test_validators.py` | claim validator (fabricated quote, ghost source, wrong chunk re-derived, downgrade rules), audit validator (conflict needs ≥ 2 claims, no upgrades), battlecard validator (unsupported figures, founder-fact rule) |
| `test_llm.py` | streamed JSON, runtime-reported tokens vs "unavailable", repair attempt, schema violations, out-of-memory classification, exponential-backoff retry (bounded), retry events, single-flight gate, Ollama-unreachable handling, **no hosted-provider strings in `app/`** |
| `test_replay.py` | recorded-output replay: fixture integrity, strict ordering, recorded failures, full pipeline replay with live model and network forbidden, determinism, partial acknowledgement, export labels, `REPLAY_NOT_MEASURED`, the full live recording with prompt-hash verification |
| `test_migrations.py` | schema v1 → v2 in-place upgrade |
| `test_integration.py` | full workflow via the API with a fake model and fake web: quarantine, conflicts, export 403 before approval, approval preconditions, challenge → revision 2 → invalidated approval → diff, review-after-approval invalidation, stale analysis, time report states, failure/resume, SSRF at creation, upload limits, error shape, Markdown escaping, PDF/JSON export |
| `test_snapshot.py` | real fixture loads, labelled as snapshot, hashes verify, traversal ids rejected |

## What the frontend tests cover
Dashboard (empty, list, error + retry), setup form (validation, server-side URL errors, submit and baseline conversion), evidence card (verbatim quote,
source link, snapshot/paste labels, quarantine display, review actions) and filtering/sorting, challenge submission, approval checklist and backend refusal display,
export disabled until approval, export links after approval, "Baseline not recorded" and estimated-baseline labelling.

## Limits of the tests
- Integration and browser tests use a **fake model**; they prove the plumbing and the validators, not model quality. Model quality was observed on two real runs and is described honestly in AI_DISCLOSURE.
- The browser suite runs Chromium only, desktop viewport, against a mocked public web.
- The retry-after-out-of-memory path is unit-tested but has not been seen working on a live memory failure.
- Docker was never built or started on this machine.
- Windows-only run; Linux/macOS not exercised.
