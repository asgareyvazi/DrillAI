# DrillAI Development Status

Last updated: 2026-12-09 (Phase 1)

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

## Locked decisions

| Decision | Choice | Cost accepted |
|---|---|---|
| Deployment mode | Hybrid: local Ollama by default, cloud only with `CLOUD_ENABLED` plus per-question consent | Local answers are weaker than a frontier cloud model |
| User interface | The existing React frontend, served by the local backend on `127.0.0.1:8765` | A native desktop window is deferred |
| Target hardware | Windows, 16 GB RAM, no discrete GPU | 7B Q4 class model; a few tokens per second |
| First language | English | Persian retrieval and evaluation come later |
| Database | SQLite only | PostgreSQL stays frozen |
| Out of scope (frozen, not deleted) | DDR/NPT entry, program and procedure generation, Digital Twin, workflow runtime, telemetry, enterprise features, Docker | Those modules remain in the repository, unused by this profile |

## Phase 0: CI baseline (complete)

| Item | Value |
|---|---|
| Workflow | `.github/workflows/drillai-mvp.yml` |
| Runtime | Python 3.11 |
| Install | existing `backend[dev,ocr]` extras; no dependency or version changes |
| Command | `python -m pytest -rfE` from `backend/` |
| PostgreSQL tests | skipped via `DRILLAI_TEST_POSTGRES=0` |
| Result on PR #4 | job `Python 3.11 existing backend tests` passed |
| `.github/workflows/ci.yml` | unchanged and frozen |

The frozen `ci.yml` also triggers on `arena/**`. Its end-to-end and Windows Playwright jobs fail on
these branches. They cover out-of-scope platform gates and are not the baseline for this workstream.
They are recorded as pre-existing and are not patched to pass.

### Test inventory counter

`ci/test-inventory.json` pins the collected backend test count, which the CP16/CP20 completeness
guards assert against. The 18 new assistant tests (13 in `test_assistant_service.py`, 5 in
`test_assistant_stream_and_launcher.py`) raise the collected total from 2060 to 2078. The inventory
`collected`, `default`, `linux` and `windows` figures were updated to match. No test was weakened,
skipped or deselected to achieve this; only the expected counts were corrected upward.

## Phase 1: standalone assistant (this branch)

Delivered:

| Area | Module | Behaviour |
|---|---|---|
| Configuration | `assistant/settings.py` | Env-driven, loopback default, cloud switched off |
| Local library | `assistant/storage.py` | SQLite WAL, SHA-256 deduplication, page-level chunks, BM25 ranking |
| Answering | `assistant/service.py` | Retrieval, strict system prompt, citation validation, refusal on missing evidence |
| Egress guard | `assistant/service.py` | Non-loopback endpoints rejected unless cloud is enabled and consented per question |
| HTTP contract | `api/routers/assistant.py` | Documents, ask, NDJSON stream, conversations, engines |
| Light profile | `api/assistant_app.py` | Only the assistant router; no platform routers, workers or telemetry |
| Local launcher | `assistant/launcher.py` | Serves API and built UI from one process, traversal-guarded static files |
| Interface | `frontend/src/pages/assistant/AssistantWorkspace.tsx` | Library, conversations, clickable citation markers, engine runner |
| Windows setup | `scripts/windows/install.ps1`, `start.ps1` | Verified install, model pull, readiness check, Start Menu shortcut |
| Documentation | `docs/WINDOWS_QUICKSTART.md`, `.env.assistant.example` | Requirements, first run, troubleshooting, data location |

Streaming note: progress events are streamed immediately, but the answer is emitted only after
citation validation. Showing raw model tokens before validation could display an uncited engineering
claim, which this product must never do.

Wiring verified by source review: the assistant router mounts at `/api/v1` and the UI client calls
`/api/v1/assistant/*` from the same `127.0.0.1:8765` origin, so same-origin requests resolve without
a proxy. The assistant app applies no authentication middleware, so the production build (which omits
the dev identity header) is not rejected. The launcher redirects `/` to `/assistant`.

## Known limitations

1. Scanned image-only PDFs are rejected; OCR is not wired into this profile.
2. Retrieval is lexical BM25; no semantic embeddings yet, so paraphrased questions can miss.
3. Tool calling is user-driven: the operator runs an engine from the UI; the model does not call it.
4. No automated evaluation set yet, so answer quality on a 7B local model is not measured.
5. Persian questions and documents are untested.
6. The Windows scripts have not been executed on the owner's machine yet.

## Next phases

1. Evaluation set: 30 English drilling questions with expected citations and refusals, plus a scorer.
2. Model-initiated tool calls so a question needing a calculation routes to an engine automatically.
3. Local embeddings for semantic retrieval alongside BM25.
4. OCR path for scanned reports.
5. Persian retrieval and answering once the English set scores acceptably.

## PR log

| PR | Branch | Purpose | Status |
|---|---|---|---|
| #4 | `arena/drillai-p0-baseline-ci` | Python 3.11 backend baseline CI | open, test job green |
| #5 | `codex/drillai-assistant-backend` | Standalone cited assistant backend and UI | open, superseded by the phase 1 branch |
| #6 | `arena/drillai-p1-polish-streaming-windows` | Streaming, citation UX, Windows install hardening, docs, test-inventory counter | open |
