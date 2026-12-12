# Engineering capability inventory — preliminary

This source-linked inventory is not the requested comprehensive historical/product catalogue or an independent engineering audit. No field, vendor or customer acceptance is implied.

| Engine | Version | Status | Source |
|---|---|---|---|
| `drilling.mse` | 1.1.1 | `IMPLEMENTED_NOT_INDEPENDENTLY_VALIDATED` | `backend/src/drillai/engines/mechanics.py` |
| `hydraulics.concentric_circulation` | 1.0.0 | `IMPLEMENTED_NOT_INDEPENDENTLY_VALIDATED` | `backend/src/drillai/engines/circulation_path.py` |
| `hydraulics.laminar` | 1.7.0 | `IMPLEMENTED_NOT_INDEPENDENTLY_VALIDATED` | `backend/src/drillai/engines/fluids.py` |
| `hydraulics.power_law_pipe` | 1.0.0 | `INDEPENDENT_SOFTWARE_REFERENCE_CHECKED` | `backend/src/drillai/engines/power_law.py` |
| `integrity.barrier_envelope` | 1.1.0 | `IMPLEMENTED_NOT_INDEPENDENTLY_VALIDATED` | `backend/src/drillai/engines/integrity.py` |
| `offsets.similarity` | 1.1.0 | `IMPLEMENTED_NOT_INDEPENDENTLY_VALIDATED` | `backend/src/drillai/engines/offsets.py` |
| `optimization.pareto` | 1.1.0 | `IMPLEMENTED_NOT_INDEPENDENTLY_VALIDATED` | `backend/src/drillai/engines/optimization.py` |
| `optimization.sweep` | 1.1.0 | `IMPLEMENTED_NOT_INDEPENDENTLY_VALIDATED` | `backend/src/drillai/engines/optimization.py` |
| `readiness.assessment` | 1.1.0 | `IMPLEMENTED_NOT_INDEPENDENTLY_VALIDATED` | `backend/src/drillai/engines/readiness.py` |
| `schematic.well_model` | 1.1.0 | `IMPLEMENTED_NOT_INDEPENDENTLY_VALIDATED` | `backend/src/drillai/engines/schematic.py` |
| `torque_drag.soft_string` | 1.1.0 | `IMPLEMENTED_NOT_INDEPENDENTLY_VALIDATED` | `backend/src/drillai/engines/mechanics.py` |
| `trajectory.geometric_proximity` | 1.0.0 | `IMPLEMENTED_NOT_INDEPENDENTLY_VALIDATED` | `backend/src/drillai/engines/proximity.py` |
| `trajectory.minimum_curvature` | 1.3.0 | `IMPLEMENTED_NOT_INDEPENDENTLY_VALIDATED` | `backend/src/drillai/engines/trajectory.py` |
| `tubulars.api_5c3` | 1.1.0 | `NEEDS_FIELD_VALIDATION` | `backend/src/drillai/engines/tubulars.py` |
| `twin.reconciliation` | 1.2.0 | `IMPLEMENTED_NOT_INDEPENDENTLY_VALIDATED` | `backend/src/drillai/engines/twin.py` |
| `well_control.kill_sheet` | 1.3.0 | `NEEDS_FIELD_VALIDATION` | `backend/src/drillai/engines/wellcontrol.py` |
| `wellbore.capacity` | 1.5.0 | `IMPLEMENTED_NOT_INDEPENDENTLY_VALIDATED` | `backend/src/drillai/engines/fluids.py` |
| `wellbore.multi_annulus_capacity` | 1.0.0 | `INDEPENDENT_SOFTWARE_REFERENCE_CHECKED` | `backend/src/drillai/engines/multi_annulus.py` |

