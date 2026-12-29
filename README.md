# DrillAI — Well Engineering Intelligence Platform

The current reviewed backend inventory contains 2,060 tests across 160 test files; these are expected counts, not a claim that the current checkout passed exact-SHA CI. Mission 20 baseline [CI 46230327733](https://github.com/asgareyvazi/DrillAI/actions/runs/46230327733) failed deployment OCR and Windows Playwright; see the mission reports for limitations.

Extensible platform foundation for well engineering (drilling first, full well lifecycle in scope:
planning → design → drilling → completion → intervention → integrity → P&A → lessons learned).

The platform core is **Engineering Context + Digital Well Twin + Data Fabric + Engineering Engines +
Workflow Runtime**. The LLM is one replaceable component behind an adapter: it never performs
engineering arithmetic, and it never invents engineering values.

## Repository layout

| Path | Contents |
| --- | --- |
| `backend/` | Python 3.11 service: domain models, engines, data fabric, workflow runtime, AI/LLM abstraction, WITSML 1.4.1.1 SOAP & ETP 1.2 WebSocket connectors, durable connector worker, FastAPI |
| `scripts/` | Operator/repository tooling (`bootstrap.sh` setup, `seed_demo.py` demo data, `smoke_e2e.py` API smoke check, `verify_stack.py` multi-process stack verification) |
| `frontend/` | React/TypeScript client: drilling intelligence workspace, telemetry connector registry, and organization security settings for users and scoped API tokens (see `docs/FRONTEND.md`) |
| `docs/` | Frontend, connector/protocol & operational runbook documentation (`docs/CONNECTORS_AND_OPERATIONS.md`) and mission reports (`docs/mission-reports/`) |
| `docker-compose.yml` | Reproducible multi-service deployment stack (`postgres`, `migrate`, `backend`, `connector-worker`, `frontend` Nginx proxy) with `.env.example` |

## Quickstart

```bash
# backend + frontend + a browser, from a fresh checkout
scripts/bootstrap.sh
```

Or step by step (backend):

```bash
cd backend
python3.11 -m venv .venv
./.venv/bin/pip install -e ".[dev,ocr]"
# OCR remains disabled unless explicitly configured; Tesseract and language data are OS-level installs.

# configuration is environment-driven (prefix DRILLAI_), see src/drillai/core/config.py
DRILLAI_DATABASE_URL="sqlite+aiosqlite:///./drillai.db" ./.venv/bin/python -m alembic upgrade head
DRILLAI_DATABASE_URL="sqlite+aiosqlite:///./drillai.db" ./.venv/bin/uvicorn --factory \
    "drillai.api.app:create_app" --host 0.0.0.0 --port 8080
```

PostgreSQL is the intended production database (`postgresql+asyncpg://…`); SQLite is supported for
local development and for the test suite.

## Verification

```bash
cd backend
./.venv/bin/python -m pytest                 # full suite
./.venv/bin/python -m ruff check .           # lint (also runnable from the repository root)
./.venv/bin/python -m alembic check          # "No new upgrade operations detected" == zero model drift

cd ..
backend/.venv/bin/python scripts/smoke_e2e.py   # end-to-end smoke, no network access required
```

`scripts/smoke_e2e.py` walks the real pipeline on in-memory SQLite: context → ingestion → evidence →
digital twin → RAG → workflow runtime → engineering engine → LLM router → recommendation, including
the L4 approval (suspend/resume) path.

**PostgreSQL note.** `alembic check` must run against a database that has been upgraded first, or it
reports "Target database is not up to date" — which is the check working, not failing. CI always
creates a fresh database for it (`${{ runner.temp }}`), never reuses a developer's.

## Status and verification

| Area | What works / limitations | How to verify |
| --- | --- | --- |
| Platform | API, web client, ingestion, engineering engines and workflows are implemented; engineering results are not field-certified. Kill sheet and API 5C3 need field validation. | See [frontend testing](docs/FRONTEND_TESTING.md) and the commands above. |
| CI | Latest baseline on the parent commit failed deployment-image OCR; native Windows job passed. A changed checkout is not certified by that result. | [Actions run 49072503606](https://github.com/asgareyvazi/DrillAI/actions/runs/49072503606); inspect the current SHA in Actions. |
| OCR | Optional, human review required; synthetic quality gate has failed. Field accuracy is **NOT RUN** without real anonymized DDRs. | Inspect the deployment-image OCR artifact and [mission reports](docs/mission-reports/INDEX.md). |
| External vendor interop | Local protocol harness only; live vendor verification **NOT RUN**, requires owner authorization and evidence. | `backend/.venv/bin/python scripts/verify_external_vendor_interop.py --mode harness` |

The reviewed backend inventory covers **160 test files**. Current CP166 backend manifest totals: Linux **2,086 passed, 0 skipped**; default SQLite **2,068 passed, 18 skipped**. These are expected inventory counts, not results for the current SHA. Historical CP149 evidence comprised 406 tests across 40 files; a historical browser inventory was 128 tests / 20 files. The current browser inventory is 133 tests / 24 files (76 main, 13 development-identity, 4 faults, 40 authenticated); counts are inventory, not evidence of passing.

Historical evidence and limitations are indexed in [mission reports](docs/mission-reports/INDEX.md). Do not interpret historical test results as certification of a different commit.
