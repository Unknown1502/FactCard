# Deployment and local setup

FactCard is a local-first tool for one founder. No hosted deployment URL is claimed; none exists for this repository.

## Requirements
| | Version used in development |
|---|---|
| Python | 3.11 |
| Node.js | 22+ (developed on 26), npm 11 |
| Ollama | 0.40+ |
| Model | `qwen2.5:7b-instruct` (~4.7 GB download, ~6 GB RAM when loaded) |
| Docker (optional) | Compose v2 |

CPU-only inference works but is slow (minutes per model call). A GPU supported by Ollama makes it much faster.

## A. Run without Docker (verified path)

```bash
# 1. Model runtime
ollama serve                      # often already running after installing Ollama
ollama pull qwen2.5:7b-instruct

# 2. Backend  (from services/api)
python -m venv .venv && . .venv/Scripts/activate      # Windows Git Bash; use .venv/bin/activate on macOS/Linux
pip install -r requirements.txt
python -m app.db.init
uvicorn app.main:app --port 8000

# 3. Frontend (from apps/web, second terminal)
npm ci
BACKEND_URL=http://127.0.0.1:8000 npm run dev          # http://localhost:3000
```
PowerShell: `$env:BACKEND_URL="http://127.0.0.1:8000"; npm run dev`.

Production build of the web app: `npm run build` then `npm start` (standalone output is used by the Dockerfile).

## B. Docker Compose

```bash
cp .env.example .env              # optional; defaults work
docker compose build
docker compose --profile setup run --rm ollama-pull   # one-off model download into the ollama-models volume
docker compose up                 # web :3000, api :8000, ollama :11434 (all bound to 127.0.0.1)
```
Status of verification: `docker compose config` validates this file. See [BUILD_STATUS.md](BUILD_STATUS.md) for whether `docker compose up`
was exercised on the build machine (the Docker daemon was not running there).

Ollama in Docker runs on CPU unless you add GPU settings for your platform (not included).

## Configuration
All settings are environment variables listed in [`.env.example`](../.env.example). There are **no secrets**: no API keys exist.
Notable: `OLLAMA_MODEL`, `OLLAMA_TIMEOUT_SECONDS` (per model call, default 1800 s), `OLLAMA_NUM_CTX` (8192), `FRONTEND_ORIGIN` (CORS), `BACKEND_URL` (proxy target).

## Data
SQLite file at `DATABASE_URL` (Docker: volume `factcard-data`). Back it up by copying the file while the API is stopped. Deleting it
resets the app. Snapshots live in `fixtures/`.

## Security notes for operators
- There is no login. Bind to localhost (the compose file does) and do not expose the ports to a network.
- The fetcher refuses private, loopback, link-local and metadata addresses and will not follow redirects into them.
- Run behind a reverse proxy with authentication if you must share it.

## Troubleshooting
| Symptom | Fix |
|---|---|
| Run fails `OLLAMA_UNREACHABLE` | Start Ollama; check `OLLAMA_BASE_URL`. Press **Retry**: the run resumes from the failed stage. |
| `MODEL_NOT_FOUND` | `ollama pull qwen2.5:7b-instruct` (or set `OLLAMA_MODEL` to a model you have). |
| `TIMEOUT` | CPU is slow; raise `OLLAMA_TIMEOUT_SECONDS`, reduce sources, or use a smaller/faster model. |
| Page won't fetch (403/robots/JS-only) | Paste or upload the page text; it is labelled as manual. |
| UI shows "API not reachable" | Backend not running or `BACKEND_URL` wrong. |
