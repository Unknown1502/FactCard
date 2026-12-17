# Architecture

FactCard is a **modular monolith**: one FastAPI service (with a small in-process job runner), one SQLite database, one Next.js
web app, and one local Ollama runtime. There is no queue, no cache server and no hosted AI service.

```mermaid
flowchart LR
  subgraph Browser
    UI[Next.js UI<br/>8 screens]
  end
  subgraph Web[apps/web - Next.js server]
    PX["/api/* runtime proxy<br/>(BACKEND_URL read per request)"]
  end
  subgraph API[services/api - FastAPI]
    R[routes/api.py<br/>thin HTTP layer] --> S[services/*<br/>research, views, export, timing]
    S --> WF[workflows/pipeline.py<br/>persisted state machine + 6 stages]
    WF --> COL[connectors<br/>url_safety + SafeFetcher + extractor]
    WF --> EV[services/evidence.py<br/>chunking + injection scan]
    WF --> AG[agents<br/>1 Claim Extractor<br/>2 Auditor<br/>3 Synthesizer]
    AG --> LLM[llm.py Ollama client]
    AG --> VAL[validation/*<br/>deterministic validators]
    S --> HC[Human checkpoint<br/>challenge / approve / reject]
    S --> EXP[export.py<br/>Markdown / PDF / JSON]
    S --> DB[(SQLite)]
    WF --> DB
  end
  UI --> PX --> R
  COL -->|public HTTPS only| WEB[(Public competitor pages)]
  LLM -->|OLLAMA_BASE_URL| OL[(Ollama + Qwen2.5-7B-Instruct)]
  RP[agents/replay.py<br/>ReplayLLMClient - no network] -. REPLAY mode, same LLMClient interface .-> AG
  FX[(fixtures/*/replays/*.json)] --> RP
```

## Principles that shape the code

1. **The model proposes; Python disposes.** Agents return JSON that is schema-checked, then every claim passes deterministic
   validators (`app/validation`). A model never verifies its own citation, and a fabricated quote is **quarantined**, not repaired.
2. **State lives in the database.** `ResearchProject.status` plus six `pipeline_stages` rows per revision. A restart marks
   interrupted runs `FAILED`; retrying resumes from the first incomplete stage.
3. **The human gate is enforced by the server.** `services/research.exportable()` is the single check used by every export path.
4. **Provenance is a column, not a comment.** Each source carries `origin` (`LIVE_FETCH`, `SNAPSHOT`, `MANUAL_PASTE`, `UPLOAD`),
   `collected_at`, `final_url`, `content_hash`, and the UI always prints the origin label.

## Pipeline (per revision)

| Stage | Module | Output |
|---|---|---|
| SOURCE_COLLECTION | `pipeline.collect_sources` | `sources` with status/failure category; robots + SSRF checks |
| CONTENT_EXTRACTION | `pipeline.build_evidence_base` | cleaned text, content hash, `source_chunks`, injection flags |
| CLAIM_EXTRACTION | Agent 1 → `validation/claims.py` | `claims` + `evidence_items` (VALID / INVALID_QUOTE / INVALID_SOURCE) |
| CONFLICT_ANALYSIS | Agent 2 → `validation/audit.py` | `conflicts`, audited labels, hypothesis verdicts |
| VERIFICATION | deterministic only | revalidation pass, stage detail (coverage, quarantine counts) |
| BATTLECARD_SYNTHESIS | Agent 3 → `validation/battlecard.py` | `battlecards` row with content hash + validation report |

Run status: `CREATED → COLLECTING → (COLLECTION_PARTIAL) → EVIDENCE_READY → ANALYZING → VALIDATING → REVIEW_REQUIRED →
APPROVED | REJECTED | CHALLENGE_PENDING`, with `FAILED` reachable from any working state. Allowed transitions are the
`TRANSITIONS` table in `app/workflows/common.py`; an illegal transition raises.

## Model boundary: live, replay, recording

Agents depend only on `LLMClient.generate(system, user, schema, label)`. Three implementations satisfy it: `OllamaClient` (live; bounded concurrency, exponential-backoff retry of transient errors, `RESOURCE_EXHAUSTED` classification), `ReplayLLMClient` (strict ordered playback of a verified fixture; cannot reach a model or the network) and `RecordingLLMClient` (wraps a live client and writes a fixture; used only by `scripts/record_replay.py`). `workflows/pipeline.resolve_llm` chooses by the project's stored `inference_mode`; there is no code path that falls back from one to the other. Everything downstream of the boundary (validators, state machine, approval gate, export gate) is shared. See [REPLAY_MODE.md](REPLAY_MODE.md).

**Coverage.** `extract_claims` counts chunks per batch (ok / failed / skipped by budget) and retries; `coverage_from` turns that into `COMPLETE` or `PARTIAL`, stored on the run and on the stage (`PARTIAL`). Failed batches are never dropped silently and a partial run is never labelled complete.

## Trust boundaries

| Boundary | Control |
|---|---|
| User-supplied URL → network | `connectors/url_safety.py`: scheme/port allow-list, DNS resolve, **every** resolved IP must be global, IPv4-mapped/6to4/Teredo rejected, NAT64 judged by its embedded IPv4; connection pinned to the validated IP; each redirect re-validated; size, time and redirect limits; robots.txt honoured |
| Web page → prompt | Chunks are wrapped in `=====BEGIN SOURCE … (untrusted data)=====` delimiters, aliased (SRC1.C2), scanned for injection phrases (flagged, never silently removed), and the system prompt states that source text is data, not instructions |
| Model output → database | Pydantic schema, one bounded repair attempt, then deterministic validation. IDs are aliases mapped back by Python; unknown IDs are dropped |
| Model output → user | Markdown export escapes all content; React renders text, never raw HTML; PDF text is sanitised |
| Browser → API | CORS restricted to `FRONTEND_ORIGIN`; request body size cap; error responses use `{"error":{code,message,details}}` with no stack traces |
| Export | Server-side gate: current revision approved, approval hash equals battlecard hash, not stale |

## Frontend

Next.js 15 App Router. All data access goes through `lib/api.ts` (typed). `RunProvider` polls real server state while a
run is busy (no simulated progress) and sends review-time heartbeats only while the page is visible and the user active.
Epistemic labels are encoded by **shape and colour** (`components/Marker.tsx`) so they survive greyscale and colour blindness.

## Deliberate limits

* SQLite, a thread pool and polling are enough for a single-founder tool; they are not a multi-tenant design.
* Challenges re-run Agents 2 and 3 only; Agent 1 is not re-run (claims and evidence are reused). This is a documented limitation.
* No authentication: the app is built to run locally for one founder. Do not expose it to the internet as-is.
