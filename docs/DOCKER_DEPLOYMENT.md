# Docker deployment

## Verification status (read this first)

| Item | Status |
|---|---|
| `docker compose config` (default and `bundled-ollama` profile) | **Verified** (static validation on Docker CLI 29.7.2 / Compose v5.5.0) |
| Image build (`api`, `web`) | **Blocked by environment: not run** |
| Container start, health checks, API↔web connectivity, DB init in a container, stop/restart persistence | **Blocked by environment: not run** |
| Container → host Ollama connectivity | **Blocked by environment: not run** |

Nothing in this document about running containers has been observed on this machine. The Dockerfiles and compose file were written and statically validated; they have never been built or started here. Treat them as **implemented, not tested**.

### Why it was blocked (diagnosed on the development machine, Windows 11 Home)

- `docker --version` and `docker compose version` work, but `docker info` cannot reach a daemon (`dockerDesktopLinuxEngine` pipe absent).
- Docker Desktop is not installed at its default path (`C:\Program Files\Docker\Docker\Docker Desktop.exe` does not exist); only the CLI and a stopped `docker-desktop` WSL distribution remain.
- `wsl --status` reports: *WSL2 is not supported with your current machine configuration. Please enable the "Virtual Machine Platform" optional component and ensure virtualization is enabled in the BIOS.*
- `Win32_Processor.VirtualizationFirmwareEnabled` is `False`.

Fixing this changes machine configuration (an optional Windows component, possibly firmware settings) and needs administrator rights and a reboot, so it was **not** attempted without the owner's go-ahead.

### Steps to unblock (run by the machine's owner)

1. Enable virtualization in the firmware/BIOS (Intel VT-x / AMD-V, often "SVM Mode").
2. In an **administrator** PowerShell: `wsl.exe --install --no-distribution`, then reboot. (Equivalent: enable "Virtual Machine Platform" in *Windows Features*.)
3. Install or repair Docker Desktop and start it; wait until `docker info` prints a `Server:` section.
4. Run the commands under "Start" below and fill in the real results in `docs/TEST_RESULTS.md`.

## Topology: where does the model run?

Inside a container, `localhost` is the container itself, not your machine. The api therefore never assumes `localhost:11434`; it uses `OLLAMA_BASE_URL`, which Compose sets explicitly.

### A. Host-managed Ollama (default, recommended on a CPU laptop)

Ollama runs on the host as it already does for development. The model you pulled once is reused: **no second download, no second copy of 4.7 GB**.

```
ollama pull qwen2.5:7b-instruct        # once, on the host (already done on the dev machine)
docker compose up --build
```

`OLLAMA_BASE_URL` defaults to `http://host.docker.internal:11434`; `extra_hosts: host.docker.internal:host-gateway` makes that name resolve on Linux engines as well (Docker Desktop defines it already).

Caveats (not verified here): on a Linux engine the host's Ollama must listen on an address the container can reach (for example `OLLAMA_HOST=0.0.0.0:11434`, firewalled from your LAN), because it is reached via the docker bridge, not the host's loopback. On Docker Desktop for Windows/macOS, host loopback services are reachable through `host.docker.internal`.

### B. Ollama in a container (self-contained)

```
export OLLAMA_BASE_URL=http://ollama:11434            # PowerShell: $env:OLLAMA_BASE_URL = "http://ollama:11434"
docker compose --profile bundled-ollama up --build
docker compose --profile bundled-ollama run --rm ollama-pull     # once; downloads ~4.7 GB into the volume
```

The `ollama` service has **no published port**. Only the `api` container can reach it (compose network). Models live in the `ollama-models` volume and survive `down`.

To avoid downloading again, point the service at the folder the host's Ollama already uses, instead of the named volume:

```
OLLAMA_MODELS_SOURCE=C:/Users/<you>/.ollama
```

(Do not run host Ollama and the containerised one on the same folder at the same time.)

GPU passthrough is not configured; the project is designed for CPU-only machines.

## Start, check, stop

```
docker compose up --build -d
docker compose ps                         # api and web should become "healthy"
curl http://127.0.0.1:8000/api/v1/health  # {"status":"ok"...}
curl http://127.0.0.1:8000/api/v1/runtime # shows whether the model is reachable from the container
open http://127.0.0.1:3000
docker compose logs -f api
docker compose stop && docker compose start     # data persists in the factcard-data volume
docker compose down                             # keeps volumes;  `down -v` deletes the database (and bundled model)
```

If `/runtime` reports the model unreachable, the app still starts and says so; a `LIVE` run fails with an actionable message rather than fabricating output. Replay (`docs/REPLAY_MODE.md`) works without any model.

## Design choices

- **Ports** are bound to `127.0.0.1` only. Put a reverse proxy with authentication in front for anything beyond a single-user machine; FactCard has no user accounts (see `docs/RESPONSIBLE_AI.md`).
- **Ollama and any admin endpoint are never published** by this compose file.
- **Health**: the api image has a `HEALTHCHECK` on `/api/v1/health`; `web` waits for `api` to be healthy; `web` has its own HTTP healthcheck.
- **Persistence**: SQLite lives on the `factcard-data` volume (`/srv/data/factcard.db`), created and migrated on first start (`app/db/init.py`).
- **Runtime proxy**: the web image reads `BACKEND_URL` at request time, so the same image works anywhere. It is `http://api:8000` in Compose.
- **Non-root** users in both images; fixtures are baked into the api image (`/srv/fixtures`).
- Known: the images are not pinned by digest; `ollama/ollama:latest` should be pinned for a reproducible release.

See also `docs/DEPLOYMENT.md` (non-Docker setup).
