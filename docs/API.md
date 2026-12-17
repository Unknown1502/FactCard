# API

Base path `/api/v1`. The web app reaches it through its own `/api/*` proxy; the backend listens on port 8000 and serves
interactive OpenAPI docs at `/docs`. Every error has the same shape:

```json
{ "error": { "code": "EXPORT_LOCKED", "message": "Human-readable, safe message.", "details": {} } }
```

Stack traces, SQL and filesystem paths never appear in responses.

## Mapping from the product brief's names

| Brief | Endpoint here |
|---|---|
| `POST /api/research` | `POST /research-runs` |
| `POST /api/research/{id}/collect`, `/analyze` | `POST /research-runs/{id}/execute` (alias `/run`) — runs all six stages, resumes from the first incomplete one |
| `GET /api/research/{id}/status` | `GET /research-runs/{id}/status` (lightweight) and `GET /research-runs/{id}` (full detail) |
| `GET /api/research/{id}/evidence`, `/conflicts`, `/battlecard` | same suffixes under `/research-runs/{id}` |
| `POST /api/research/{id}/challenge` | `POST /research-runs/{id}/challenge` (alias `/challenges`) |
| `POST /api/research/{id}/approve` | `POST /research-runs/{id}/approve` |
| `POST /api/research/{id}/export` | `POST` or `GET /research-runs/{id}/export?format=markdown\|pdf\|json` |
| `GET /api/research/{id}/time-saved` | `GET /research-runs/{id}/time-report` |

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Liveness. |
| GET | `/runtime` | Mode, configured model, Ollama reachability/version/digest/license, available snapshots. Reports `unreachable` honestly. |
| POST | `/urls/check` | Validate one URL against the SSRF policy (used by the setup form). |
| POST | `/research-runs` | Create a project (LIVE with competitor URLs, or SNAPSHOT with `snapshot_id`). Optional `inference_mode` (`LIVE` default, or `REPLAY` with `replay_id`; replay needs a snapshot and the exact founder input it was recorded with). Validates every URL; 422 lists each problem. |
| GET | `/research-runs` | List projects with dashboard metrics. |
| GET | `/research-runs/{id}` | Detail: stages, counts, approval, export lock, baseline, `inference_mode`, `replay`, `coverage_status`, `coverage`, `retrying`. |
| GET | `/research-runs/{id}/status` | Status + stage list only (cheap polling). |
| POST | `/research-runs/{id}/execute` | Start (or resume) the pipeline as a background job. 409 if already running. |
| GET | `/research-runs/{id}/sources`, `/sources/{sid}` | Sources with provenance; detail includes the stored extracted text. |
| POST | `/research-runs/{id}/sources` | Paste a source (labelled `MANUAL_PASTE`). Only before analysis. |
| POST | `/research-runs/{id}/sources/upload` | Upload `.txt/.md/.html/.htm` ≤ 1 MB (binary rejected: 415, oversize: 413). |
| GET | `/research-runs/{id}/evidence` (`/claims`) | Evidence cards: claim, verified quote with offsets, source, labels, validation result, review status. Quarantined claims are included and marked. |
| PATCH | `/research-runs/{id}/claims/{cid}/review` | `ACCEPTED`, `EXCLUDED`, `DUPLICATE`, `PENDING`. Invalidates an existing approval. |
| GET | `/research-runs/{id}/conflicts` | Validated conflicts, each citing ≥ 2 claims. |
| GET | `/research-runs/{id}/battlecard?revision=N` | Battlecard content + validation report. |
| GET | `/research-runs/{id}/battlecard/compare?from=1&to=2` | Diff of two revisions. |
| POST | `/research-runs/{id}/challenge` | Founder challenge (`kind`: `NATURAL_LANGUAGE`, `CHALLENGE_INTERPRETATION`, `CONTEXT_MISMATCH`, `FOUNDER_CONTEXT`, `APPLY_REVIEW`; optional `claim_id`) → new revision; re-runs Agents 2 and 3. |
| GET | `/research-runs/{id}/history` | Revisions, challenges, approvals, audit events. |
| POST | `/research-runs/{id}/approve` | Needs `REVIEW_REQUIRED`, not stale, no pending challenge, all three confirmations, every cited claim accepted, and (when coverage is PARTIAL) `acknowledge_partial_coverage: true`. |
| POST | `/research-runs/{id}/reject` | Rejects the current revision. |
| GET/POST | `/research-runs/{id}/export?format=` | **403 `EXPORT_LOCKED`** unless the current revision has a valid approval whose hash matches. |
| POST | `/research-runs/{id}/review/heartbeat` | Counts active review time (capped per gap). |
| PUT | `/research-runs/{id}/baseline` | Record a `MEASURED` or `ESTIMATED` manual baseline. |
| GET | `/research-runs/{id}/time-report` | Time and savings, with explicit status. |
| GET | `/research-runs/{id}/metrics` | Time report plus AI usage (calls, tokens reported by the runtime). |

