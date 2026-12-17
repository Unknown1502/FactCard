# Replay mode: recorded model output, same verification

FactCard has two **inference modes**. They are separate from the **source mode** (live pages vs. captured snapshot).

| Inference mode | What produces the model output | Model needed |
|---|---|---|
| `LIVE` | The local open-weight model (Ollama) runs now | Yes |
| `REPLAY` | A versioned fixture of model calls recorded earlier | **No.** Nothing can reach a model |

Replay exists so that the verification, review, approval and export behaviour can be reproduced, inspected and tested on a machine that cannot (or should not) spend 45+ minutes of CPU inference. It is **not** a way to make a run look faster than it was, and it never pretends to be a live run.

## What replay does and does not do

- It sits at the single model boundary (`LLMClient.generate`). Everything after that is the **same code** as a live run: schema validation, quote location, source-alias mapping, classification downgrades, auditor and synthesizer validators, claim review, challenges, the approval gate, the export gate and the exports.
- It is **never a silent fallback**. A project is `REPLAY` only if the founder (or API caller) explicitly chose a recording. If the local model is down, a `LIVE` project fails with an actionable error; it does not replay.
- It never touches Ollama or the network. The `/runtime` health ping is not inference and still reports the real Ollama state.
- It does not rewrite history: the recording is read-only; the project stores its own copy of the metadata (`research_runs.replay_json`), and the recorded model output is never edited.
- It does not fabricate usage. Token counts and durations shown for a replay are the **original recorded values**, labelled as replayed. A synthetic fixture was never measured, so it carries `null` tokens and timings (`token_source: UNAVAILABLE`), and the UI shows none. The time-saved report for a replay is `REPLAY_NOT_MEASURED`: no saving is calculated, because no model time was spent.
- It does not invent challenge responses. A challenge creates a new revision that needs model calls. Unless the fixture contains recorded calls for that revision, the API answers `409 REPLAY_HAS_NO_RESPONSE_FOR_CHALLENGE`.

## Where it is visible

- Setup form (Captured snapshot): "Model output: Run the local model now / Replay a recorded model run". Choosing a recording fixes the product details to those it was recorded with.
- Every project header: **Live local model**, **Replayed recording** or, for the bundled scripted fixtures, **Synthetic example** (with a banner saying the pages and responses were invented and the result is not research), plus **Analysis: Complete / Partial / Failed / Retrying**, and a banner naming the recording, the model, the recording date and the call count.
- Dashboard rows, progress page (coverage panel), decision room (partial-coverage acknowledgement), time report (`Not measured: replayed recording`), battlecard and every export header ("REPLAYED from recorded model calls").
- API: `inference_mode`, `replay_id`, `replay` (metadata, consumed/unused call indices) on the run; `inference_mode: "REPLAY"`, `replay_id` on `POST /research-runs`.

## Fixture format (`factcard.replay`, version 1)

Location: `fixtures/<snapshot_id>/replays/<replay_id>.json`.

```
format, format_version        "factcard.replay", 1
replay_id, title
snapshot_id                   the snapshot this was recorded against
snapshot_source_hashes        sha256 of every source text; verified against the installed snapshot
founder_input, founder_input_sha256   the product details used when recording; must match the new project
origin                        kind (LIVE_RECORDING | EXTRACTED_FROM_PERSISTED_RUN | SYNTHETIC_SCRIPTED), recorded_at, input_recorded, notes
recorded_with                 provider, model, model digest, runtime version, hardware note
coverage                      what the recorded run actually covered (COMPLETE / PARTIAL, counts, failed batches)
expected_outcome              verified outcome of the recorded run (claim counts, validation, conflicts, battlecard kept/quarantined)
claim_order                   original claim order, so recorded auditor aliases (C1..Cn) map to the same claims
calls[]                       ordered: index, stage, agent, label, status (SUCCESS | ERROR), model, started_at/recorded_at,
                              duration_ms, prompt_tokens, completion_tokens, token_source, retries,
                              output (the model's raw JSON text, verbatim) or error {category, message},
                              and, for live recordings only, prompt and input_sha256
content_sha256                hash over calls (+ claim_order); any edit is detected
```

`label` is `"<AGENT>:<batch-or-revision>"`, for example `CLAIM_EXTRACTOR:batch-3/9`, `CONFLICT_AUDITOR:revision-1`, `BATTLECARD_SYNTHESIZER:revision-1`.

## Replay semantics

1. **Load and verify** (when the project is created, and again when the job starts): format and version, content hash, schema of **every** successful output, founder-input hash, and the sha256 of every snapshot source against the installed snapshot. Failure = project is not created (`REPLAY_FIXTURE_INVALID`, `REPLAY_INPUT_MISMATCH`) or fails with that code if the fixture changed afterwards.
2. **Strict order.** Calls are consumed in recorded order. Each request is matched by its label (which starts with the agent name).
   - A request whose label exists later in the recording but is not the next call: `REPLAY_UNEXPECTED_CALL` (order violation).
   - A request with no recorded response (label not in the fixture, or all calls already used): `REPLAY_RESPONSE_MISSING`.
   - Recorded calls that the pipeline never asked for are not dropped silently: they are listed in the project's `replay.unused_calls` (and the consumed ones in `replay.consumed_calls`), visible via the API.
   - Any `ReplayError` fails the run with that code. It never falls through to a live model.
3. **Recorded failures replay as the same failure.** A recorded `RUNTIME_ERROR` is re-raised as that `LLMError`; the pipeline's partial-coverage handling then behaves exactly as it did originally. Replay errors are a different family (`ReplayError`) and are never confused with model errors.
4. **If the fixture records prompts** (live recordings): the SHA-256 of the prompt the pipeline builds now must equal the recorded `input_sha256`, otherwise `REPLAY_INPUT_MISMATCH`. This catches silent prompt/pipeline drift. Fixtures extracted from a persisted legacy run have `input_recorded: false` (prompts were never stored), and the check is skipped, which is stated in the fixture and in the UI metadata.

