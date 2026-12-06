# Mission 33 — equipment provenance checkpoint

**Verdict: PARTIAL / NOT_ACCEPTED.** This is a durable checkpoint, not the requested complete engineering chain or release. The implementation and tests are software evidence only, not vendor, field, customer, regulatory or engineering-design approval.

## What changed

Well- and wellbore-scoped equipment records contain declared product identity, optional manufacturer/family, SI OD/ID and optional nominal length, connection, grade and linear mass, plus a declared source reference/revision and optional hash/date. The only permitted provenance is `user_declared_unverified`; neither the source nor a supplied hash is independently authenticated. The catalogue is revisioned using existing artifacts, RBAC, optimistic concurrency and audit mechanisms. The bilingual editor creates and revises records and shows persisted history. English API error messages and parts of the UX still need localization and usability work.

An optional catalogue link can pin a current record revision to **every** ordered straight-bore string component. Category and exact OD/ID must match the selected current physical architecture; source wellbore and draft/current state are checked. Assembly revisions snapshot equipment revision hashes, and saved circulation scenarios report changed equipment sources and refuse new calculations against stale pins. Existing unlinked assemblies remain supported; an unlinked assembly is not a catalogue-backed design. Nominal catalogue length is not installed length. Tests use synthetic statements and prove neither an actual product nor a manufacturer rating. No pressure, torsion, tensile, connection, fatigue, restrictions or downhole tool model was added.

## Verification and evidence

- Focused API/engine regression: 9 passed, one PostgreSQL test skipped in the default environment; [log](mission33-evidence/catalogue-api-tests.txt). Tests include unverified-claim rejection, geometry mismatch, cross-well isolation, source history and scenario invalidation. They do not prove all concurrency paths.
- Frontend: 432 existing unit tests passed in an isolated clone, plus two new catalogue component tests separately; typecheck, lint and build passed (build size warning). This is not a real browser journey.
- A full backend default suite was started in the background and its final result is not claimed here. PostgreSQL migration/concurrency breadth, Windows, A–E real browser journeys, CP150 at this SHA and deployed-image CP135 were not verified locally. Docker was not present. Exact-SHA CI and post-push observations cannot be known in the commit that contains this report; see [workspace evidence](MISSION33-WORKSPACE-AND-RELEASE-EVIDENCE.md) and any subsequent independently published observation.
- Mission 32 exact-SHA CI [47626002582](https://github.com/asgareyvazi/DrillAI/actions/runs/47626002582) failed only its deployed CP135 gate; full details and independent observation are corrected in [Mission 32 workspace evidence](MISSION32-WORKSPACE-AND-RELEASE-EVIDENCE.md). This is not a result for Mission 33.

## Missing acceptance and next phases

1. Complete revisioned BHA and explicit connected topology: non-straight-bore tools, restrictions and compatibility, defensible declared ratings/provenance, edit/recovery UX, cross-well and concurrent revision coverage, real browser readback and dependency propagation into controlled products.
2. Preserve measured raw samples and independently fit/validate Bingham, Power Law and Herschel–Bulkley with residuals, units and domain checks; Newtonian-only screening currently remains the limit.
3. Implement independently checked full-well multi-regime pressure/ECD and defensible topology, operational scenarios and envelopes, then hole cleaning/cuttings transport with stated validity and uncertainty. No unsupported model may silently fall back to a supported one.
4. Link actual reviewable Well Design to source-linked Drilling Program, controlled Procedure and freshness-safe export; finish bilingual professional UI and full A–E journeys on SQLite and PostgreSQL.
5. Repair deployed OCR without relaxing the CP135 corpus or thresholds (CER ≤0.15, WER ≤0.20, critical exact ≥0.90 overall and each stratum); no holdout validation has been performed. Run all migrations, frontend, browser, deployed-image and exact-SHA CI gates and independently verify final refs/workspace.

The inherited capability catalogue preserves selected historical evidence and unknowns, not a complete historical forensic audit. Existing engineering and governed products provide meaningful software foundations but do not demonstrate feature parity, independent numerical qualification or operational acceptance against established commercial well-engineering systems. No ranking or superiority claim is justified. See the [capability ledger](MISSION33-CAPABILITY-LEDGER.json), [catalogue](../ENGINEERING_CAPABILITY_CATALOGUE.en.md) and [roadmap](../DRILLAI_MASTER_PRODUCT_ROADMAP.md).
