# Repository Audit (Milestone 0)

Audit date: 2026-12-14. Workspace: `factcard_build_kit/` (not a git repository at audit time). The starter kit described below is **not part of the public repository** (it is outdated and was excluded from the release); the table documents what was found at the start.

## 1. What exists

The workspace contained **only a specification kit**, no application code:

| Path | Content |
|---|---|
| `factcard_build_kit/00_…11_*.md` | Product brief, scope, architecture, data model, agent contracts, API contracts, UI spec, Equal-Access plan, demo plan, test plan, risks |
| `factcard_build_kit/prompts/00…10_*.md` | Ten staged prompts for a coding agent |
| `factcard_build_kit/docs/*.md` | Draft templates: Responsible AI, Human Judgment, AI Disclosure, Time-Saved Report, Devpost, Demo script |
| `factcard_build_kit/.env.example` | Five non-secret variables (Ollama URL/model, DB URL, frontend origin, app mode) |

The kit states of itself: *"a build specification, not a claim that the application has already been implemented or tested."*

## 2. Classification

| Question | Answer |
|---|---|
| Functional code | None |
| Incomplete code | None |
| Broken code | None |
| Existing frameworks / manifests / DB models / APIs / tests / UI components | None |
| Git state | Not a repository; no uncommitted work to protect |
| Reusable | Kit documents (architecture, data model, agent prompts, API contract, UI spec). Used as the **specification**, left untouched in `factcard_build_kit/factcard_build_kit/` |
| To implement | Everything: backend, frontend, validators, agents, docs, Docker, tests, fixtures |

## 3. Environment findings (this machine)

| Item | Finding | Consequence |
|---|---|---|
| Python | 3.11.1 | OK (FastAPI/SQLAlchemy 2) |
| Node / npm | v26.15.0 / 11.5.2 | OK for Next.js |
| Docker | CLI 29.7.2 present, **daemon not running** at audit time | `docker compose config` can be validated; `up` cannot be verified until Docker Desktop is started |
| Ollama | **Not installed**; no models | Must be installed and a model pulled before live inference can be verified (see BUILD_STATUS) |
| GPU | Intel Iris Xe only (no CUDA) | Qwen2.5-7B runs on CPU; expect slow generation. Timeouts and call-batching must account for this |
| RAM | ~19.7 GB | 7B Q4 model (~4.7 GB) fits |
| Disk | ~19 GB free | Enough for Ollama + model |
| Network | Outbound HTTPS works | Live fetch of public pages is possible |
| Location | Inside OneDrive Desktop | `node_modules` will be synced by OneDrive; Python venv is kept **outside** the tree |

## 4. Decisions taken from the audit

1. **Spec adaptation.** The kit prescribes `/api/v1/research-runs/...`; the master prompt lists `/api/research/...`. The kit paths are kept (the master prompt allows adapting names) and the mapping is documented in `docs/API.md`.
2. **Repository layout** follows `03_ARCHITECTURE.md`: `apps/web`, `services/api`, `docs`, `fixtures`, `scripts`.
3. **Modular monolith** with a deterministic state machine; three bounded LLM roles; no autonomous tool-using agents.
4. **Prompt data flow** uses short aliases (`SRC1`, `SRC1.C2`) in prompts and maps them back deterministically, so a small local model never has to copy UUIDs.
5. **No paid inference** anywhere in the runtime path (Equal Access policy).
6. Docker daemon unavailability is treated as an environment limitation to be reported honestly, not worked around by claiming Docker was tested.
