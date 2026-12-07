AGENTS.md — rules for any coding agent working in this repository

Product identity
DrillAI is a standalone drilling AI assistant. Read PRODUCT_SCOPE.md before any change.
Do not add features belonging to DrillMaster (daily reports, NPT, operational entry) or
Prog-Proc (program and procedure generation). Do not create a shared package with them.

Hard constraints
1. Never change the Python version or any entry in pyproject.toml dependencies
   (including optional-dependencies) without explicit written approval in the task.
   If a change seems necessary, stop and report it instead of making it.
2. Never delete existing code. Mark it frozen or report it as a deletion candidate.
3. Never let a language model produce an engineering number. Numbers come from
   drillai/engines via the tool layer, recorded as EngineRun rows.
4. Never emit a claim without a citation that resolves to stored document text.
5. Never translate a quoted excerpt. Quotes stay in the source language; a translation
   may be offered beside the quote, explicitly labelled as a translation.
6. Never weaken a guardrail to make a test pass. Fix the cause or report it. In
   particular, on the assistant path, numeric grounding must run with
   allow_structural_constants disabled and with unit checking; do not rely on the
   general-purpose structural-constant allowlist for engineering values.

Licensing rules
• Usable with attribution: MIT, BSD, Apache-2.0. Retain the original copyright notice and
  license text in THIRD_PARTY_NOTICES.md, and note what was modified.
• LGPL: only as a separate, unmodified package dependency, never copied into this tree.
• Never copy: GPL, AGPL, CC BY-NC, any file or repository with no LICENSE.
• Approved references: B0yko/wellbrief (Apache-2.0), djimrastephane/ddr-rag-book (MIT,
  code only, not the book prose), ArokyaMatthew/DrillMind (MIT), wjwhitmire/kill-sheet (MIT).

How to work
• One small PR per task. State the files touched, the risk, and the acceptance tests.
• Write the tests in the same PR as the code.
• Do not refactor files outside the PR's stated scope.
• If the task description conflicts with PRODUCT_SCOPE.md, stop and report the conflict.

Documentation honesty
Never write a measured-looking number that was not measured. Test counts, pass rates,
latency and accuracy figures must come from a run in this PR, with the run referenced,
or must not be written at all. Remove or qualify any claim you cannot reproduce.

Repository map (authoritative for navigation)
• backend/src/drillai/ai — provider abstraction, routing, guardrails, tool registry. Core.
• backend/src/drillai/rag — retrieval. Core.
• backend/src/drillai/assistant — the question-answering pipeline over the document corpus.
  Core. Planned, not yet created; do not reference it until the PR that creates it.
• backend/src/drillai/engines — deterministic engineering maths. Tools only, no new features.
• backend/src/drillai/units — unit conversion. Core.
• backend/src/drillai/documents, ingestion — document identity, extraction, chunking. Core.
• Everything else — frozen; see PRODUCT_SCOPE.md.

Test commands
• Core suite (run from backend/, inside the backend virtualenv):
  pytest tests/ai tests/rag tests/engines tests/units tests/documents tests/ingestion/test_pipeline.py tests/ingestion/test_synthetic_ddr_corpus.py -o addopts=''
• Lint: ruff check backend/src backend/tests
Do not add new test runners or new CI configuration files without approval.