## Historical milestones (selected, not exhaustive)
- `bfa066b` — Initial repository commit; not current product capability evidence.
- `09bef03` — Early engine pack, including trajectory and fluid calculations.
- `80aee9f` — CP19 analytical software vectors; not field validation.
- `658c4f0` — Survey datum and station-time provenance.
- `d7526a1` — Governed engineering products and OCR evidence.
- `11e6cd2` — OCR TSV quote and synthetic renderer correction; OCR acceptance remained open.
- `85396bc` — Hydraulics bracketing and bottoms-up geometry safeguards.
- `e212fa1` — Capacity full-path validation and explicit TVD; incomplete design workflows.
- `0735fc1` — Evidence pagination test setup matches API ordering.

## Product workflow status
- Capacity/circulation: PARTIAL — revisioned concentric physical geometry and persisted segmented multi-annulus runs exist; approved complete design and complete reports do not.
- Hydraulics/ECD: PARTIAL — a declared limited Newtonian screen links exact survey revisions and depth profiles; independent validation, broad rheology, equipment and complete scenario comparison/review/report remain open.
- Anti-collision: PARTIAL — `GEOMETRIC_PROXIMITY_ONLY`; no uncertainty model, integrated survey selection or dedicated workflow.
- Persian OCR: NOT ACCEPTED on the unchanged deployed gate; independent holdout absent.

## Future / incomplete advanced scopes
turbulent hydraulics, Power Law full-well and annular hydraulics, Herschel-Bulkley rheology, hole cleaning, cuttings transport, uncertainty-based anti-collision, advanced torque and drag, surge/swab, casing design, tubular connection capacity, cementing, wellbore stability, kick tolerance, MAASP, managed pressure drilling, drillstring design, casing-seat planning, pressure management, well integrity, well economics, lifecycle performance, advanced optimization.

See the JSON catalogue for input/output schemas, units, assumptions, limitations and self-declared references. The source SHA normalizes CRLF to LF.

## Mission 33 — checkpoint
Revisioned user-declared equipment records may be pinned to ordered straight-bore components; changed catalogue sources make saved screening scenarios stale. No vendor verification, ratings, complete BHA or design approval is implied. See Mission 33 report.

## Mission 34 — partial checkpoint
Well-specific declared product-pinned component instances and ordered planned/installed BHA revisions are saved. A bounded directed graph binds exact physical architecture and BHA, checking component intervals, explicit tool areas, nozzle and annulus references; changed upstream sources make the graph stale. This is not a verified passage network or pressure solver and does not propagate into controlled programs or procedures.

## Mission 35 — bounded governed dependency
A wellbore-wide architecture-linked Program can create a new revision pinned to an exact declared topology, BHA and transitive component/product chain. Stale chains block validation and controlled export; linked Procedure eligibility checks its Program. This is not a pressure solver, physical qualification, complete schedule or full A–E verification. See the Mission 35 reports.

## Mission 36 — partial rebind and declared profiles
The revision editor can select a matching topology while refreshing architecture and capacity basis; source changes are listed. Equipment catalogue entries can retain declared cylindrical internal/external segments with source locators; these profiles are not consumed by flow calculations or authenticated. PostgreSQL concurrency, full governed Procedure, measured rheology, full-well hydraulics and field qualification remain open.

## Mission 27 — bounded architecture dependency (PARTIAL)

Draft architecture revisions may bind governed master-section sources to nominal capacity runs and, optionally, to generated program drafts; source changes block current validation/export. The procedure invalidation test uses a synthetic approved fixture, not an approval test. See [Mission 27](mission-reports/MISSION27-REPORT-EN.md). Not a complete engineering chain or field-qualified calculation.

### Historical recovery index

Path-addition history is not first functional capability. UNKNOWN is retained for missing source and unaudited full workflows. [Structured index](ENGINEERING_CAPABILITY_CATALOGUE.json).

