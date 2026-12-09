# DrillAI Development Status

Last updated: 2026-12-09 (Phase 4)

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

## Phase 0: CI baseline

| Item | Value |
|---|---|
| Workflow | `.github/workflows/drillai-mvp.yml` |
| Runtime | Python 3.11 |
| Install | existing `backend[dev,ocr]` extras; no dependency or version changes |
| Command | `python -m pytest -rfE` from `backend/` |
| PostgreSQL tests | skipped via `DRILLAI_TEST_POSTGRES=0` |
| Result on PR #4 | job `Python 3.11 existing backend tests` passed |
| Result on PR #6 | job failed after 5m42s; root cause NOT yet identified (job log not readable without a signed-in session) |
| `.github/workflows/ci.yml` | unchanged and frozen |

### Correction about the test inventory

An earlier version of this file said the CP16/CP20 guards assert the collected count in
`ci/test-inventory.json`. That was not verified and is withdrawn. The workstream job runs only
`python -m pytest -rfE`; the inventory is compared by `scripts/verify_backend_test_inventory.py`,
which belongs to the frozen `ci.yml` gates. The inventory still says 2078 (from PR #6). Later PRs add
tests, so the real count is higher but is only written once a CI run reports it.

### Rejected root-cause hypotheses for the red job on PR #6

| Hypothesis | Verdict |
|---|---|
| `actions/upload-artifact` has no v7 | Wrong: v7.0.2 is the latest release and the pinned SHA is valid |
| `test_cp17` needs a missing `docs/WINDOWS-SETUP.md` | Wrong: the file exists |
| Inventory counter fails the workstream job | Unproven: the job does not run the inventory script |

The failing node IDs must be read from the run before any further fix. Phase 3 makes them visible
as public annotations on every run.

## Phase 1: standalone assistant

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
| Windows setup | `scripts/windows/install.ps1`, `start.ps1` | Install, model pull, readiness check, Start Menu shortcut |
| Documentation | `docs/WINDOWS_QUICKSTART.md`, `.env.assistant.example` | Requirements, first run, troubleshooting, data location |

## Phase 2a: refusal answers carry no citations (PR #7)

`AssistantService.ask()` stored every retrieved hit as a citation even when the answer had been
replaced by the evidence refusal. A refusal now carries `citations == []`, matching the no-hits path.
Two offline tests cover both directions.

## Phase 2b: conversation memory (PR #8)

Follow-up questions previously reached the model with no context. Now:

- The last `history_turns` user/assistant pairs (default 4) are sent as real chat messages before
  the current question.
- Each replayed turn is truncated to `history_chars` (default 1200) to protect the context window
  of a 7B local model.
- The question being answered is not duplicated; refusals are not replayed.
- Stored citations are never replayed, and the system prompt forbids reusing old markers. The
  citation guard still validates only against the current retrieval hits.
- Retrieval still uses only the current question. Query rewriting from history is a later phase.

Settings: `DRILLAI_ASSISTANT_HISTORY_TURNS` (0 to 10, 0 disables), `DRILLAI_ASSISTANT_HISTORY_CHARS`
(200 to 4000). Five offline tests in `tests/assistant/test_conversation_memory.py`.

## Phase 3: evaluation harness and readable CI failures (PR #9)

- `assistant/evaluation.py` plus a labelled corpus: 8 English drilling documents, 36 questions
  (24 answerable with a gold document, 12 that must be refused).
- Deterministic metrics: recall@1, recall@3, MRR. Structural invariants: no answer without a
  citation, no refusal with a citation.
- Refusal recall is scored but NOT gated offline, because the extractive provider cannot refuse.
  It is only meaningful against a real model on the owner's machine.
- Failing node IDs are emitted as `::error` annotations so they are readable without signing in.
- A second job runs only `tests/assistant` plus the evaluation; the full-suite job remains as
  baseline evidence.

## Phase 4: citation precision (this branch)

Before: every retrieved chunk (up to 8) was stored as a citation of the answer even when the model
cited only some of them, so the Sources panel listed evidence the answer never referenced.

Now: `ask()` returns only the chunks whose `[N]` marker appears in the answer.

- Each citation keeps its original index `N`, so the clickable marker in the text still lines up
  with the Sources entry (the UI looks citations up by `index`, so gaps such as `[1]` and `[3]` are
  fine).
- Citations are ordered by first appearance; duplicate markers collapse to one entry.
- Refusal and no-hits paths still return no citations.
- `_used_markers()` is a separate helper so a claim-to-source check can reuse it.

Three offline tests in `tests/assistant/test_citation_precision.py` use a stubbed `_generate` to
control the exact markers.

What this does NOT do: it does not check that a cited source supports the sentence it is attached
to. A claim such as "maximum mud weight is 1.85 SG [1]" still passes if `[1]` exists, whatever `[1]`
says. That is the next safety gap.

## Known limitations

1. Scanned image-only PDFs are rejected; OCR is not wired into this profile.
2. Retrieval is lexical BM25; paraphrased questions can miss.
3. The citation guard checks marker validity, not whether the cited source supports the claim.
4. Tool calling is user-driven; the model does not call engines itself.
5. Refusal quality on a 7B local model is not measured yet (needs the owner's machine).
6. Retrieval uses only the current question, so a bare follow-up such as "and the next section?"
   retrieves nothing useful.
7. Persian is untested.
8. The Windows scripts have not been executed on the owner's machine.
9. The cause of the red `Python 3.11 existing backend tests` job on PR #6 is still unknown.

## Next phases

1. Read the failing node IDs from the PR #9 run annotations; fix the real cause; record the real
   collected count in `ci/test-inventory.json`.
2. Claim-to-source support check: every number in an answer must appear in the cited excerpt,
   otherwise the answer is refused.
3. Local embeddings and hybrid retrieval alongside BM25.
4. OCR path for scanned reports.
5. Model-initiated engine calls with user-confirmed inputs.
6. Prompt-injection tests, backup and restore of the SQLite library.
7. Windows installer validated on the owner's machine.

## PR log

| PR | Branch | Purpose | Status |
|---|---|---|---|
| #4 | `arena/drillai-p0-baseline-ci` | Python 3.11 backend baseline CI | open, test job green |
| #5 | `codex/drillai-assistant-backend` | Standalone cited assistant backend and UI | open |
| #6 | `arena/drillai-p1-polish-streaming-windows` | Streaming, citation UX, Windows install hardening, docs | open, backend job red (cause unknown) |
| #7 | `arena/drillai-p2-core-fixes` | Refusal answers carry no citations | draft |
| #8 | `arena/drillai-p2-conversation-memory` | Conversation memory in the model prompt | draft |
| #9 | `arena/drillai-p3-evaluation-harness` | Evaluation harness, readable CI failures | draft |
| next | `arena/drillai-p4-citation-precision` | Return only the citations the answer uses | opening now |
