# DrillAI Development Status

## Current product direction

DrillAI is a standalone drilling-industry AI assistant. It is not embedded in DrillMaster or Prog-Proc and does not share a package with either product.

The target architecture is an existing LLM plus retrieval over user-supplied documents, with deterministic engineering engines exposed only through tool calls. The LLM must not calculate engineering values itself.

## Phase 0: CI baseline

Status: in progress

This change adds a focused GitHub Actions workflow for the standalone DrillAI workstream:

- Runtime: Python 3.11, matching `backend/pyproject.toml`.
- Install source: the existing `backend[dev,ocr]` optional dependencies.
- Test command: `python -m pytest` from `backend/`.
- PostgreSQL integration tests: retained but skipped by setting `DRILLAI_TEST_POSTGRES=0` in this first baseline.
- Existing `.github/workflows/ci.yml`: unchanged because it certifies the pre-existing platform scope, including frozen frontend, deployment, telemetry, workflow and enterprise features.

No Python version, project dependency, production code, engineering engine or frozen feature is changed in this phase.

## Baseline evidence

The authoritative result is the GitHub Actions run for `.github/workflows/drillai-mvp.yml` on the PR commit. Any failing test is recorded as pre-existing baseline evidence and is not hidden or converted to a pass.

The repository already contains `ci/test-inventory.json`, which reports 2,060 collected backend tests in the earlier platform baseline. This historical inventory is not rewritten by this PR.

## Next approved phases

1. Record the exact passing, skipped and failing test totals from the first workflow run.
2. Perform the keep/freeze/remove audit without deleting existing code.
3. Decide deployment mode: online, offline or hybrid.
4. Decide UI: PySide6 desktop or the existing web frontend.
5. Build the smallest cited document-Q&A path plus one deterministic engineering tool call and an evaluation set.