| Area | Representative source | Reachable addition | First functional / complete audit |
|---|---|---|---|
| DDR | `backend/src/drillai/drilling/daily_reports.py` | `699a551b6fd9ce7fa098012ed8e4f4b656f5fb3f` (reachable) | UNKNOWN |
| NPT | `backend/src/drillai/drilling/npt.py` | `b9810172979d076a247c680df63646de272d8501` (UNKNOWN) | UNKNOWN |
| OCR | `backend/src/drillai/ingestion/ocr.py` | `aa64c161bf79d31f93a054773a184e2d687bb9d8` (reachable) | UNKNOWN |
| operations and chronology | `backend/src/drillai/drilling/timeline.py` | `b9810172979d076a247c680df63646de272d8501` (UNKNOWN) | UNKNOWN |
| survey and trajectory | `backend/src/drillai/drilling/surveys.py` | `160bcc0b10d1cfbf139c79038cf3a0034f44ce64` (reachable) | UNKNOWN |
| geometric proximity | `backend/src/drillai/engines/proximity.py` | `2be1f7bffab0fbca0a49f9b9a08c5efceea51814` (reachable) | UNKNOWN |
| capacity hydraulics rheology ECD and cuttings screen | `backend/src/drillai/engines/fluids.py` | `aa7ff9d236082db93342d3f0e892430778126a11` (UNKNOWN) | UNKNOWN |
| well design and programs/procedures | `backend/src/drillai/engineering/products.py` | `d7526a1120e28d3255dfdb702e14e89e4b2b42f7` (reachable) | UNKNOWN |
| AI advisor | `backend/src/drillai/drilling/advisor.py` | `b9810172979d076a247c680df63646de272d8501` (UNKNOWN) | UNKNOWN |
| RAG | `backend/src/drillai/rag/retriever.py` | `aa7ff9d236082db93342d3f0e892430778126a11` (UNKNOWN) | UNKNOWN |
| telemetry connectors and twin | `backend/src/drillai/telemetry/service.py` | `978df6133788a887b3841ed1978114e6e7a8f0de` (UNKNOWN) | UNKNOWN |
| reports | `backend/src/drillai/drilling/reporting.py` | `b9810172979d076a247c680df63646de272d8501` (UNKNOWN) | UNKNOWN |
| hole cleaning | UNKNOWN | `UNKNOWN` (UNKNOWN) | UNKNOWN |
| surge and swab | UNKNOWN | `UNKNOWN` (UNKNOWN) | UNKNOWN |
| drillstring buckling | UNKNOWN | `UNKNOWN` (UNKNOWN) | UNKNOWN |
| cementing design | UNKNOWN | `UNKNOWN` (UNKNOWN) | UNKNOWN |
| wellbore stability | UNKNOWN | `UNKNOWN` (UNKNOWN) | UNKNOWN |
| full uncertainty-based anti-collision | UNKNOWN | `UNKNOWN` (UNKNOWN) | UNKNOWN |

### 22 inherited future domains: concrete acceptance dependencies

