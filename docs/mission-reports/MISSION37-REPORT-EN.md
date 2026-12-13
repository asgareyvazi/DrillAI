# Mission 37 — partial / not accepted

Mission 37 corrects the product direction: DrillAI supplies secure intelligence, Drill Master owns DDR/report and NPT management, and Prog-Proc owns authoritative Program/Procedure governance. No external product adapter is claimed verified. Existing persisted data, legacy workflows, migrations and historical evidence remain in place; no destructive isolation was attempted without an agreed contract and rollback plan.

Implemented a bounded well-scoped lexical source search in the existing advisor UI using the existing retriever, with source links, explicit non-answer language, and tests for scope, no hits and invalid input. It is not a conversational model answer, an entailment verifier, or an evaluation of source accuracy. See [architecture and PR review](MISSION37-ARCHITECTURE-AND-AUDIT.md), [capability ledger](MISSION37-CAPABILITY-LEDGER.json), and [historical index](MISSION37-HISTORICAL-CATALOGUE.md). These document a bounded audit, not a complete line-by-line audit of Missions 1–36.

Acceptance remains blocked: no demonstrated complete real-model UI/ingestion/index/follow-up/evaluation journey, independent reviewed benchmark, confirmed external contracts, or field validation. M36 exact-SHA CI failed the deployed CP135 critical-exact gate and one Windows run had intermittent ERR_NO_BUFFER_SPACE; see architecture for observed metrics. These failures are not reclassified as success. The existing gate, corpus, thresholds and CI jobs remain intact.

## Local verification and preservation

- Stage 0 compared all 1,362 workspace files before alignment: every remote tracked file matched; after a non-destructive index alignment and fast-forward, all 1,362 bytes and modes were unchanged. The 24 inherited extras and 28 protected records were preserved. [Baseline hashes](mission37-evidence/preservation-baseline.json) are retained. No clean/reset/deletion was used.
- Focused HTTP tests: 2 passed (well separation, foreign-org well, quarantined artifact, missing/invalid queries and role denial), synthetic data. Frontend typecheck, ESLint and production build passed; frontend unit suite: 437 passed. Build warns of a large JS chunk. Ruff on changed backend files passed. These are not real-model/production-security proof.
- Local Docker, PostgreSQL CLI, Tesseract and Ollama executables are unavailable; deployment-image OCR, PostgreSQL, Windows and live local-provider acceptance require appropriately provisioned environments. Full local backend suite and final-SHA CI are independent checks; their actual result is reported in the issue/final response, not assumed here.

- Initial full SQLite run on the first M37 commit failed the CP16 documentation/inventory consistency guard: the manifest increased for two new tests but README totals had not been updated. The README was corrected and the guard was rerun; this is a real intermediate failure, not evidence that the entire final suite passed.
