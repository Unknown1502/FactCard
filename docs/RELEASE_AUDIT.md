# Release audit

Audit of the checkout as found at the start of the release-engineering pass (2026-12-15). Findings first, results at the end
(section "Final status") are filled in only from commands that were actually run.

## 1. Starting state (verified by inspection, not assumed)

| Area | Finding |
|---|---|
| Repository | Not a Git repository (no `.git` in the tree or any parent). `.gitignore` exists. |
| Tests present | Backend `services/api/tests` (12 files), frontend `apps/web/tests` (5 files). No browser tests, no Playwright dependency. |
| Docker | `services/api/Dockerfile`, `apps/web/Dockerfile`, `docker-compose.yml` exist. `docker compose config` valid. **Docker daemon not running** (`dockerDesktopLinuxEngine` pipe missing). Nothing was ever built or started. |
| Ollama | Host install 0.40.22, `qwen2.5:7b-instruct` already pulled (4.7 GB). |
| Previous live run DB | Still on disk (scratchpad `live.db` + WAL). Copied before any further work. |

## 2. Were the original model outputs persisted? — Yes, partly

`agent_runs` rows of the 2026-12-14 run (`d3bdd985…`) contain, per call: agent, batch label, model, provider, start/complete time, duration,
runtime-reported prompt/completion tokens, attempts, status, error category/message, and **`raw_output`** (the model's JSON text).

| Persisted | Not persisted |
|---|---|
| 6 successful outputs (4 extractor batches, auditor, synthesizer), verbatim | The prompts (system/user text) actually sent |
| The 2 failed calls (`RUNTIME_ERROR`, out-of-memory at model load) with their error text | Per-attempt records when a repair retry happened (none happened in that run: `attempts = 1` everywhere) |
| Token counts and durations as reported at the time | Ollama digest at call time (the digest on disk now is the same model, but it was not stored per call) |

Consequences for the replay design:
* A fixture can be **extracted** from that run without inventing anything; it is marked `input_recorded: false` and replay of it cannot
  verify that the prompt is byte-identical to the original. It *can* be checked end-to-end: replaying must reproduce the stored outcome
  (33 claims, 28 verified, 5 quarantined, 7 auditor items rejected, 2 battlecard items quarantined). Identical counts are evidence, not proof.
* That run was **partial**: the budget selected 21 of 29 chunks and then 2 of its 6 extraction batches failed, so fewer than 21 were analysed (earlier documents said "21 of 29 analysed"; that was wrong and is corrected). The extracted fixture is a recording of a partial run and is labelled so; replaying it reproduces the two recorded failures.
* A complete fixture needs a new live recording with prompts and input hashes captured at the model boundary (implemented in this pass).

## 3. Gaps found in the code

| # | Gap | Evidence | Severity |
|---|---|---|---|
| G1 | No replay mode; `list_snapshots` reports `has_replay` from a file nothing reads | `services/research.py:143` | Release blocker |
| G2 | `mode` means *source* mode (LIVE/SNAPSHOT) only. There is no inference-mode field, so the UI cannot show whether the model was live or replayed | `db/models.py` ResearchProject | Blocker |
| G3 | A claim-extraction call that fails is counted and skipped, the stage still ends `COMPLETED`, and the run reaches `REVIEW_REQUIRED`. A partial analysis is indistinguishable from a complete one except for text in the stage detail; it can be approved without acknowledgement | `workflows/pipeline.py` `extract_claims` / stage_done | Blocker (honesty) |
| G4 | `JobRunner` has 2 worker threads and there is no global gate around model calls, so two research runs can drive Ollama concurrently on a CPU box | `workflows/jobs.py` | High |
| G5 | Transient-error retry exists (2 retries, linear 20/40 s) but out-of-memory is not classified, and retry counts are not persisted or shown | `agents/llm.py` | Medium |
| G6 | Replay would silently produce near-zero model time; the time report would then show a fake saving | `services/timing.py` | High if replay is added naively |
| G7 | Compose bundles an Ollama container that would download the 4.7 GB model again even though the host already has it; no host-Ollama option; `api` does not wait for health; `web` has no health check | `docker-compose.yml` | Medium |
| G8 | No browser tests; conflicts page and challenge flow never exercised in a browser | — | Blocker |
| G9 | No Git history | — | Required |
| G10 | Challenge in a replayed run has no recorded model output for revision 2; must fail clearly, not fall back to live inference | new | Design requirement |

## 4. Decisions

1. **Replay lives at the `LLMClient` boundary.** A `ReplayLLMClient` implements the same `generate()` contract. Everything downstream (schema checks, validators, persistence, approval, export) is the unchanged live code path.
2. **Run modes are explicit:** `inference_mode ∈ {LIVE, REPLAY}`, stored on the run, shown in the UI header, in exports and in AI-usage. `REPLAY` requires `SNAPSHOT` sources and a fixture whose recorded source hashes equal the snapshot's.
3. **No fallback.** If a replay run cannot be satisfied, it fails with a replay-specific error. The Ollama client is never constructed for a replay run.
4. **Time saved is not computed for replay runs** (status `REPLAY_NOT_MEASURED`); recorded original durations are shown separately and labelled.
5. **Partial coverage is a first-class state** (`coverage_status = COMPLETE | PARTIAL`), shown in the UI and exports, and approval of a partial run requires an explicit acknowledgement.
6. **Compose**: host-managed Ollama by default (no second download), optional bundled-Ollama profile. Ports bound to 127.0.0.1.
7. **Browser tests** run against a dedicated backend harness that injects a deterministic model and a fake web at the API boundary (the same fakes the integration tests use). No business logic is mocked and no fabricated evidence is shown as "verified" outside what the validators accept.

## 5. Final status

Written at the end of the pass, only from commands that were run. Evidence per item is in [TEST_RESULTS.md](TEST_RESULTS.md) and [BUILD_STATUS.md](BUILD_STATUS.md).

| Gap | Outcome |
|---|---|
| G1 No replay mode | **Closed.** `ReplayLLMClient` at the model boundary; recorded-output fixtures (during development: one extracted from the persisted 2026-12-14 run, one recorded live on 2026-12-16, both now private; in the repository: synthetic equivalents); strict, ordered, schema-checked, never a fallback; 24 backend tests |
| G2 No inference-mode field | **Closed.** `inference_mode` on the run, API, UI header, dashboard, exports and usage |
| G3 Partial analysis passable as complete | **Closed.** Real coverage stored; `PARTIAL` shown everywhere; approval needs `acknowledge_partial_coverage` |
| G4 No global model gate | **Closed.** One in-flight model call per process (unit-tested) |
| G5 Retry/classification | **Implemented and unit-tested** (`RESOURCE_EXHAUSTED`, 3 retries, exponential backoff, persisted retries, "Retrying" state). **Not yet observed rescuing a real memory failure** |
| G6 Fake saving from replay | **Closed.** `REPLAY_NOT_MEASURED` |
| G7 Compose | **Redesigned and statically valid.** Host-managed Ollama default, optional bundled profile, health checks, loopback ports. **Never built or started: blocked by environment** |
| G8 No browser tests | **Closed.** 23 Playwright tests incl. conflicts, challenge, approval, exports, replay and analysis states |
| G9 No Git history | **Closed.** Repository initialised; `.gitignore` and `.gitattributes` reviewed; secret scan found nothing. The first local commit was never pushed and was replaced by a sanitized root commit (section 6) |
| G10 Challenge in replay | **Closed.** Refused with `REPLAY_HAS_NO_RESPONSE_FOR_CHALLENGE`; never reaches a live model |

Additional defects found and fixed during the pass (details in BUILD_STATUS): nondeterministic claim order on a coarse clock; replay applying the wrong analysis budget; an incorrect "21 of 29 chunks analysed" statement in the docs.

### Remaining blockers and risks
1. **Docker is unverified.** The machine has firmware virtualization disabled, WSL2 unsupported and Docker Desktop not installed. Fixing it needs administrator action and a reboot, which was not done without the owner's decision. Steps are in [DOCKER_DEPLOYMENT.md](DOCKER_DEPLOYMENT.md).
2. **Retry under real memory pressure is untested live.** The complete 29-chunk run needed no retries.
3. **Model quality is limited** (see AI_DISCLOSURE): noisy PRICE labelling on the 7B model, a thin battlecard, and semantic errors the validators cannot catch. Human review remains the safeguard.
4. **No external security or code audit was run.** Sending the code to third-party services was not authorised. An in-session review of the trust-boundary changes (replay fixture loading, replay id path handling, approval acknowledgement) was done; traversal of `replay_id` is rejected and tested.
5. `npm audit` advisories in dev tooling (major upgrades needed). Unpinned container images.
6. ~~The bundled snapshot contains third-party public page text~~ **Resolved for the public release** (section 6): the real-page snapshot and recordings are withheld; synthetic fixtures ship instead.
7. The application has no login and public production deployment is not verified.

## 6. Public release (2026-12-17)

The remote (`https://github.com/Unknown1502/FactCard`) was checked first and was **public and empty** (no commits, branches, README or licence). Before any push, two problems in the local initial commit were found and resolved:

| Problem | Decision |
|---|---|
| The commit contained about 37.6k characters of Plausible Analytics page text (5 snapshot files) and two replay recordings that embed or quote it (about 108k characters of prompts, plus model output). Plausible's terms reserve the look and feel of its service and no licence for its website or documentation text was found. Redistribution rights were **not established**. | Withheld from the public history. Kept locally (and ignored by git) under `fixtures/plausible-analytics/`. Replaced by **synthetic** fixtures: invented pages for a made-up company and scripted responses, generated by `scripts/build_synthetic_fixtures.py`, labelled as synthetic in the data, the UI and the exports. |
| The author/committer email of the commit was a personal address, which a push would publish permanently. | The unpushed baseline was rebuilt as a new root commit authored with the owner's GitHub no-reply address, configured for this repository only. |
| An outdated starter kit directory (`factcard_build_kit/`, 31 files) was tracked. | Excluded from the public release and kept locally. |

The original local commit is preserved in the local-only branch `backup/local-private-before-public-release` (never pushed). The tests that depended on the withheld files now use the synthetic fixtures with the same assertions about behaviour, and none was skipped.