| Domain | Gap | Dependency | Acceptance evidence required |
|---|---|---|---|
| turbulent hydraulics | Regime-resolved losses missing | surveyed geometry, fluid properties and reference correlations | cover regimes and uncertainty against independent qualified benchmarks |
| Power Law full-well and annular hydraulics | Full annular and well losses missing | flow path, rheology, fittings and pressure basis | validate pipe and annulus profiles over documented validity ranges |
| Herschel-Bulkley rheology | Rheological characterization missing | measured fluid samples, temperatures and rheometer data | fit and verify model applicability and units with independent vectors |
| hole cleaning | Screen is not a bed transport model | trajectory, ROP, flow, fluid and cuttings properties | validated transport model with uncertainty and field evidence |
| cuttings transport | No complete cuttings transport workflow | particle distribution, annular geometry and rheology | compare depth/time profiles with independent and field observations |
| uncertainty-based anti-collision | Geometric proximity only | survey uncertainty, covariance, datum and model selection | validated separation factors with appropriate uncertainty models |
| advanced torque and drag | Soft-string screen only | trajectory, friction, string and load cases | independent torque/drag benchmark and uncertainty across cases |
| surge/swab | No transient surge/swab model | motion, fluid, geometry and pressure windows | validated transient results and safe applicability limits |
| casing design | No end-to-end casing design | loads, grades, temperatures, connections and architecture | independently verify design cases and engineer-approved reports |
| tubular connection capacity | No connection qualification | manufacturer connection ratings and load combinations | validate against licensed manufacturer data and applicability |
| cementing | No complete cement design | multi-annulus topology, slurry properties, placement and losses | independent volume/displacement checks plus reviewed placement workflow |
| wellbore stability | No integrated stability workflow | geomechanics, stress, pore pressure and uncertainty | verified directional window and field evidence |
| kick tolerance | No multiphase kick-tolerance workflow | pressure windows, influx and geometry | independent transient references and review |
| MAASP | No complete MAASP workflow | shoe integrity, datum, fluid and pressure limits | traceable pressure calculations and independent review |
| managed pressure drilling | No MPD operational design | equipment limits, control model and pressure window | vendor interoperability and qualified human-reviewed procedures |
| drillstring design | No integrated component/load design | BHA, connections, fatigue and load cases | traceable component ratings and independently checked load envelopes |
| casing-seat planning | No integrated seat selection | pore/fracture pressure, uncertainty and barriers | reviewable alternatives and independent engineering verification |
| pressure management | Pressure terms incomplete | survey, fluid, formation and equipment ratings | verified depth profiles, declared limits and revision lineage |
| well integrity | Barrier envelope is not verified integrity | barrier status, pressure tests and lifecycle data | evidence-backed barrier status and governed change management |
| well economics | No integrated economic model | cost, time, risk and uncertainty inputs | transparent scenarios with independently checked arithmetic |
| lifecycle performance | Lifecycle decisions incomplete | reliable cross-well operational and cost data | traceable outcomes and monitored decision quality |
| advanced optimization | Optimization not qualified for operational decisions | validated objective models, constraints and uncertainty | independent benchmarking and human approval of recommendations |

## Mission 28 — product workflow update (PARTIAL)

Source-linked program refresh can rebind a current architecture/capacity run without replacing edited generated basis; a procedure linked to an outdated or stale program is blocked from export. Revision comparison and an incomplete program-activity-to-procedure starting step are available in the existing workspace. These are not a complete engineering or field-qualified workflow. [Mission 28 report](mission-reports/MISSION28-REPORT-EN.md).

### Historical areas — current evidence and remaining work

First functional implementation remains UNKNOWN, even where a path addition is traceable.