## Fixtures in this repository

| Fixture | Origin | Calls | Coverage |
|---|---|---|---|
| `synthetic-acme/replays/synthetic-partial.json` | **Synthetic**: scripted responses on invented pages, built by `scripts/build_synthetic_fixtures.py`. Prompts deliberately omitted (`input_recorded: false`) so the unverifiable-recording path is exercised | 11: 9 extraction batches (the first two scripted to **fail**), 1 audit, 1 synthesis | **PARTIAL**: 8 of 10 chunks |
| `synthetic-acme/replays/synthetic-complete.json` | **Synthetic**, same generator, prompts recorded, so replay **verifies the SHA-256 of every prompt** against the recording | 7: 5 extraction batches, 1 audit, 1 synthesis, all successful | **COMPLETE**: 10 of 10 chunks, 0 retries |

These fixtures are **not model output and were not measured**: tokens and timings are `null`, the provider is `synthetic_scripted` and the model name is `synthetic-scripted-responses`. `test_committed_synthetic_fixtures_are_exactly_what_the_generator_builds` fails if they drift from the generator, so they cannot be hand-edited unnoticed. The generator runs the real pipeline, so the invented claims (a fabricated quote, a non-existent source, a conflict that cites a claim that does not exist) are rejected by the real validators.

### Real recordings made during development (not distributed)

Two real recordings of the Plausible Analytics snapshot exist only on the development machine; the first was extracted from the one real live run of 2026-12-14 (8 calls, 2 failed, PARTIAL, prompts never persisted) and the second recorded live on 2026-12-16 (10 calls, all 29 chunks, COMPLETE, prompts stored). They are listed here for the record, because the measurements elsewhere in these documents come from them.

Recorded values for the first of them: 14,604 prompt and 6,446 completion tokens over 6 successful calls, 2,597.6 s of model time (2,618 s wall-clock), CPU only (see [AI_DISCLOSURE.md](AI_DISCLOSURE.md)).

Recorded values for the second (full) run: 29,487 prompt and 11,167 completion tokens, 6,386 s of model time (6,389 s wall-clock), same model and digest, CPU only. Because it stored the prompts, replay verified the SHA-256 of every prompt the pipeline built against the recording: all 10 matched. That check ran locally with the private file on 2026-12-16; the same mechanism is exercised in the repository by `test_complete_recording_replays_through_default_settings_and_reproduces_its_outcome` on the synthetic fixture.

**Recorded analysis limits.** A recording made with a larger analysis budget than the default would select different chunks and batches. Fixtures therefore store `analysis_max_chars_per_run` (and, for new recordings, `analysis_max_chars_per_call`) in `recorded_with.parameters`, and a REPLAY run uses those values instead of the current settings, so the pipeline asks for the same calls the recording contains. This was found by a failing test (`REPLAY_RESPONSE_MISSING` when replaying the 100 000-character recording with the default 30 000-character budget) and fixed in `extract_claims`. Live runs always use the configured limits.

## Recording a new fixture

```
cd services/api
python ../../scripts/record_replay.py --snapshot <snapshot-id> --replay-id <id> \
       --analysis-budget-chars 100000 --hardware-note "<your hardware>"
```

It runs the **real** pipeline against the snapshot with a `RecordingLLMClient` that wraps the live client and records every call verbatim (prompt, input hash, raw output or error, usage, timings, retries). The fixture is written only when the run reaches `REVIEW_REQUIRED` with `COMPLETE` coverage (use `--allow-partial` to keep a partial run, labelled as such). Otherwise a `<id>.failed.json` diagnostic is written and the script exits non-zero. Nothing is ever edited by hand. CPU inference of all 29 chunks takes well over an hour; close memory-heavy applications first.

Extracting from an existing persisted run: `python scripts/extract_replay_from_db.py` (read-only; refuses on ambiguity).

A recording you make against pages you captured yourself stays on your machine unless you have the right to share those pages. Put it under `fixtures/<snapshot-id>/`; add the folder to `.gitignore` if it must not be committed (the repository already ignores `fixtures/plausible-analytics/`).

## Determinism (a bug found and fixed while building replay)

Windows' clock has about 15 ms granularity (96 distinct values in 200,000 reads). Claims created in one batch therefore often shared a `created_at`, and ties were broken by a **random UUID**. That made the auditor's `C1..Cn` aliases, and the `E#` numbers, differ from run to run for identical model output. Fix: claims now carry an explicit `ordinal` assigned in a deterministic order; sources are ordered by `collected_at, submitted_url, id`. The legacy fixture stores `claim_order` so the original auditor aliases map to the same claims. After the fix, replaying the original (private, undistributed) recording reproduced the original outcome exactly (28 valid / 4 invalid-source / 1 invalid-quote, 7 auditor rejections, 4 battlecard items kept, 2 quarantined). This is covered by `tests/test_replay.py`.

## Tests

`services/api/tests/test_replay.py` (24 tests; all run against the synthetic fixtures, none is skipped): fixture integrity and tamper detection, schema-incompatible and malformed fixtures, founder and snapshot mismatch, strict ordering/missing/unexpected calls, recorded-failure replay, recording round-trip with prompt-mismatch detection, **full pipeline replay with live LLM and fetcher replaced by objects that raise if touched**, determinism across repeated runs, partial-coverage acknowledgement, export labelling, `REPLAY_NOT_MEASURED`, challenge refusal, creation-time validation.
