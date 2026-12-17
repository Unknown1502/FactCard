# Time-saved report: methodology

The product reports time honestly or not at all. This file defines what is measured and what is claimed. Measured results from real
runs are recorded in [BUILD_STATUS.md](BUILD_STATUS.md) and [AI_DISCLOSURE.md](AI_DISCLOSURE.md); none are invented here.

## What is measured (assisted workflow)
| Component | How |
|---|---|
| Collection | Wall-clock of the source-collection stage (`time_metrics.COLLECTION`) |
| Agent processing | Wall-clock of the analysis stages, with model-inference seconds shown separately (`AGENT_PROCESSING`, `agent_runs.duration_ms`) |
| Human review | **Active** time only. The page sends a heartbeat every 15 s while it is visible *and* the founder interacted in the last 45 s; the server adds at most 60 s per heartbeat gap. Idle tabs add nothing. |
| Total | Collection + agent processing + active review. Wall-clock between creation and approval is shown separately. |

## Baseline (the manual comparison)
| Kind | Meaning | Label shown |
|---|---|---|
| `MEASURED` | The founder timed the manual process with a stopwatch and entered it | "Measured manual baseline" |
| `ESTIMATED` | The founder's guess | "Estimated manual baseline (not timed)" |
| none | Nothing recorded | **"Baseline not recorded"** — no saving, no percentage |

Measured and estimated numbers are never mixed or averaged. A saving is shown only when a baseline exists **and** the workflow is
approved (complete); before that the status is `WORKFLOW_INCOMPLETE`. `saving = baseline − assisted total`; if negative, the report
says the assisted run was slower.

## Replayed runs
If a project replays recorded model output (`inference_mode = REPLAY`), no model time was spent in that session, so the report returns `REPLAY_NOT_MEASURED` and calculates **no saving or percentage**. Durations stored on replayed calls are the original recorded values and are labelled as such; they are not presented as time spent now, and they are not used to compute a saving. Collection and active human-review time are still measured as usual.

## Not claimed
- No "hours saved" figure exists in this repository. Any number you see comes from a run on your machine.
- CPU-only local inference is slow; the report shows model time explicitly so that cost is visible.