| Historical area | Purpose | Current source/workflow evidence | Remaining work |
|---|---|---|---|
| DDR | Manage manual and imported daily drilling reports. | backend/src/drillai/api/routers/daily_reports.py; frontend/src/pages/wells/DailyReportsWorkspace.tsx | Complete program-to-actual linkage and independent OCR acceptance. |
| NPT | Summarize recorded nonproductive time without inventing causes. | backend/src/drillai/drilling/npt.py; frontend/src/pages/wells/WellCockpit.tsx | Resolve source completeness and reviewed causation. |
| OCR | Extract candidate report text and evidence from supported documents. | backend/src/drillai/ingestion/ocr.py; backend/src/drillai/ingestion/ocr_synthetic_quality.py | Repair unchanged deployed Persian quality gate and use authorized independent holdout. |
| operations and chronology | Capture operational events and timeline. | backend/src/drillai/drilling/timeline.py; frontend/src/pages/wells/OperationsWorkspace.tsx | Complete reviewed source-linked actual-to-plan comparisons. |
| survey and trajectory | Maintain planned/actual survey revisions and minimum-curvature calculations. | backend/src/drillai/api/routers/surveys.py; frontend/src/pages/wells/SurveysWorkspace.tsx | Full uncertainty, frame and end-to-end source assurance remain open. |
| geometric proximity | Screen geometric path proximity without uncertainty. | backend/src/drillai/engines/proximity.py; frontend/src/pages/engineering/EngineeringWorkspace.tsx | Add uncertainty-aware collision assessment, reviewed survey selection and qualification. |
| capacity hydraulics rheology ECD and cuttings screen | Provide limited nominal capacity and laminar screening. | backend/src/drillai/engines/fluids.py; frontend/src/pages/engineering/CirculationWorkspace.tsx | Complete full-well rheology, ECD and transport models with independent validation. |
| well design and programs/procedures | Author scoped, revisioned design-linked programs and procedures. | backend/src/drillai/api/routers/engineering_products.py; frontend/src/pages/engineering/ProgramsProceduresWorkspace.tsx | Complete field-level rebind/conflict resolution, reviewed templates, controlled documents and whole-chain proof. |
| AI advisor | Answer with scoped facts, calculations and citations. | backend/src/drillai/drilling/advisor.py; frontend/src/pages/engineering/AdvisorWorkspace.tsx | Prove grounded abstention and authorized independent holdout. |
| RAG | Retrieve scoped evidence for grounded questions. | backend/src/drillai/rag/retriever.py | Measure independent retrieval and embedding quality under authorization. |
| telemetry connectors and twin | Ingest telemetry and reconcile a limited twin. | backend/src/drillai/telemetry/service.py; backend/src/drillai/api/routers/twin.py | Demonstrate external vendor interop and source validation. |
| reports | Produce structured well and operation reports. | backend/src/drillai/drilling/reporting.py; frontend/src/pages/engineering/ReportsWorkspace.tsx | Complete revision-accurate professional engineering deliverables. |
| hole cleaning | Support bounded screening; transport model not complete. | backend/src/drillai/engines/fluids.py | Develop validated transport and bed model. |
| surge and swab | Transient pressure effects. | UNKNOWN | Develop applicable transient model and validated workflow. |
| drillstring buckling | Assess drillstring buckling. | UNKNOWN | Develop component/load model and independent benchmarks. |
| cementing design | Plan cement placement and volumes. | UNKNOWN | Develop multi-annulus and displacement workflow with independent comparison. |
| wellbore stability | Assess geomechanical stability. | UNKNOWN | Develop validated stress, pore pressure and uncertainty model. |
| full uncertainty-based anti-collision | Assess survey uncertainty and separation. | backend/src/drillai/engines/proximity.py | Add validated uncertainty model and independent workflow. |

## Mission 29 — historical program identity (PARTIAL)

A procedure now displays the exact pinned program revision state separately from current link eligibility and an actionable reason. A newer draft does not change an approved historical revision into a missing record; superseded, corrupt, missing and cross-scope records are distinguished. A current controlled export still fails closed on ineligible links. The existing real two-well pilot covers explicit re-linking and scope rejection. This is not multi-annulus engineering, complete design or field qualification. See [Mission 29](mission-reports/MISSION29-REPORT-EN.md). The preceding 18-area historical table and all 22 domain gap/dependency/acceptance rows remain open; earliest-functional dates remain UNKNOWN.

## Mission 30 — conflict protection (PARTIAL)

Source refresh rejects a conflicting quantity rather than silently selecting a known master value; the client must reconcile it explicitly. The synthetic two-well pilot also selects the persisted run from history and checks its exact identity inside a named result region. Full field-level resolution and multi-annulus design remain open. [Report](mission-reports/MISSION30-REPORT-EN.md). The 18-area history, 22-domain dependency table and 16-engine index are retained without promotion.

## Mission 32 — partial
A limited, explicitly declared Newtonian laminar circulation scenario is persisted with fluid, assembly, architecture and survey revisions. It is not a general BHA/catalogue, field-qualified hydraulics, or Program/Procedure scenario integration. The 17 prior engines, 18 product areas and 22 inherited domains retain their previous statuses and UNKNOWNs.
