<div align="center">

# FactCard

**Evidence-graded competitive intelligence for founders.**
Turn public competitor pages into a source-linked sales battlecard that a human has explicitly approved.

*Models propose. Deterministic Python verifies every quotation. Nothing is exported until you approve the current revision.*

</div>

---

## Contents

[Why FactCard](#why-factcard) · [How it works](#how-it-works) · [Architecture](#architecture) · [The pipeline](#the-pipeline) · [Human approval gate](#human-approval-gate) · [Run lifecycle](#run-lifecycle) · [Evidence grades](#evidence-grades) · [Model boundary](#model-boundary-live-replay-recording) · [Quick start](#quick-start) · [Snapshot mode](#try-it-without-competitor-urls-snapshot-mode) · [Tests](#tests) · [Docs](#documentation) · [Layout](#repository-layout) · [Limits](#limits-worth-knowing)

## Why FactCard

A founder preparing for a sales call usually reads a competitor's pricing, docs and FAQ pages and writes down what matters. LLMs can speed this up, but they invent quotes, treat "contact us" as a price, and sound equally confident about facts and guesses. FactCard keeps the speed and removes the blind trust:

| Principle | What it means in practice |
|---|---|
| **Local models only** | Runs on open-weight models through [Ollama](https://ollama.com) (default `qwen2.5:7b-instruct`). No paid or hosted AI API. See [AI disclosure](docs/AI_DISCLOSURE.md). |
| **Every quote is verified** | A claim is shown as verified only if its quote is an exact slice of the stored source text. A fabricated quote is **quarantined**, never "repaired". |
| **Graded, not just stated** | Each claim carries an evidence grade, drawn by shape *and* colour so it survives greyscale and colour blindness. |
| **Server-enforced human gate** | Export is refused (HTTP 403) unless the *current* revision is approved and the approval is bound to the battlecard's content hash. |
| **Honest time saved** | Measured and estimated baselines are never mixed. No baseline means "Baseline not recorded", not an invented number. |

## How it works

```mermaid
flowchart LR
    A["1. Add competitor URLs<br/>or paste / upload text"] --> B["2. Collect and clean pages<br/>public HTTPS only"]
    B --> C["3. Extract claims<br/>with verbatim quotes"]
    C --> D["4. Verify quotes<br/>quarantine fabrications"]
    D --> E["5. Find conflicts<br/>between claims"]
    E --> F["6. Draft battlecard"]
    F --> G{"7. Founder review"}
    G -- "challenge" --> C2["New revision<br/>re-audit and re-synthesize"]
    C2 --> G
    G -- "reject" --> X(["Rejected"])
    G -- "approve" --> H["8. Export<br/>Markdown, PDF, JSON"]

    classDef model fill:#fff4d6,stroke:#b7791f,color:#000
    classDef code fill:#e3f2fd,stroke:#1565c0,color:#000
    classDef human fill:#e8f5e9,stroke:#2e7d32,color:#000
    class C,E,F,C2 model
    class B,D,H code
    class A,G human
```

<sub>Yellow = a local model proposes. Blue = deterministic code. Green = a human decides.</sub>

## Architecture

FactCard is a **modular monolith**: one FastAPI service with an in-process job runner, one SQLite database, one Next.js app and one local Ollama runtime. There is no queue, no cache server and no hosted AI service.

```mermaid
flowchart LR
    subgraph Browser
        UI["Next.js UI"]
    end
    subgraph Web["apps/web - Next.js server"]
        PX["/api/* runtime proxy<br/>BACKEND_URL read per request"]
    end
    subgraph API["services/api - FastAPI"]
        R["routes/api.py<br/>thin HTTP layer"] --> S["services/*<br/>research, views, export, timing"]
        S --> WF["workflows/pipeline.py<br/>persisted state machine, 6 stages"]
        WF --> COL["connectors<br/>url_safety, SafeFetcher, extractor"]
        WF --> EV["services/evidence.py<br/>chunking and injection scan"]
        WF --> AG["agents<br/>1 Claim Extractor<br/>2 Auditor<br/>3 Synthesizer"]
        AG --> LLM["llm.py<br/>Ollama client"]
        AG --> VAL["validation/*<br/>deterministic validators"]
        S --> HC["Human checkpoint<br/>challenge, approve, reject"]
        S --> EXP["export.py<br/>Markdown, PDF, JSON"]
        S --> DB[("SQLite")]
        WF --> DB
    end
    UI --> PX --> R
    COL -->|"public HTTPS only"| WEB[("Public competitor pages")]
    LLM -->|"OLLAMA_BASE_URL"| OL[("Ollama + Qwen2.5-7B-Instruct")]
    RP["agents/replay.py<br/>ReplayLLMClient, no network"] -. "REPLAY mode<br/>same LLMClient interface" .-> AG
    FX[("fixtures/*/replays/*.json")] --> RP
```

Full write-up, including the trust-boundary table: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## The pipeline

Each revision runs six persisted stages. A restart marks an interrupted run `FAILED`; retrying resumes from the first incomplete stage.

```mermaid
flowchart TD
    S1["1. SOURCE_COLLECTION<br/>SSRF checks, robots.txt, size and time limits"]
    S2["2. CONTENT_EXTRACTION<br/>clean text, content hash, chunks, injection flags"]
    S3["3. CLAIM_EXTRACTION<br/>Agent 1 proposes claims with quotes"]
    V1{{"validation/claims.py<br/>is the quote an exact slice of the source?"}}
    Q[["Quarantined<br/>INVALID_QUOTE or INVALID_SOURCE<br/>kept for audit, never shown as verified"]]
    S4["4. CONFLICT_ANALYSIS<br/>Agent 2 audits claims, finds conflicts"]
    V2{{"validation/audit.py<br/>conflict needs 2 or more claims, no upgrades"}}
    S5["5. VERIFICATION<br/>deterministic re-validation pass, coverage report"]
    S6["6. BATTLECARD_SYNTHESIS<br/>Agent 3 drafts the battlecard"]
    V3{{"validation/battlecard.py<br/>no unsupported figures"}}
    OUT[("Battlecard row<br/>content hash and validation report")]

    S1 --> S2 --> S3 --> V1
    V1 -- "VALID" --> S4
    V1 -- "invalid" --> Q
    S4 --> V2 --> S5 --> S6 --> V3 --> OUT

    classDef model fill:#fff4d6,stroke:#b7791f,color:#000
    classDef code fill:#e3f2fd,stroke:#1565c0,color:#000
    classDef bad fill:#fdecea,stroke:#c62828,color:#000
    class S3,S4,S6 model
    class S1,S2,S5,V1,V2,V3 code
    class Q bad
```

Source text is treated as **untrusted data**: chunks are wrapped in delimiters, scanned for prompt-injection phrases (flagged, never silently removed), and models only ever see aliases such as `SRC1.C2` that Python maps back.

## Human approval gate

The export gate lives on the server (`services/research.exportable()`), so no client can bypass it.

```mermaid
sequenceDiagram
    autonumber
    actor F as Founder
    participant UI as Web UI
    participant API as FastAPI
    participant DB as SQLite

    API->>DB: Save battlecard revision N with content hash
    F->>UI: Review evidence, conflicts, battlecard
    UI->>API: Heartbeat while the page is visible and active
    Note over API: Review time is counted, never simulated

    alt Founder challenges a claim
        F->>UI: Challenge
        UI->>API: POST /challenges
        API->>DB: Re-run Agents 2 and 3 as revision N+1
        Note over API,DB: Earlier revisions are kept and comparable
    else Founder approves
        F->>UI: Approve
        UI->>API: POST /approve
        API->>DB: Store approval bound to revision N and its hash
    end

    F->>UI: Export
    UI->>API: GET /export
    API->>DB: Check status, stale flag, approval, hash
    alt All checks pass
        API-->>UI: 200 Markdown, PDF or JSON
    else Anything changed since approval
        API-->>UI: 403 EXPORT_LOCKED
    end
```

An export is allowed only when **all** of these hold:

1. The run status is `APPROVED`.
2. The analysis is not stale (review decisions have not changed since it ran).
3. A non-invalidated approval exists for the **current** revision.
4. The stored battlecard hash equals the approval's hash, and recomputing the hash from the content gives the same value.

## Run lifecycle

Allowed transitions come from the `TRANSITIONS` table in [`workflows/common.py`](services/api/app/workflows/common.py); an illegal transition raises.

```mermaid
stateDiagram-v2
    [*] --> CREATED
    CREATED --> COLLECTING
    COLLECTING --> COLLECTION_PARTIAL
    COLLECTING --> EVIDENCE_READY
    COLLECTION_PARTIAL --> EVIDENCE_READY
    EVIDENCE_READY --> ANALYZING
    ANALYZING --> VALIDATING
    VALIDATING --> ANALYZING: retry
    VALIDATING --> REVIEW_REQUIRED
    REVIEW_REQUIRED --> APPROVED
    REVIEW_REQUIRED --> REJECTED
    REVIEW_REQUIRED --> CHALLENGE_PENDING
    CHALLENGE_PENDING --> ANALYZING: new revision
    APPROVED --> REVIEW_REQUIRED: review decisions changed
    APPROVED --> CHALLENGE_PENDING
    REJECTED --> CHALLENGE_PENDING
    REJECTED --> COLLECTING: start over
    FAILED --> COLLECTING: retry
    FAILED --> ANALYZING: resume
    FAILED --> CHALLENGE_PENDING

    note right of FAILED
        FAILED is reachable from every
        working state except
        REVIEW_REQUIRED, APPROVED, REJECTED
    end note
```

## Evidence grades

| Grade | Meaning |
|---|---|
| `SOURCE_STATED` | The source says it directly; the verbatim quote is attached. |
| `INFERENCE` | A reasonable reading, not stated outright. Labelled as such. |
| `CONFLICT` | Two or more claims about the same competitor contradict each other. |
| `INSUFFICIENT_EVIDENCE` | Not enough to say. Pricing without an amount lands here, not as a price. |
| `OUTDATED_SOURCE` | The source looks old enough that the claim may no longer hold. |

Every source also carries its **origin** (`LIVE_FETCH`, `SNAPSHOT`, `MANUAL_PASTE`, `UPLOAD`), collection time, final URL and content hash, and the UI always prints it.

## Model boundary: live, replay, recording

Agents depend only on `LLMClient.generate(...)`. Three implementations satisfy it, and a run's stored `inference_mode` picks one. There is no path that silently falls back from one to another.

```mermaid
flowchart LR
    AG["Agents 1, 2, 3"] --> IF{{"LLMClient interface"}}
    IF --> L["OllamaClient<br/>live: bounded concurrency,<br/>backoff retries"]
    IF --> RP["ReplayLLMClient<br/>strict ordered playback,<br/>no model, no network"]
    IF --> RC["RecordingLLMClient<br/>wraps a live client,<br/>writes a fixture"]
    L --> OL[("Ollama")]
    RP --> FX[("Verified fixture")]
    RC --> OL
    RC --> FX2[("New fixture")]
    IF -.-> SHARED["Shared downstream:<br/>validators, state machine,<br/>approval gate, export gate"]
```

Details: [docs/REPLAY_MODE.md](docs/REPLAY_MODE.md).

## Data model

SQLite via SQLAlchemy 2. Source of truth: [`db/models.py`](services/api/app/db/models.py); table-by-table notes in [docs/DATA_MODEL.md](docs/DATA_MODEL.md).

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

## Quick start

**Prerequisites:** Python 3.11+, Node.js, and [Ollama](https://ollama.com).

```bash
# 1. model runtime
ollama pull qwen2.5:7b-instruct

# 2. backend
cd services/api
python -m venv .venv && . .venv/Scripts/activate      # Linux/macOS: . .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --port 8000

# 3. frontend (new terminal)
cd apps/web
npm ci
BACKEND_URL=http://127.0.0.1:8000 npm run dev          # open http://localhost:3000
```

* Docker: [docs/DOCKER_DEPLOYMENT.md](docs/DOCKER_DEPLOYMENT.md) (host-managed or bundled Ollama). **Not yet built or started on the development machine**; see its status table.
* Non-Docker setup and troubleshooting: [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).
* CPU inference is slow; a full live run over a handful of pages can take a long time without a GPU.

## Try it without competitor URLs: snapshot mode

Choose **Replay a captured snapshot** on the setup page. The bundled snapshot (`fixtures/synthetic-acme`) contains five **invented** pages for a made-up competitor, "Acme Analytics (synthetic example)", and the founder product is fictional too. Nothing in it is real research, and every screen and export says so. Your own captured snapshots are labelled "Captured snapshot (not a live fetch)". The real-page snapshot used during development is not distributed; see [docs/FIXTURES.md](docs/FIXTURES.md).

| Mode | Pages come from | Model |
|---|---|---|
| Live | The public web | Local Ollama |
| Snapshot | A captured or synthetic snapshot | Local Ollama |
| Snapshot + replay | A captured or synthetic snapshot | **None**: a recorded run is replayed. The bundled recordings are scripted synthetic responses, not model output. The same verification, approval and export code applies, and every screen and export says it is a replay. |

To capture your own snapshot: `scripts/capture_snapshot.py`.

## Tests

```bash
cd services/api && pytest -q                                   # backend: unit, validators, security, integration (fake model)
cd apps/web && npm test && npm run typecheck && npm run build # frontend
cd apps/web && npx playwright install chromium && npm run e2e  # browser tests; needs the build above, and the backend venv's
                                                               # python in FACTCARD_PYTHON
```

| Suite | Result recorded 2026-12-17 |
|---|---|
| Backend `pytest` | 149 passed |
| Frontend `vitest` | 29 passed |
| `tsc --noEmit` and `next build` | clean / succeeds |
| Playwright (Chromium) | 23 passed |

The integration and browser suites use a **fake model**: they prove the plumbing and the validators, not model quality. Details and caveats: [docs/TESTING.md](docs/TESTING.md), [docs/TEST_RESULTS.md](docs/TEST_RESULTS.md), [docs/BUILD_STATUS.md](docs/BUILD_STATUS.md).

## Documentation

| Topic | Documents |
|---|---|
| Product | [Product brief](docs/PRODUCT_BRIEF.md) · [Implementation plan](docs/IMPLEMENTATION_PLAN.md) |
| Design | [Architecture](docs/ARCHITECTURE.md) · [API](docs/API.md) · [Data model](docs/DATA_MODEL.md) |
| Responsible AI | [AI disclosure](docs/AI_DISCLOSURE.md) · [Human judgment](docs/HUMAN_JUDGMENT.md) · [Responsible AI](docs/RESPONSIBLE_AI.md) · [Time-saved methodology](docs/TIME_SAVED_REPORT.md) |
| Running it | [Deployment](docs/DEPLOYMENT.md) · [Docker](docs/DOCKER_DEPLOYMENT.md) · [Replay mode](docs/REPLAY_MODE.md) · [Fixtures](docs/FIXTURES.md) |
| Quality | [Testing](docs/TESTING.md) · [Test results](docs/TEST_RESULTS.md) · [Release audit](docs/RELEASE_AUDIT.md) · [Repository audit](docs/REPOSITORY_AUDIT.md) · [Build status](docs/BUILD_STATUS.md) |

## Repository layout

```text
apps/web/        Next.js UI + Vitest tests + Playwright browser tests (e2e/)
services/api/    FastAPI app
  app/connectors/    URL safety, safe fetcher, text extractor
  app/agents/        claim extractor, auditor, synthesizer, LLM clients, replay
  app/validation/    deterministic validators for claims, audit and battlecard
  app/workflows/     persisted pipeline and run state machine
  app/services/      research, evidence, export, timing, views
  app/routes/        thin HTTP layer
  app/db/            SQLAlchemy models, init and migrations
  tests/             unit, security and integration tests
fixtures/        synthetic example snapshot and replays (generated by scripts/build_synthetic_fixtures.py)
scripts/         capture_snapshot.py, record_replay.py, extract_replay_from_db.py, build_synthetic_fixtures.py
docs/            all documentation
```

## Limits worth knowing

* **Single user, no authentication.** Bind to localhost; do not expose it to the internet as-is.
* **CPU inference is slow.** A GPU helps a lot.
* **A challenge re-runs the auditor and synthesizer** on existing claims. It does not re-extract claims or fetch new pages.
* **JavaScript-only pages** are not rendered; use paste or upload for them.
* Tests ran on Windows with Chromium only; Linux and macOS were not exercised, and Docker images were never built on the development machine.