## Notable error codes

Validation and input: `INVALID_URL`, `INVALID_SOURCE_URLS` (details list every bad URL with its reason, e.g. `UNSAFE_URL`, `DNS_FAILURE`,
`DUPLICATE_URL`, `OUT_OF_SCOPE`), `NO_COMPETITOR_URL`, `TOO_MANY_COMPETITORS`, `TOO_MANY_SOURCES`, `INVALID_SOURCE_TYPE`, `TEXT_TOO_SHORT`,
`INVALID_FORMAT`, `CHALLENGE_TEXT_REQUIRED`, `SNAPSHOT_REQUIRED`, `UNSUPPORTED_FILE_TYPE` (415), `UPLOAD_TOO_LARGE` (413).

Not found: `RESEARCH_NOT_FOUND`, `SOURCE_NOT_FOUND`, `CLAIM_NOT_FOUND`, `COMPETITOR_NOT_FOUND`, `REVISION_NOT_FOUND`, `BATTLECARD_NOT_READY`, `SNAPSHOT_NOT_FOUND`.

State conflicts (409): `ALREADY_RUNNING`, `CANNOT_START`, `SOURCES_LOCKED`, `NO_BATTLECARD`, `ANALYSIS_STALE`, `CHALLENGE_PENDING`,
`CHALLENGE_NOT_ALLOWED`, `APPROVAL_NOT_ALLOWED`, `REJECT_NOT_ALLOWED`, `REVIEW_NOT_OPEN`, `REVIEW_CHECKLIST_INCOMPLETE`, `CLAIMS_NOT_REVIEWED`,
`CLAIM_QUARANTINED`, `BATTLECARD_TAMPERED`, `PARTIAL_COVERAGE_NOT_ACKNOWLEDGED`, `REPLAY_HAS_NO_RESPONSE_FOR_CHALLENGE`.

Replay: creation errors `REPLAY_REQUIRES_SNAPSHOT`, `REPLAY_ID_WITH_LIVE`, `REPLAY_REQUIRED`, `REPLAY_NOT_FOUND`, `REPLAY_FIXTURE_INVALID`, `REPLAY_INPUT_MISMATCH` (422/404). Run failures (recorded as `failure_reason` with the code): `REPLAY_FIXTURE_INVALID`, `REPLAY_INPUT_MISMATCH`, `REPLAY_RESPONSE_MISSING`, `REPLAY_UNEXPECTED_CALL`. `GET /runtime` lists each snapshot's `replays` (invalid fixtures are listed as `invalid` with the reason, never offered).

Export gate (403): `EXPORT_LOCKED`, with a message saying which condition failed.

Model failures are recorded on the failed run (`failure_reason`) with a category: `OLLAMA_UNREACHABLE`, `MODEL_NOT_FOUND`, `TIMEOUT`,
`RUNTIME_ERROR`, `RESOURCE_EXHAUSTED` (out of memory while loading/running the model; retried with backoff before failing), `EMPTY_OUTPUT`, `INVALID_JSON`, `SCHEMA_VIOLATION`.

## What the API never does

It does not send email, publish content, make payments or message anyone. Export returns a file to the caller; nothing leaves the machine.
