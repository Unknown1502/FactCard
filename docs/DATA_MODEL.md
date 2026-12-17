# Data model

SQLite via SQLAlchemy 2. Source of truth: [`services/api/app/db/models.py`](../services/api/app/db/models.py). Datetimes are stored
and returned as UTC (`UTCDateTime` type). Foreign keys and WAL are enabled on every connection. Schema version is recorded in
`schema_migrations` (`python -m app.db.init` creates/updates the file; the API also does this at start-up).

```mermaid
erDiagram
  research_runs ||--o{ competitors : has
  research_runs ||--o{ sources : has
  competitors ||--o{ sources : has
  sources ||--o{ source_chunks : split_into
  sources ||--o{ evidence_items : located_in
  evidence_items ||--o{ claims : supports
  research_runs ||--o{ claims : has
  research_runs ||--o{ conflicts : has
  research_runs ||--o{ agent_runs : records
  research_runs ||--o{ pipeline_stages : tracks
  research_runs ||--o{ challenges : receives
  research_runs ||--o{ battlecards : versions
  research_runs ||--o{ approvals : decisions
  research_runs ||--o{ time_metrics : measures
  research_runs ||--o{ audit_events : logs
```

| Table | What it holds | Notes |
|---|---|---|
| `research_runs` | One research project: founder inputs, status, current revision, `analysis_stale`, baseline, review timing | Status enum in `core/enums.py`. `manual_baseline_seconds` + `baseline_kind` (`MEASURED`/`ESTIMATED`) |
| `competitors` | Competitors in a run | ≤ 3 |

Schema version 2 (additive, applied automatically by `app/db/init.py`; a v1 database is upgraded in place, tested in `tests/test_migrations.py`) added to `research_runs`: `inference_mode` (`LIVE` default | `REPLAY`), `replay_id`, `replay_json` (recording metadata plus consumed/unused call indices), `coverage_status` (`COMPLETE` | `PARTIAL`), `coverage_json`, `retry_state_json` (non-null only while a retry is pending); to `claims`: `ordinal` (deterministic order; see [REPLAY_MODE.md](REPLAY_MODE.md#determinism-a-bug-found-and-fixed-while-building-replay)); to `agent_runs`: `retries`, `recorded_at`. Stage status gained `PARTIAL`.
| `sources` | One fetched/pasted/uploaded/snapshotted document | `origin`, `submitted_url`, `final_url`, `collected_at`, `published_at`, `http_status`, `content_hash` (sha256 of extracted text), `extracted_text`, `extractor`, `fetch_status`, `failure_category`, `robots_status`, `injection_flags_json`, `snapshot_note` |
| `source_chunks` | Deterministic ~1.5k-char chunks with `start`/`end` offsets into the source text | Used for prompt aliasing (`SRC1.C2`) and to re-derive a chunk from a verified quote |
| `evidence_items` | A **verified** excerpt: `quote` is a slice of the stored source text, never the model's wording | Unique on (run, source, start, end); `quote_key` for duplicate detection |
| `claims` | What an agent asserted plus what validation concluded | `epistemic_status` (after validators), `agent_epistemic_status` (as the agent said it), `validation_status` (`VALID`, `INVALID_QUOTE`, `INVALID_SOURCE`), `validation_reason`, `submitted_quote` (kept only for quarantined claims), `review_status` (`PENDING`/`ACCEPTED`/`EXCLUDED`/`DUPLICATE`) |
| `conflicts` | Validated contradictions | Reference ≥ 2 distinct claims of one competitor |
| `agent_runs` | One row per model call | agent name, revision, batch label, model, provider, `prompt_tokens`/`completion_tokens` **only when the runtime reported them**, `token_source`, duration, `attempts` (1 = no repair needed), `retries` (transient-error retries), `recorded_at` (replays: when the call was originally made), status, error category, `raw_output` (kept for audit), `replayed` |
| `pipeline_stages` | Six stages × revision | status, started/finished, detail JSON (coverage, counts) |
| `challenges` | Founder challenges | kind, text, optional claim, resulting revision |
| `battlecards` | One row per revision | `content_json`, `content_hash`, `validation_report_json`, `analysis_json` (Agent 2's *validated* labels and hypothesis verdicts; merged into the evidence view as `audited_label`/`audited_reason`), `trigger` (`INITIAL`/`CHALLENGE`/…) |
| `approvals` | Approve/reject decisions | bound to `revision` and `battlecard_hash`; `invalidated_at` set when review decisions change afterwards |
| `time_metrics` | Measured durations by kind | `COLLECTION`, `AGENT_PROCESSING`, `HUMAN_REVIEW` |
| `audit_events` | Append-only trail | state changes, review decisions, exports (format, revision, hash) |

## Invariants enforced in code (and tested)

* A `claims` row is shown as **verified** only if `validation_status = VALID`; its `evidence_items.quote` is cut from `sources.extracted_text` at `[char_start, char_end)`.
* An approval is valid only while `revision = research_runs.current_revision`, `invalidated_at IS NULL` and the battlecard's recomputed hash equals `approvals.battlecard_hash`.
* A new revision never overwrites an older battlecard; both stay queryable and comparable.
* Token columns are `NULL` (and `token_source = UNAVAILABLE`) when the runtime did not report counts. They are never estimated into the actual columns.
