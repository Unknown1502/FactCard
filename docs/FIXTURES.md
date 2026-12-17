# Fixtures: what ships, what does not, and why

## What the repository ships

`fixtures/synthetic-acme/` is the only snapshot in the repository. It is **synthetic**:

- five pages (`01_product.txt` ... `05_security.txt`) for an invented competitor, "Acme Analytics (synthetic example)". They were written for FactCard's tests and demos. Every file says so in its first lines. The URLs use the reserved `.test` domain (`https://acme.test/...`), so none points at a real website;
- `manifest.json`, built from those files by `scripts/build_synthetic_fixtures.py`. It carries `"synthetic": true`, and the capture date is the date the pages were written. They were never captured from a website;
- two replay recordings in `replays/`: `synthetic-complete.json` (7 calls, COMPLETE, prompts recorded) and `synthetic-partial.json` (11 calls, two scripted failures, PARTIAL, prompts omitted).

The recordings are **not output of a model**. The same deterministic scripted responder the test-suite uses answers the real pipeline's prompts, and `RecordingLLMClient` records the calls exactly as it does for a real model. Consequences, all deliberate:

- tokens and timings are `null` (nothing was measured), the provider is `synthetic_scripted`, and the model name is `synthetic-scripted-responses`;
- `origin.kind` is `SYNTHETIC_SCRIPTED`, and every screen and export labels the project "Synthetic example, not real research";
- the scripted responses include deliberate defects (an invented quote, a ghost source, a conflict citing a claim that does not exist, a page that tries to instruct the reader), so you can watch the real validators reject them.

Rebuild or verify them with:

```
python scripts/build_synthetic_fixtures.py --write     # rewrite fixtures/synthetic-acme
python scripts/build_synthetic_fixtures.py --check     # exit 1 if the committed files differ from a fresh build
```

A test (`test_committed_synthetic_fixtures_are_exactly_what_the_generator_builds`) does the same check. If you change a prompt, a validator or a page, regenerate the fixtures and commit them with the change.

## What does not ship, and why

During development a real snapshot of five Plausible Analytics pages was captured, and two real recordings were made on it (one extracted from the first live run, one recorded live over all 29 chunks). They are **withheld from the public repository**:

- Plausible's terms of service reserve the look and feel of its service ("all rights reserved"), and no licence covering the text of its website or documentation was found. Its AGPLv3 licence covers its software, not its website text, and its trademark page grants only limited uses;
- the snapshot files hold about 37.6k characters of page text verbatim, and the full recording embeds about 108k characters of it in its prompts and quotes it in its outputs.

The files remain on the developer's machine, listed in `.gitignore` under `/fixtures/plausible-analytics/`. The measurements in `AI_DISCLOSURE.md`, `TEST_RESULTS.md` and `REPLAY_MODE.md` come from them. If you want to reproduce such a run, capture pages you are allowed to use with `scripts/capture_snapshot.py`, then record with `scripts/record_replay.py` (needs a local Ollama model and, on CPU, well over an hour).

## Rule for anything you add

Only commit a snapshot or recording whose text you wrote, or whose licence permits redistribution, and say where that permission comes from. Never describe synthetic content as real research.
