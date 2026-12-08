# DrillAI Development Status

Last updated: 2026-12-08 (PR #1, Phase 0)

## Current product direction

DrillAI is a standalone drilling-industry AI assistant. It is not embedded in DrillMaster or
Prog-Proc and shares no package or code with either product.

Architecture: an existing LLM + retrieval (RAG) over user-supplied documents + tool calls to the
deterministic engineering engines inside this repository. No domain model is trained from scratch.

Non-negotiable principles:

- The LLM performs no engineering calculation; every number comes from a deterministic engine.
- Every answer carries source citations.
- Missing data, uncertainty and conflicting sources are stated explicitly.
- No engineering value is invented or guessed without a source.
- DrillAI does not own operational data; it only reads the user's documents.

Out of scope for v1 (frozen, not deleted): DDR / NPT / operational data entry, program and
procedure generation, Digital Twin, large workflow runtime, enterprise features, and the React /
PostgreSQL / Docker stack unless a networked edition is explicitly approved.

## Phase 0: CI baseline (status: in progress)

| Item | Value |
|---|---|
| Workflow | `.github/workflows/drillai-mvp.yml` (new) |
| Runtime | Python 3.11 (`backend/pyproject.toml`: `requires-python = ">=3.11"`) |
| Install | existing `backend[dev,ocr]` extras; no dependency or version changes |
| Command | `python -m pytest -rfE` from `backend/` |
| PostgreSQL tests | skipped via `DRILLAI_TEST_POSTGRES=0` (18 node IDs in `ci/test-inventory.json`) |
| Triggers | push to `arena/drillai-*`, PR into `arena/9d8f5568-drillai`, manual |
| `.github/workflows/ci.yml` | unchanged and frozen |

Note: the frozen `ci.yml` also triggers on push to `arena/**`, so it will run on this branch
too. Its result covers out-of-scope gates (frontend, Docker Compose, E2E, CP150) and is not the
baseline for the DrillAI MVP workstream.

Expected baseline from `ci/test-inventory.json` (`backend.default`): 2042 passed, 18 skipped,
2060 collected. Actual numbers are taken from the first run, not from this expectation.

## Baseline evidence

To be filled from the first `drillai-mvp.yml` run on this PR: commit SHA, run URL, passed /
skipped / failed / error totals, and the full list of failing node IDs. Pre-existing failures are
recorded here, never hidden or patched to pass.

## Next phases

1. Record exact baseline totals and failing node IDs (Phase 0b).
2. Keep / freeze / remove audit with file paths and line numbers; nothing deleted without approval.
3. Decide deployment mode: online, offline or hybrid.
4. Decide UI: PySide6 desktop or the existing web frontend.
5. MVP: cited Q&A over sample documents + one deterministic engine tool call + evaluation question set.

## PR log

| PR | Branch | Purpose | Status |
|---|---|---|---|
| #1 | `arena/drillai-p0-baseline-ci` | Python 3.11 backend baseline CI + this file | open, awaiting review |
