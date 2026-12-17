# Implementation Plan

Derived from `docs/REPOSITORY_AUDIT.md`. Greenfield build against the kit specification.

## Stack (as built)

- **API**: Python 3.11, FastAPI, Pydantic v2, SQLAlchemy 2, SQLite, httpx, BeautifulSoup4, trafilatura, fpdf2 (PDF export).
- **Web**: Next.js (App Router), React, TypeScript, Tailwind CSS, Vitest + Testing Library.
- **AI runtime**: Ollama (local), default `qwen2.5:7b-instruct`, configurable via env. Strict JSON-schema constrained output.
- **Infra**: Docker Compose (api, web, ollama), `.env.example`.

## Milestones, dependencies, acceptance criteria

| # | Milestone | Depends on | Acceptance criteria | Tests |
|---|---|---|---|---|
| 0 | Repository audit | – | `REPOSITORY_AUDIT.md`, this plan, `BUILD_STATUS.md` exist | – |
| 1 | Foundation | 0 | API boots, `/api/v1/health` returns, DB tables created idempotently, config centralised, web app builds | pytest smoke, `next build` |
| 2 | Real data collection | 1 | Safe fetch with SSRF/redirect/size/timeout/robots guards; text extraction; source persisted with provenance; paste/upload fallback with distinct origin | unit tests: URL validation, SSRF, redirects, size, extraction |
| 3 | Evidence engine | 2 | Stable chunks, content hashes, text normalisation with offset mapping, duplicate detection, injection flagging | unit tests |
| 4 | AI runtime | 1 | Ollama client with health check, model-presence check, streaming, schema-constrained output, one bounded repair, real token counts recorded; clear errors when Ollama/model missing | unit tests with fake server; live smoke when Ollama installed |
| 5 | Agents | 3,4 | Claim extractor, contradiction auditor, battlecard synthesizer with separate prompts/schemas; orchestrated by a persisted state machine in background threads | unit + integration with fake LLM |
| 6 | Deterministic validation | 3,5 | Source, quote, evidence, classification, conflict, battlecard validators; invalid claims quarantined, never repaired | one test module per validator |
| 7 | Human checkpoint | 5,6 | Claim review actions, natural-language challenge → new revision → re-analysis → re-validation; original vs revised diff; approval bound to revision; export gate in backend | integration tests |
| 8 | Frontend | 7 | 8 product screens wired to real API; loading/empty/error states; keyboard accessible | Vitest component tests, browser smoke |
| 9 | Battlecard + reporting | 7 | Markdown/PDF/JSON export after approval only; time report with honest baseline handling | unit + API tests |
| 10 | Testing & security | all | Full suite green; SSRF/injection/markdown-escape tests | pytest, vitest |
| 11 | Deployment & demo | all | Dockerfiles, compose, README verified; source-linked snapshot mode with real captured pages; demo scenario | `docker compose config`, scripted run |
| 12 | Final audit | all | Checklist from the master prompt re-verified against running software | – |

## Scope guards

- Not built (P2 in the kit): scheduled monitoring, browser extension, CRM, automated outreach, large review-site scraping, multi-user accounts.
- Optional community connectors (HN/GitHub) are cut-line items; they are built only if all P0 items are verified.
- No external email/publishing/payment/messaging action exists anywhere in the product.

## Risks tracked

- CPU-only inference is slow → source text is chunked and batched per call; generation timeout is configurable; UI shows real task states, never fake percentages.
- Docker daemon not running locally → compose syntax validated; full `up` flagged as unverified if it cannot be run.
