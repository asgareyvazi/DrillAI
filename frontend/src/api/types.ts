/**
 * API response types — mirrors of the backend contract.
 *
 * Hand-maintained mirrors of the FastAPI responses, checked against the running server rather than
 * guessed. List endpoints return `{items, total, …}` envelopes; single-resource endpoints return the
 * resource. Where the backend reports "not computed" the contract carries the *reason* as data
 * (for example `not_evaluated`), so no component can silently substitute a default for a number the
 * platform never calculated.
 */

// --------------------------------------------------------------------------- shared

export type ActionLevel = 'L0' | 'L1' | 'L2' | 'L3' | 'L4' | 'L5'

export interface Page<T> {
  items: T[]
  total: number
  limit?: number
  offset?: number
}

export interface FieldProvenance {
  /** Where a value came from: table/field, engine output, document region, or user entry. */
  source: string
  /** Optional human label for the source. */
  source_kind?: string
  observed_at?: string | null
  confidence?: number | null
  evidence_ref?: string | null
}

// --------------------------------------------------------------------------- assets

/**
 * The canonical well vocabularies, as the server defines them.
 *
 * These are unions rather than `string` because the vocabulary is a *contract*: `development` is a
 * word the platform deliberately does not use (`assets/vocabulary.py`), and a well type that is not
 * one of these is a server bug or a schema drift, not a value a screen should render.
 */
export type WellType =
  | 'exploration'
  | 'appraisal'
  | 'development_producer'
  | 'development_injector'
  | 'observation'
  | 'water_source'
  | 'disposal'
  | 'sidetrack'
  | 'reentry'

export type WellStatus =
  | 'planned'
  | 'permitting'
  | 'drilling'
  | 'completing'
  | 'producing'
  | 'shut_in'
  | 'intervention'
  | 'suspended'
  | 'abandoned'
  | 'p&a'

export type WellborePurpose =
  | 'original'
  | 'sidetrack'
  | 'bypass'
  | 'reentry'
  | 'reamed'
  | 'pilot'
  | 'contingency'

export type WellboreStatus = 'planned' | 'drilling' | 'suspended' | 'abandoned'
export type SectionStatus = 'planned' | 'drilling' | 'drilled' | 'abandoned'
export type SectionKind =
  | 'conductor'
  | 'surface'
  | 'intermediate'
  | 'production'
  | 'liner'
  | 'tieback'
  | 'open_hole'
  | 'rathole'

export type ElevationDatum = 'rkb' | 'msl' | 'gl' | 'cf' | 'derrick_floor'

/** What a recorded section number *is*. The server classifies each one; the UI never guesses. */
export type SectionNumberSemantics = 'plan' | 'actual' | 'computed' | 'interpreted' | 'progress'

/**
 * One well, as the master-data contract exposes it.
 *
 * `field_id` and `rig_id` are the two references a well carries; the location and datum block is
 * present because a depth without a datum is not a depth. The free-form `attributes` bag the row also
 * has is deliberately absent: nothing permanent lives there, and offering it would be a second,
 * unvalidated way to hold master data the columns already model.
 */
export interface Well {
  id: string
  project_id: string | null
  field_id: string | null
  name: string
  uwi: string | null
  api_number: string | null
  well_type: WellType
  status: WellStatus
  spud_date: string | null
  release_date: string | null
  operator: string | null
  rig_id: string | null
  is_offshore: boolean
  surface_lat: number | null
  surface_lon: number | null
  kb_elevation_si: number | null
  ground_elevation_si: number | null
  water_depth_si: number | null
  elevation_datum: ElevationDatum
  slot: string | null
  pad_name: string | null
  total_depth_planned_si: number | null
  twin_state: string
  objectives: string | null
  target_formations: string[]
  tags: string[]
  created_at?: string
  /**
   * The version a client read. It is sent back on an edit so the server can refuse a write that would
   * overwrite somebody else's; without it there is nothing for a stale write to be stale against.
   */
  updated_at?: string
}

export interface Wellbore {
  id: string
  well_id: string
  name: string
  purpose: WellborePurpose
  sequence: number
  /** The hole this one was drilled from. Lineage is structured; it is never inferred from a name. */
  parent_wellbore_id: string | null
  status: WellboreStatus
  is_active: boolean
  datum: ElevationDatum
  kickoff_md_si: number | null
  planned_td_md_si: number | null
  planned_td_tvd_si: number | null
  actual_td_md_si: number | null
  actual_td_tvd_si: number | null
  created_at?: string
  updated_at?: string
}

export interface WellSection {
  id: string
  wellbore_id: string
  sequence: number
  name: string
  kind: SectionKind
  status: SectionStatus
  hole_diameter_si: number | null
  hole_diameter_nominal: string | null
  planned_top_md_si: number | null
  planned_bottom_md_si: number | null
  actual_top_md_si: number | null
  actual_bottom_md_si: number | null
  /**
   * Where the hole is *now* — and `null` when nobody has recorded one. A planned bottom is never
   * substituted for it: an un-drilled section has no current depth, and saying otherwise is the most
   * misleading thing a depth readout can do.
   */
  current_md_si: number | null
  casing_od_si: number | null
  casing_od_nominal: string | null
  casing_weight_si: number | null
  casing_grade: string | null
  casing_connection: string | null
  casing_top_md_si: number | null
  casing_shoe_md_si: number | null
  cement_top_md_si: number | null
  cement_planned_top_md_si: number | null
  mud_weight_si: number | null
  mud_weight_min_si: number | null
  mud_weight_max_si: number | null
  pore_pressure_gradient_si: number | null
  fracture_gradient_si: number | null
  collapse_gradient_si: number | null
  lot_fit_equivalent_mw_si: number | null
  pressure_source: string | null
  is_planned_only: boolean
  notes: string | null
  /** Which recorded number is a plan, which is measured, which is interpreted. Sent by the server. */
  semantics: Partial<Record<string, SectionNumberSemantics>>
  created_at?: string
  updated_at?: string
}

/** A field: master data one level above the well, and one below the project. */
export interface Field {
  id: string
  project_id: string
  name: string
  aliases: string[]
  country: string | null
  basin: string | null
  water_depth_si: number | null
  centroid_lat: number | null
  centroid_lon: number | null
  status: string
  notes: string | null
  created_at?: string
  updated_at?: string
}

/** A rig, as reference data: enough to choose one and to see whether it is already working. */
export interface Rig {
  id: string
  name: string
  contractor: string | null
  rig_type: string | null
  status: string
  country: string | null
  current_well_id: string | null
}

/** One governance-ledger entry: who did what, to which record, and what changed. */
export interface AuditLogEntry {
  id: string
  occurred_at: string | null
  actor_kind: string
  actor_id: string | null
  actor_display: string | null
  action: string
  action_level: string
  resource_kind: string
  resource_id: string | null
  outcome: string
  permission_decision: Record<string, unknown>
  details: Record<string, unknown>
  before: Record<string, unknown>
  after: Record<string, unknown>
  request_id: string | null
}

/**
 * The states a resource may legally move to next, as the server computes them.
 *
 * The menu a screen renders comes from this list rather than from a second copy of the transition
 * table in the frontend — the drift that produces a button the API refuses.
 */
export interface WithTransitions {
  allowed_transitions?: string[]
}

export interface WellboreLineage {
  items: Array<Wellbore & WithTransitions>
  total: number
  root_id: string
  wellbore_id: string
}

export interface WellStructure {
  well: Well & WithTransitions & { active_wellbore_id: string | null }
  field: Field | null
  rig: Rig | null
  wellbores: Array<
    Wellbore & WithTransitions & { sections: WellSection[]; counts: Record<string, number> }
  >
  /** How much context hangs off the well in total, per kind. */
  counts: Record<string, number>
}

export interface Project {
  id: string
  name: string
  code: string | null
  operator: string | null
  country: string | null
  basin: string | null
  status: string
  phase: string
  description: string | null
  well_count?: number
}

// --------------------------------------------------------------------------- drilling state

/** A value read from the well's records, with where it came from. Verified against the API. */
export interface MeasuredValue {
  key: string
  label: string
  value: number | string
  unit: string | null
  source: string
  source_id: string | null
  observed_at: string | null
  observed_at_basis: string
  received_at: string | null
  age_seconds: number | null
  freshness: string | null
  quality: string | null
  evidence_ref: string | null
  note: string | null
}

export interface WellProgress {
  wellbore_id: string | null
  wellbore_name: string | null
  current_md_si: number | null
  /** Which recorded field the current depth came from — never assumed. */
  current_md_source: string | null
  planned_td_md_si: number | null
  planned_bottom_md_si: number | null
  actual_bottom_md_si: number | null
  depth_variance_si: number | null
  percent_planned_depth: number | null
  percent_basis: string | null
  current_section: WellSection | null
  section_count: number
  sections_started: number
  source: string
  note: string | null
}

export interface OperationSummary {
  id: string
  name: string
  code: string | null
  kind: string | null
  phase: string | null
  status: string
  operation_class: string | null
  sequence: number | null
  planned_start: string | null
  planned_start_basis: string
  planned_end: string | null
  planned_end_basis: string
  actual_start: string | null
  actual_start_basis: string
  actual_end: string | null
  actual_end_basis: string
  planned_duration_hours: number | null
  planned_duration_basis: string
  actual_duration_hours: number | null
  actual_duration_basis: string
  duration_variance_hours: number | null
  npt_hours: number | null
  npt_hours_basis: string
  depth_from_md_si: number | null
  depth_from_md_basis: string
  depth_to_md_si: number | null
  depth_to_md_basis: string
  is_productive: boolean | null
  data_quality: string | null
  source: string | null
}

export interface OperationWindow {
  current: OperationSummary | null
  previous: OperationSummary | null
  next: OperationSummary | null
  next_basis: string
  next_note: string | null
  current_basis: string | null
  recent: OperationSummary[]
}

/**
 * One row of the NPT Pareto (verified against `GET /wells/{id}/npt`).
 *
 * `operator_controllable` is tri-state: `true`, `false`, or `null` when the loss was recorded but its
 * controllability was never established. The UI must not fold `null` into either other bucket.
 */
export interface NptCategoryRow {
  key: string
  label: string
  hours: number
  occurrences: number
  percent_of_total: number
  cumulative_percent: number
  operator_controllable: boolean | null
}

export interface NptCase {
  id: string
  source: string
  title: string
  category: string
  subcategory: string | null
  code: string | null
  cause: string | null
  hours: number | null
  started_at: string | null
  started_at_basis: string
  ended_at: string | null
  ended_at_basis: string
  hours_basis: string
  hours_source?: 'explicit_npt_hours' | 'generic_event_duration' | 'operation_npt_hours' | 'missing' | 'unknown'
  depth_md_si: number | null
  section_id: string | null
  operation_id: string | null
  operator_controllable: boolean | null
  confidence: number | null
  classification_source: string
  evidence_ref: string | null
  document_id: string | null
  source_record_id: string | null
  note: string | null
}

export interface NptSummary {
  total_hours: number
  basis: string
  hours_from_events: number
  hours_from_operations: number
  event_count: number
  measured_hours_total: number
  productive_hours: number
  denominator_hours: number
  generated_at: string
  scope: {
    well_id: string
    section_id: string | null
    operation_id: string | null
    since: string | null
    until: string | null
    time_window_applied: boolean
  }
  metric_contract: Record<string, string | null>
  percent_of_well_time: number | null
  by_hours: number
  controllable_hours: number
  uncontrollable_hours: number
  unknown_controllability_hours: number
  cases: NptCase[]
  cases_truncated?: boolean
  case_limit?: number
  by_category: NptCategoryRow[]
  by_code: NptCategoryRow[]
  by_section: NptCategoryRow[]
  by_operation: NptCategoryRow[]
  by_month: Array<{ month: string; hours: number }>
  offset_comparison: Record<string, unknown> | null
  interval_reconciliation?: {
    status: 'complete_for_matching_events' | 'unavailable_incomplete' | 'unavailable_limit' | 'unavailable_no_evidence'
    union_hours: number | null
    overlap_hours: number | null
    invalid_event_count: number | null
    missing_npt_hours_count?: number | null
    scoped_event_count?: number | null
    unassignable_time_count?: number | null
    outside_window_count?: number | null
    overlapping_window_count?: number | null
    blocker_reason_counts?: Record<string, number> | null
    blockers?: Array<{
      event_id: string | null
      source_document_id: string | null
      source_record_id: string | null
      reason: string
    }> | null
    blockers_truncated?: boolean | null
    explicit_npt_row_sum?: {
      status: 'partial' | 'complete_for_matching_events' | 'unavailable_no_evidence' | 'unavailable_limit' | 'unavailable_numerical'
      known_row_sum_hours: number | null
      qualified_event_count: number | null
      missing_hours_count: number | null
      unqualified_hours_count: number | null
      invalid_hours_count: number | null
      unassignable_window_count: number | null
      outside_window_count: number | null
    }
  }
  notes: string[]
}

/** The headline NPT carried inside the well-state bundle — deliberately smaller than the summary. */
export interface NptHeadline {
  total_hours: number
  hours_from_operations: number
  event_count: number
  percent_of_well_time: number | null
  measured_hours_total: number
  note: string | null
}

export interface RiskItem {
  key: string
  label: string
  severity: string
  detail: string
  basis: string | null
  evidence_ref: string | null
}

/** Something the platform knows it does not have, and how to supply it. */
export interface MissingItem {
  key: string
  description: string
  why_it_matters: string
  how_to_supply: string
}

export interface TwinAspectSummary {
  id: string
  well_id: string
  wellbore_id: string | null
  section_id: string | null
  aspect: string
  state_kind: string
  schema_key: string
  schema_version: number
  payload: Record<string, unknown>
  summary: string | null
  confidence: number | null
  data_quality: string | null
  computed_at: string
  computed_by: string
  engine_run_id: string | null
  source_refs: string[]
  evidence_refs: string[]
  assumptions: string[]
  is_current: boolean
  content_hash: string
  valid_from: string
  valid_to: string | null
  supersedes_id: string | null
}

export interface DrillingState {
  well: Well
  progress: WellProgress
  operation: OperationWindow
  measured: MeasuredValue[]
  npt: NptHeadline
  twin: { aspects: string[]; aspect_count: number }
  risks: RiskItem[]
  documents: { documents: number; awaiting_ocr: number }
  counts: Record<string, number>
  missing: MissingItem[]
  generated_at?: string
}

export interface TwinState {
  well_id: string
  twin_state: string
  aspects: TwinAspectSummary[]
  current_state: Record<string, Record<string, TwinAspectSummary>>
}

export interface TimelineEntry {
  kind: string
  id: string
  at: string | null
  end_at: string | null
  time_basis: string | null
  end_time_basis: string | null
  title: string
  summary: string | null
  status: string | null
  category: string | null
  operation_id: string | null
  section_id: string | null
  depth_md_si: number | null
  duration_hours: number | null
  severity: string | null
  npt: boolean
  npt_hours: number | null
  evidence_refs: string[]
  document_id: string | null
  links: Record<string, string>
  attributes?: Record<string, unknown>
}

// --------------------------------------------------------------------------- operations & events

export interface OperationCreatePayload {
  project_id?: string | null
  well_id: string
  wellbore_id: string
  section_id?: string | null
  name: string
  operation_class?: 'actual' | 'plan' | 'forecast'
  kind?: string
  phase?: string | null
  status?: string
  planned_start?: string | null
  planned_start_basis?: string
  planned_end?: string | null
  planned_end_basis?: string
  actual_start?: string | null
  actual_start_basis?: string
  actual_end?: string | null
  actual_end_basis?: string
  actual_duration_hours?: number | null
  actual_duration_basis?: string
  depth_from_md_si?: number | null
  depth_from_md_basis?: string
  depth_to_md_si?: number | null
  depth_to_md_basis?: string
  npt_hours?: number | null
  npt_hours_basis?: string
  is_productive?: boolean | null
  remarks?: string | null
  source_kind?: string
}

export interface EventCreatePayload {
  well_id: string
  operation_id?: string | null
  title: string
  kind?: string
  severity?: string
  occurred_at?: string | null
  occurred_at_basis?: string
  ended_at?: string | null
  ended_at_basis?: string
  description?: string | null
  duration_hours?: number | null
  duration_basis?: string
  depth_md_si?: number | null
  depth_md_basis?: string
  depth_tvd_si?: number | null
  depth_tvd_basis?: string
  npt_hours?: number | null
  npt_hours_basis?: string
  cost_usd?: number | null
  cost_basis?: string
  npt_category?: string | null
  is_npt?: boolean | null
  root_cause?: string | null
  cause_basis?: 'recorded' | 'inferred' | 'unknown'
  classification_source?: 'recorded' | 'derived' | 'unclassified'
  source_kind?: string
}

/**
 * One operation, as the operations API serialises it.
 *
 * `is_planned` is derived by the backend (`operation_class` is the authority), and the provenance
 * fields are part of the contract on purpose: a promoted operation is not the same claim as one a
 * person entered, and a screen that cannot tell them apart renders them identically.
 */
export interface OperationRow {
  id: string
  project_id: string | null
  well_id: string | null
  wellbore_id: string | null
  section_id: string | null
  parent_operation_id: string | null
  predecessor_operation_id: string | null
  operation_class: string
  is_planned: boolean
  sequence: number
  code: string | null
  name: string
  kind: string
  phase: string
  status: string
  planned_start: string | null
  planned_start_basis: string
  planned_end: string | null
  planned_end_basis: string
  actual_start: string | null
  actual_start_basis: string
  actual_end: string | null
  actual_end_basis: string
  planned_duration_hours: number | null
  planned_duration_basis: string
  actual_duration_hours: number | null
  actual_duration_basis: string
  depth_from_md_si: number | null
  depth_from_md_basis: string
  depth_to_md_si: number | null
  depth_to_md_basis: string
  hole_diameter_si: number | null
  hole_diameter_basis: string
  is_productive: boolean | null
  npt_hours: number | null
  npt_hours_basis: string
  invisible_lost_time_hours: number | null
  invisible_lost_time_basis: string
  cost_usd: number | null
  cost_basis: string
  source: string | null
  source_kind: string | null
  source_document_id: string | null
  source_record_id: string | null
  promotion_fingerprint: string | null
  data_quality: string | null
  remarks: string | null
  is_demo_fixture: boolean | null
  created_at: string | null
  updated_at: string | null
  /** Statuses this operation may move to next. Empty means it is terminal. */
  allowed_transitions: string[]
  /** The before/after of the last correction, when the API returns one. */
  changes?: Array<{ field: string; before: unknown; after: unknown }>
}

/**
 * One event.
 *
 * `kind` is what happened; `npt_category` and `npt_hours` are how it is accounted for; `cause_basis`
 * says who established the cause (`recorded`, `inferred`, `unknown`). They are separate fields
 * because they are separate claims.
 */
export interface EventRow {
  id: string
  project_id: string | null
  well_id: string | null
  wellbore_id: string | null
  section_id: string | null
  operation_id: string | null
  kind: string
  category: string | null
  title: string
  description: string | null
  occurred_at: string | null
  occurred_at_basis: string
  unqualified_occurred_at?: string | null
  ended_at: string | null
  ended_at_basis: string
  unqualified_ended_at?: string | null
  duration_hours: number | null
  duration_basis: string
  depth_md_si: number | null
  depth_md_basis: string
  depth_tvd_si: number | null
  depth_tvd_basis: string
  severity: string
  status: string
  is_npt: boolean
  npt_code: string | null
  npt_category: string | null
  npt_hours: number | null
  npt_hours_basis: string
  cost_usd: number | null
  cost_basis: string
  root_cause: string | null
  cause_basis: string
  classification_source: string
  immediate_action: string | null
  corrective_action: string | null
  source: string | null
  source_kind: string | null
  source_document_id: string | null
  source_record_id: string | null
  promotion_fingerprint: string | null
  evidence_ref: string | null
  tags: string[]
  is_demo_fixture: boolean | null
  created_at: string | null
  updated_at: string | null
  allowed_transitions: string[]
}

/** A page of the merged timeline, with the keyset position of the next page when there is one. */
export interface TimelinePage {
  entries: TimelineEntry[]
  count: number
  kinds_available: string[]
  /** `null` on a short page: the end of the timeline. Pass back unchanged to continue. */
  next_cursor: string | null
}

// --------------------------------------------------------------------------- documents & evidence

export interface DocumentRow {
  id: string
  project_id: string | null
  well_id: string | null
  wellbore_id: string | null
  section_id: string | null
  operation_id: string | null
  doc_type: string
  title: string
  document_number: string | null
  revision: string | null
  issue_date: string | null
  period_start: string | null
  period_end: string | null
  language: string | null
  page_count: number
  status: string
  extraction_summary: {
    pages: number
    regions: number
    chunks: number
    records: number
    evidence_links: number
    extractors: Record<string, string>
    doc_type: string
  }
  has_tables: boolean
  has_figures: boolean
  /** A scan or image-only PDF: extraction produced nothing until OCR runs. */
  ocr_required: boolean
  /**
   * The stored bytes this document was read from. Two documents may share one artifact — the same
   * report filed against two wells — which is why identity is per document, not per file.
   */
  raw_artifact_id: string | null
  /** Content-derived identity: sha256 of the bytes, scope, type and revision, in that order. */
  logical_key: string | null
  is_demo_fixture: boolean
  created_at: string
}

/** One row an extractor produced, with the method and version that produced it. */
export interface ExtractionRecord {
  id: string
  document_id: string
  /** The extractor's record kind, e.g. `operation_row`, `report_header`, `mud_property`. */
  record_type: string
  payload: Record<string, unknown>
  payload_truncated: boolean
  payload_schema_key: string | null
  payload_schema_version: number | null
  page_number: number | null
  region_id: string | null
  depth_md_si: number | null
  depth_md_basis: string
  depth_tvd_si: number | null
  depth_tvd_basis: string
  observed_at: string | null
  observed_at_basis: string
  /** How the row was read (`regex_header`, `table_row`, `label_value`, …) and by which version. */
  method: string | null
  method_version: string | null
  confidence: number | null
  /** `extracted` (a machine wrote it), `rule_validated`, `human_validated`, `rejected`, `superseded`. */
  validation_state: string
  /** Compare-and-swap version for the human review lifecycle, independent of payload schema version. */
  review_version: number
  /** True only when a unit-inferred record was explicitly reviewed in this exact version. */
  unit_inference_review_required?: boolean
  unit_inference_reviewed?: boolean
  validated_by: string | null
  validated_at: string | null
  validation_notes: string
  validation_notes_truncated: boolean
  /** True when the extractor could not tell which region the value came from; `region_id` is null. */
  region_unknown: boolean
  /** Which named rule accepted the row, when a rule did. Null for machine-only extraction. */
  validation_rule: string | null
  quality_flags: string[]
  unit_context: Record<string, string>
  promoted_to_kind: string | null
  promoted_to_id: string | null
  is_demo_fixture: boolean
}

export interface ExtractedRecordReviewChanges {
  payload?: Record<string, unknown>
  unit_inference_reviewed?: boolean
  observed_at?: string | null
  depth_md_si?: number | null
  depth_tvd_si?: number | null
}

export interface ExtractedRecordReviewRequest {
  expected_version: number
  decision: 'validate' | 'reject'
  reason: string
  changes: ExtractedRecordReviewChanges
}

export interface DocumentChunk {
  id: string
  chunk_index: number
  kind: string
  page_number: number | null
  /** The region of the page this chunk was cut from — the link that makes its text traceable. */
  region_id: string | null
  section_id: string | null
  depth_from_si: number | null
  depth_to_si: number | null
  text: string
  token_estimate: number | null
}

/** One ingestion attempt: what ran, what it produced, and whether it succeeded. */
export interface IngestionJob {
  id: string
  document_id: string
  raw_artifact_id: string | null
  status: string
  trigger: string
  pipeline: Record<string, unknown>
  stats: DocumentRow['extraction_summary']
  extractor_versions: Record<string, string>
  attempts: number
  started_at: string | null
  finished_at: string | null
  duration_ms: number | null
  error: string | null
  warnings: string[]
  trace_id: string | null
}

export interface DocumentDetail {
  document: DocumentRow
  ingestion_jobs: IngestionJob[]
  ingestion_job_count?: number
  ingestion_jobs_returned?: number
  ingestion_jobs_truncated?: boolean
  next_ingestion_job_offset?: number | null
  ingestion_jobs_limit?: number
  ingestion_jobs_offset?: number
  region_count: number
  chunks: DocumentChunk[]
  records: ExtractionRecord[]
  evidence_links: EvidenceItem[]
}

export type SurveyTrajectoryKind =
  | 'plan'
  | 'design'
  | 'actual'
  | 'revised'
  | 'proposed'
  | 'interpolated'
  | 'anti_collision'

export interface SurveyTrajectorySummary {
  id: string
  wellbore_id: string
  name: string
  kind: SurveyTrajectoryKind
  version: number
  is_current: boolean
  datum: string
  datum_provenance: string
  azimuth_reference: string | null
  azimuth_reference_id: string | null
  source_document_id: string | null
  engine_run_id: string | null
  station_count: number
  total_md_si: number | null
  total_tvd_si: number | null
  max_inclination_deg: number | null
  revision_reason: string | null
  calculation_state: string
  engineering_acceptance: string
  created_by: string | null
  created_at: string | null
  updated_at: string | null
}

export interface SurveyTrajectoryStation {
  id: string
  trajectory_id: string
  wellbore_id: string
  station_index: number
  md_si: number
  inclination_deg: number
  azimuth_deg: number
  input_azimuth_deg: number | null
  input_azimuth_reference: string | null
  input_azimuth_reference_id: string | null
  tvd_si: number
  ns_si: number
  ew_si: number
  tvdss_si: number | null
  dls_deg_per_30m: number | null
  build_rate_deg_per_30m: number | null
  turn_rate_deg_per_30m: number | null
  closure_distance_si: number | null
  closure_azimuth_deg: number | null
  vertical_section_si: number | null
  toolface_deg: number | null
  source: string
  measured_at: string | null
  measured_at_provenance: string
  grid_correction_deg: number | null
  quality_flags: string[]
  method: string | null
  engine_version: string | null
  evidence_ref: string | null
  raw_source: Record<string, unknown>
  raw_source_truncated: boolean
}

export interface SurveyTrajectoryDetail extends SurveyTrajectorySummary {
  notes: string | null
  target_formation_id: string | null
  validation: Record<string, unknown>
  validation_truncated: boolean
  unit_contract: Record<string, unknown>
  engine_key: string | null
  engine_version: string | null
  inputs_hash: string | null
  outputs_hash: string | null
  warnings: unknown[]
  violations: unknown[]
  assumptions: unknown[]
  limitations: unknown[]
}

export interface SurveyTrajectoryResponse {
  trajectory: SurveyTrajectoryDetail
  stations: SurveyTrajectoryStation[]
  history: SurveyTrajectorySummary[]
  station_count_returned: number
}

export interface SurveyComparisonItem {
  md_si: number
  state: 'added' | 'removed' | 'matched_exact_md'
  baseline_station_id: string | null
  current_station_id: string | null
  baseline: Record<string, number | null>
  current: Record<string, number | null>
  delta: Record<string, number | null>
}

export interface SurveyComparison {
  comparison_basis: string
  unit_contract: Record<string, unknown>
  baseline: SurveyTrajectorySummary
  current: SurveyTrajectorySummary
  matched_count: number
  added_count: number
  removed_count: number
  items: SurveyComparisonItem[]
}

export interface SurveyInputStationPayload {
  md_value: number
  md_unit: 'm' | 'ft'
  inclination_value: number
  inclination_unit: 'deg' | 'rad'
  azimuth_value: number
  azimuth_unit: 'deg' | 'rad'
  azimuth_reference: 'grid' | 'true' | 'magnetic' | 'unknown'
  azimuth_reference_id?: string | null
  grid_correction_value?: number | null
  grid_correction_unit?: 'deg' | 'rad'
  source?: string
  toolface_value?: number | null
  toolface_unit?: 'deg' | 'rad'
  source_station_id?: string | null
}

export interface SurveyCreatePayload {
  wellbore_id: string
  name: string
  kind: SurveyTrajectoryKind
  expected_current_version: number
  base_trajectory_id?: string | null
  reason: string
  datum: 'rkb' | 'msl' | 'gl' | 'cf' | 'derrick_floor' | 'unknown'
  kb_elevation_value?: number | null
  kb_elevation_unit?: 'm' | 'ft'
  target_azimuth_reference?: 'grid' | 'true' | 'magnetic' | null
  target_azimuth_reference_id?: string | null
  vertical_section_azimuth_value?: number | null
  vertical_section_azimuth_unit?: 'deg' | 'rad'
  vertical_section_azimuth_reference?: 'grid' | 'true' | 'magnetic' | 'unknown'
  vertical_section_azimuth_reference_id?: string | null
  max_dls_limit?: number | null
  max_inclination_limit?: number | null
  stations: SurveyInputStationPayload[]
}

export interface SurveyImportPayload extends Omit<SurveyCreatePayload, 'stations'> {
  source_document_id: string
  selected_record_ids: string[]
}

/** region → extraction → record, as the backend builds it. */
export interface DocumentProvenanceLink {
  record: ExtractionRecord
  region: {
    id: string
    page_number: number | null
    region_kind: string
    bbox: Record<string, number> | null
    text_excerpt?: string | null
  } | null
  document: { id: string; title: string } | Record<string, unknown>
}

export interface DocumentProvenance {
  document_id: string
  extraction_summary: DocumentRow['extraction_summary']
  chain: DocumentProvenanceLink[]
  region_count: number
  record_count: number
}

export interface EvidenceItem {
  id: string
  subject_kind: string
  subject_id: string
  evidence_kind: string
  evidence_id: string
  document_id: string
  region_id: string | null
  page_number: number | null
  well_id: string | null
  locator: Record<string, unknown>
  excerpt: string | null
  confidence: number | null
  relevance: number | null
  weight: number | null
  method: string | null
  /**
   * Mechanical, not semantic: the excerpt was found in the text it claims to come from. The check
   * that produced it — `region_text`, `page_text`, `mismatch` or `unavailable` — is reported
   * alongside, because "not verified" and "could not be checked" are different failures.
   */
  quote_verified: boolean
  quote_check: string | null
  created_at: string
}

export interface EvidenceSummary {
  link_count: number
  verified_quotes: number
  documents_referenced: number
  mean_confidence: number | null
  by_kind: Record<string, number>
  limitations: string[]
}

/** A record that was deliberately *not* promoted, with the reason it was left alone. */
export interface PromotionPlanRow {
  record_id: string
  record_type: string
  reason: string
}

/**
 * What a DDR promotion run did, exactly as the backend reports it.
 *
 * The identifiers are lists, not counts: `operations_created` names the rows that were written, so a
 * reviewer can follow one to the operation it became. The counts are derived from those lists by the
 * backend (`counts`) rather than recomputed here — two places computing the same number is how the
 * two end up disagreeing.
 */
export interface DdrProcessingReport {
  document_id: string
  well_id: string | null
  doc_type: string
  dry_run: boolean
  /** Ids of the operations written by this run; empty on a reprocess, which links instead. */
  operations_created: string[]
  /** Extracted records whose operations already existed: linked, not duplicated. */
  operations_linked: string[]
  events_created: string[]
  /** Existing open derived events refreshed on retry; in a dry run, these are prospective updates. */
  events_updated: string[]
  /** The twin revisions the run wrote; a dry run marks each with `dry_run: "true"`. */
  twin_aspects: Array<{ aspect: string; state_kind: string; id?: string; dry_run?: string }>
  trajectory_stations_created: number
  records_promoted: string[]
  records_needing_review: string[]
  not_promoted: PromotionPlanRow[]
  warnings: string[]
  npt_hours_classified: number
  operations_hours: number
  counts: {
    operations: number
    operations_linked: number
    events: number
    events_updated: number
    twin_aspects: number
    trajectory_stations: number
    promoted: number
    needs_review: number
  }
}

// --------------------------------------------------------------------------- engines

export interface UnitDisplayConversion {
  unit_symbol: string | null
  registry_symbol: string | null
  factor: number | null
  offset: number | null
  supported: boolean
  behavior: string
}

/** Authoritative per-numeric-value unit metadata; unknown means no conversion is permitted. */
export interface EngineValueUnitContract {
  status: 'declared' | 'unknown'
  value_unit: string | null
  registry_unit: string | null
  dimension: string | null
  canonical_unit: string | null
  unit_system_basis: string
  semantic: string | null
  source: string
  description: string | null
  description_status: 'declared' | 'not_declared'
  unknown_reason: string | null
  requested_display_unit: string | null
  precision: number
  display_units: {
    si: UnitDisplayConversion
    metric_engineering: UnitDisplayConversion
    field_us: UnitDisplayConversion
  }
}

export interface EngineUnitContract {
  contract_version: string
  unit_system: string
  unit_system_basis: string
  input_units?: Record<string, string>
  output_units?: Record<string, string>
  input_fields: Record<string, EngineValueUnitContract>
  output_fields: Record<string, EngineValueUnitContract>
  violation_fields?: Record<string, EngineValueUnitContract>
  input_schema_fields?: Record<string, EngineValueUnitContract>
  output_schema_fields?: Record<string, EngineValueUnitContract>
  unknown_unit_policy?: string
}

export interface EngineListItem {
  key: string
  name: string
  version: string
  domain_pack: string
  category: string
  summary: string
  consumes: string[]
  produces: string[]
  parameters: Record<string, unknown>
  assumptions: string[]
  limitations: string[]
  references: string[]
  tags: string[]
  deterministic: boolean
  action_level: ActionLevel
  requires_well_context: boolean
  validation_status: string
  input_schema: Record<string, unknown>
  output_schema: Record<string, unknown>
  unit_contract: EngineUnitContract
}

export interface EngineRunListItem {
  id: string
  engine_key: string
  engine_version: string
  status: string
  subject_kind: string
  subject_id: string
  well_id: string | null
  wellbore_id: string | null
  section_id: string | null
  inputs: Record<string, unknown>
  outputs: Record<string, unknown>
  units: EngineUnitContract
  inputs_hash: string
  outputs_hash: string
  assumptions: string[]
  limitations: string[]
  warnings: string[]
  constraint_violations: Array<Record<string, unknown>>
  is_feasible: boolean | null
  input_source_kind: string
  input_source_id: string | null
  triggered_by: string
  workflow_run_id: string | null
  node_run_id: string | null
  duration_ms: number | null
  created_at: string
}

export interface EngineRunEnvelope {
  engine_run_id: string
  engine: { key: string; version: string; validation_status: string }
  outputs: Record<string, unknown>
  units: EngineUnitContract
  warnings: string[]
  constraint_violations: Array<Record<string, unknown>>
  is_feasible: boolean
  assumptions: string[]
  limitations: string[]
  inputs_hash: string
  outputs_hash: string
}

// --------------------------------------------------------------------------- optimisation

export interface OptimisationUnitContract extends EngineUnitContract {
  value_units: Record<string, EngineValueUnitContract>
  objective_units: Record<string, EngineValueUnitContract>
}

export interface OptimisationTradeOff {
  objective: string
  sense: string
  best_candidate_id: string
  best_value: number
  worst_value: number
  spread: number
  unit_contract: EngineValueUnitContract
}

export interface OptimisationSensitivity {
  parameter: string
  objective: string
  spearman_rho: number
  samples: number
  interpretation: string
  unit_contracts: Record<string, EngineValueUnitContract>
}

export interface CandidateView {
  id: string
  label: string
  values: Record<string, unknown>
  value_units?: Record<string, EngineValueUnitContract>
  objectives: Record<string, number>
  objective_units?: Record<string, EngineValueUnitContract>
  rank: number
  is_pareto: boolean
  is_baseline: boolean
  score: number | null
  is_feasible: boolean
  constraint_results: Array<Record<string, unknown>>
  constraint_units: Record<string, EngineValueUnitContract>
  rejected_because: string[]
  explanation: string | null
  feasibility_margin: number | null
  predicted_metrics: Record<string, number>
  engine_run_ids: string[]
  evidence: Record<string, unknown>
  warnings: string[]
}

export interface ObjectiveComparison {
  candidate: number | null
  recommended: number | null
  sense: string | null
  unit?: string | null
  unit_contract?: EngineValueUnitContract | null
  delta?: number | null
}

export interface WhyNotEntry {
  candidate: string
  candidate_id: string
  kind: string
  reason: string
  comparison?: Record<string, ObjectiveComparison>
  constraints?: Array<Record<string, unknown>>
  constraint_units?: Record<string, EngineValueUnitContract>
}

export interface ObjectiveDefinition {
  key: string
  label: string
  sense: string
  source: string
  unit?: string | null
  description?: string
}

export interface OptimisationExplanation {
  optimization_run_id: string
  recommendation_id: string | null
  title: string | null
  status: string
  problem_key: string
  created_at: string | null
  objectives: Array<{ key: string; sense: string; unit?: string }>
  constraints: Array<Record<string, unknown>>
  decision_variables: Array<Record<string, unknown>>
  engine_keys: string[]
  candidates_evaluated: number
  feasible_count: number
  pareto_count: number
  value_units: Record<string, EngineValueUnitContract>
  objective_units: Record<string, EngineValueUnitContract>
  objective_contracts: Record<
    string,
    {
      source: string | null
      sense: string | null
      unit: string | null
      description: string | null
      unit_contract: EngineValueUnitContract | null
    }
  >
  recommended: CandidateView | null
  baseline: CandidateView | null
  candidates: CandidateView[]
  pareto_frontier: CandidateView[]
  available_options: CandidateView[]
  feasible_candidates: CandidateView[]
  why_not: WhyNotEntry[]
  objective_sources: Record<string, string>
  trade_offs: OptimisationTradeOff[]
  sensitivities: OptimisationSensitivity[]
  feasible_ranges: Record<string, { min: number; max: number; count: number }>
  feasible_range_units: Record<string, Record<string, EngineValueUnitContract>>
  pareto_unit_fields: Record<string, EngineValueUnitContract>
  unit_contract: OptimisationUnitContract | null
  infeasible: CandidateView[]
  engine_run_ids: string[]
  engine_versions: Record<string, string>
  not_evaluated: Record<string, string>
  notes: string[]
  provenance: Record<string, unknown>
}

export interface OptimisationObjectives {
  computable: ObjectiveDefinition[]
  not_evaluated: Record<string, string>
  note: string
}

export interface OptimisationResult {
  optimization_run_id: string
  recommendation_id: string | null
  explanation: OptimisationExplanation
  not_evaluated: Record<string, string>
}

// --------------------------------------------------------------------------- recommendations

export interface RecommendationRow {
  id: string
  domain: string
  kind: string
  title: string
  statement: string
  parameters: Array<Record<string, unknown>>
  rationale: string | null
  why_not: Array<Record<string, unknown>>
  assumptions: string[]
  constraints_applied: Array<Record<string, unknown>>
  alternatives: Array<Record<string, unknown>>
  sensitivities: Record<string, unknown>
  uncertainty: Record<string, unknown>
  confidence: number | null
  confidence_basis: string | null
  data_quality: string | null
  status: string
  action_level: ActionLevel
  engine_run_ids: string[]
  workflow_run_id: string | null
  offset_well_ids: string[]
  depth_from_md_si: number | null
  depth_to_md_si: number | null
  created_by: string
  created_by_kind: string
  created_at: string
}

// --------------------------------------------------------------------------- advisor & reports

export interface AdvisorNarrative {
  status: 'generated' | 'blocked_by_guardrail' | 'unavailable'
  text?: string | null
  provider?: string
  model?: string
  reason?: string
  note?: string
  usage?: Record<string, unknown>
  routing?: { reason: string[]; provider: string }
  guardrails?: { blocked: boolean; findings: Array<Record<string, unknown>> }
  guardrail?: string
  prompt_confined_to?: string[]
  grounding_refs?: Array<Record<string, unknown>>
}

export interface AdvisorCalculation extends Record<string, unknown> {
  engine_key: string
  engine_version: string
  statement: string
  outputs: Record<string, unknown>
  units: EngineUnitContract
  is_feasible: boolean | null
  warnings: string[]
  violations: Array<Record<string, unknown>>
  engine_run_id: string | null
  ran_at: string | null
  validation_status: string
  field_validation_required: boolean
  limitations: string[]
  provenance: Record<string, unknown>
  citations: Array<Record<string, unknown>>
  grounding: Record<string, unknown>
}

export interface AdvisorFact extends Record<string, unknown> {
  key: string
  statement: string
  value: unknown
  unit: string | null
  source: string
  source_id: string | null
  evidence_ref: string | null
  provenance: Record<string, unknown>
  citations: Array<Record<string, unknown>>
  grounding: Record<string, unknown>
}

export interface AdvisorAnswer {
  well_id: string
  question: string
  question_text: string
  generated_at: string
  facts: AdvisorFact[]
  calculations: AdvisorCalculation[]
  evidence: Array<Record<string, unknown>>
  inference: Array<Record<string, unknown>>
  recommendation: Array<Record<string, unknown>>
  unknown: Array<Record<string, unknown>>
  narrative: AdvisorNarrative | null
  context_used: Record<string, unknown>
  limitations: string[]
  grounding: Record<string, unknown>
  sections: Record<'facts' | 'calculations' | 'evidence' | 'inference' | 'recommendation' | 'unknown', number>
  sources: string[]
}

export interface AdvisorQuestion {
  key: string
  description: string
}

export interface AdvisorQuestionCatalogue {
  questions: AdvisorQuestion[]
  contract: Record<string, string>
}

export interface ReportSection {
  key: string
  title: string
  kind: 'facts' | 'calculations' | 'evidence' | 'recommendations' | 'assumptions'
  items: Array<Record<string, unknown>>
  note: string | null
  count: number
}

export interface Report {
  kind: string
  title: string
  well_id: string
  generated_at: string
  period_from: string | null
  period_to: string | null
  metadata: Record<string, unknown>
  sections: ReportSection[]
  section_kinds: string[]
  is_renderable: boolean
  rendering_note: string
}

export type ReportExportFormat = 'json' | 'pdf' | 'xlsx'
export type ReportExportLocale = 'en' | 'fa'

export interface ReportKind {
  key: string
  description: string
}

// --------------------------------------------------------------------------- versioned engineering products

export type EngineeringProductKind = 'program' | 'procedure'
export type EngineeringProductState = 'draft' | 'in_review' | 'approved' | 'superseded' | 'archived' | 'rejected'
export type EngineeringProductExportFormat = 'json' | 'markdown'

export interface EngineeringProductArtifact {
  id: string
  org_id: string
  kind: EngineeringProductKind
  title: string
  code: string | null
  status: EngineeringProductState
  current_version: number
  owner: string | null
  project_id: string | null
  well_id: string | null
  wellbore_id: string | null
  section_id: string | null
  operation_id: string | null
  domain_pack: string | null
  created_at: string | null
  updated_at: string | null
}

export interface EngineeringProductFinding {
  code: string
  severity: 'error' | 'warning' | 'info'
  message: string
  path: string | null
  details: Record<string, unknown>
}

export interface EngineeringProductValidation {
  state: 'blocked' | 'warnings' | 'passed'
  validated_at: string
  validated_by: string
  content_hash: string
  ruleset: string
  engine_finding_count: number
  engine_run_snapshots: Array<Record<string, unknown>>
  attached_engine_findings_fingerprint: string
  linked_program_state: EngineeringProductState | 'ineligible' | 'missing' | null
  field_acceptance: 'not_established'
  findings: EngineeringProductFinding[]
  finding_ids?: string[]
}

export interface EngineeringProductVersion {
  id: string
  artifact_id: string
  version: number
  state: EngineeringProductState
  schema_key: 'drilling_program' | 'controlled_procedure'
  schema_version: number
  payload: Record<string, unknown>
  authored_by: string | null
  authored_at: string | null
  reviewed_by: string | null
  reviewed_at: string | null
  approved_by: string | null
  approved_at: string | null
  approval_request_id: string | null
  change_reason: string | null
  supersedes_version_id: string | null
  content_hash: string | null
  validation_summary: {
    source_lineage?: Array<Record<string, unknown>>
    linked_program?: Record<string, unknown> | null
    validation?: EngineeringProductValidation | null
    [key: string]: unknown
  }
  engine_run_ids: string[]
  created_at: string | null
}

export interface EngineeringProductItem {
  artifact: EngineeringProductArtifact
  current_version: EngineeringProductVersion | null
}

export interface EngineeringProductApproval {
  id: string
  kind: string
  subject_kind: string | null
  subject_id: string | null
  status: string
  title: string
  required_role: string | null
  requested_by: string | null
  requested_at: string | null
  request_payload: Record<string, unknown>
  decided_by: string | null
  decided_at: string | null
  decision_note: string | null
}

export interface EngineeringProductCreatePayload {
  kind: EngineeringProductKind
  title: string
  code?: string | null
  project_id?: string | null
  wellbore_id?: string | null
  section_id?: string | null
  operation_id?: string | null
  payload: Record<string, unknown>
  linked_program_version_id?: string | null
}

export interface EngineeringProductRevisionPayload {
  expected_current_version: number
  change_reason: string
  payload: Record<string, unknown>
  linked_program_version_id?: string | null
  capacity_scenario?: { string_od_m: number; string_id_m: number } | null
  refresh_well_design?: boolean
  architecture_id?: string
  architecture_run_id?: string
}

export interface EngineeringProductDetail {
  artifact: EngineeringProductArtifact
  current_version: EngineeringProductVersion
  linked_program: Record<string, unknown> | null
  linked_program_current_state: EngineeringProductState | 'missing' | 'corrupt' | 'scope_mismatch' | null
  linked_program_eligibility: 'eligible' | 'ineligible' | null
  linked_program_eligibility_reason: 'missing' | 'corrupt' | 'scope_mismatch' | 'program_not_approved' | 'revision_not_current' | 'source_stale_or_integrity_unverified' | null
  approval_request: EngineeringProductApproval | null
  approval_history?: EngineeringProductApproval[]
}

export interface EngineeringProductVersionDetail {
  artifact: EngineeringProductArtifact
  version: EngineeringProductVersion
  well_design_current?: boolean | null
  architecture_current?: boolean | null
  topology_current?: boolean | null
  topology_changes?: string[]
  well_design_missing_basis?: string[]
  linked_program: Record<string, unknown> | null
  linked_program_current_state: EngineeringProductState | 'missing' | 'corrupt' | 'scope_mismatch' | null
  linked_program_eligibility: 'eligible' | 'ineligible' | null
  linked_program_eligibility_reason: 'missing' | 'corrupt' | 'scope_mismatch' | 'program_not_approved' | 'revision_not_current' | 'source_stale_or_integrity_unverified' | null
  approval_request: EngineeringProductApproval | null
  approval_history?: EngineeringProductApproval[]
}

// --------------------------------------------------------------------------- daily drilling reports

export type DailyReportStatus = 'draft' | 'submitted' | 'approved' | 'rejected' | 'withdrawn'
export type DailyReportExportFormat = 'json' | 'pdf' | 'docx' | 'xlsx'
export type DailyReportTimeBasis = 'observed' | 'reported' | 'calculated' | 'planned' | 'inferred' | 'unknown'
export type DailyReportResolutionState = 'manual' | 'proposed' | 'accepted' | 'corrected' | 'rejected' | 'unresolved'

export interface DailyReportParameter {
  key: string
  /** Domain dimension from the drilling measurement contract, not an inferred unit label. */
  dimension: string
  canonical_unit: string
  accepted_units: string[]
  required_depth_reference: string | null
}

export interface DailyReportCatalogue {
  parameters: DailyReportParameter[]
  activity_kinds: string[]
  operation_kinds: string[]
  npt_categories: string[]
  cause_bases: string[]
  shift_codes: string[]
  revision_statuses: DailyReportStatus[]
  source_kinds: string[]
  time_bases: DailyReportTimeBasis[]
  depth_references: string[]
  reconciliation_states: DailyReportResolutionState[]
}

export interface DailyReportActivityClassificationPreview {
  source_document_id: string | null
  source_record_id: string
  source_region_id: string | null
  source_page_number: number | null
  source_record_type: string
  source_validation_state: string
  source_review_version: number
  source_fingerprint: string | null
  source_extraction_method: string
  source_extraction_method_version: string | null
  method: 'deterministic_content_rules'
  source_text_truncated: boolean
  notice: string
  operation: {
    kind: string | null
    matched_text: string | null
    matched_pattern: string | null
    heuristic_score: number
  }
  npt: {
    category: string | null
    code: string | null
    matched_text: string | null
    matched_pattern: string | null
    heuristic_score: number
    is_operator_controllable: boolean | null
  }
}

export interface DailyReportActivityMetrics {
  well_id: string
  wellbore_id: string
  report_id: string
  report_date: string
  report_timezone: string
  revision_id: string
  revision_number: number
  revision_edit_version: number
  revision_status: DailyReportStatus
  revision_source_kind: 'manual' | 'import' | 'connector'
  revision_content_hash: string
  period_start_at: string | null
  period_end_at: string | null
  activity_count: number
  npt_activity_count: number
  npt_duration_included_count: number
  npt_duration_excluded_count: number
  npt_duration_excluded_by_basis: Record<'planned' | 'inferred' | 'unknown', number>
  npt_duration_total: { value: number | null; unit: 's' }
  npt_duration_coverage: 'not_applicable' | 'complete' | 'partial' | 'unavailable'
  calculation_method: 'sum_explicit_npt_durations_v1'
  note: string
}

export type DailyReportPeriodState =
  | 'no_approved_revision'
  | 'approved_revision_unavailable'
  | 'approved_revision_status_mismatch'
  | 'fingerprint_mismatch'
  | 'missing_both_bounds'
  | 'missing_start_bound'
  | 'missing_end_bound'
  | 'bounded'

export interface DailyReportPeriodIntegrityItem {
  report_id: string
  wellbore_id: string
  report_date: string
  report_timezone: string
  shift_code: string
  shift_label: string | null
  report_number: string | null
  approved_revision_number: number | null
  revision_status: DailyReportStatus | null
  revision_content_hash: string | null
  revision_fingerprint_verified: boolean
  period_start_at: string | null
  period_end_at: string | null
  period_state: DailyReportPeriodState
}

export interface DailyReportPeriodComparison {
  wellbore_id: string
  ordering_basis:
    | 'explicit_period_start_at_within_report_date_v1'
    | 'consecutive_report_dates_with_explicit_start_order_v1'
  previous_report_id: string
  previous_report_date: string
  previous_report_number: string | null
  previous_revision_number: number
  previous_period_end_at: string
  next_report_id: string
  next_report_date: string
  next_report_number: string | null
  next_revision_number: number
  next_period_start_at: string
  relationship: 'gap' | 'overlap' | 'contiguous'
  gap_seconds: number | null
  overlap_seconds: number | null
  unit: 's'
}

export interface DailyReportPeriodIntegrity {
  well_id: string
  wellbore_id: string | null
  items: DailyReportPeriodIntegrityItem[]
  comparisons: DailyReportPeriodComparison[]
  total: number
  limit: number
  truncated: boolean
  bounded_period_count: number
  unassessed_period_count: number
  unassessed_comparison_count: number
  comparison_method: 'approved_explicit_periods_by_report_date_and_start_v2'
  note: string
}

export interface DailyReportActivityInput {
  activity_kind: string
  operation_kind?: string | null
  npt_category?: string | null
  title: string
  description?: string | null
  start_at?: string | null
  start_time_basis?: DailyReportTimeBasis
  end_at?: string | null
  end_time_basis?: DailyReportTimeBasis
  duration_value?: number | null
  duration_unit?: string | null
  duration_basis?: DailyReportTimeBasis
  depth_from_value?: number | null
  depth_from_unit?: string | null
  depth_to_value?: number | null
  depth_to_unit?: string | null
  depth_reference?: string
  depth_basis?: DailyReportTimeBasis
  cause_basis?: string
  source_document_id?: string | null
  source_record_id?: string | null
  source_region_id?: string | null
  source_page_number?: number | null
  operation_id?: string | null
  event_id?: string | null
}

export interface DailyReportMeasurementInput {
  parameter_key: string
  value: number
  unit: string
  value_basis: DailyReportTimeBasis
  observed_at?: string | null
  time_basis?: DailyReportTimeBasis
  depth_value?: number | null
  depth_unit?: string | null
  depth_reference?: string | null
  depth_basis?: DailyReportTimeBasis
  source_document_id?: string | null
  source_record_id?: string | null
  source_region_id?: string | null
  source_page_number?: number | null
}

export interface DailyReportContentInput {
  period_start_at?: string | null
  period_end_at?: string | null
  summary?: string | null
  operations_summary?: string | null
  safety_notes?: string | null
  next_period_plan?: string | null
  environmental_notes?: string | null
  source_document_id?: string | null
  source_record_id?: string | null
  source_region_id?: string | null
  source_page_number?: number | null
  activities?: DailyReportActivityInput[]
  measurements?: DailyReportMeasurementInput[]
}

export interface DailyReportCreatePayload {
  wellbore_id: string
  report_date: string
  report_timezone: string
  shift_code: string
  shift_label?: string | null
  report_number?: string | null
  content: DailyReportContentInput
}

export interface DailyReportEditPayload {
  expected_edit_version: number
  reason: string
  content: DailyReportContentInput
}

export type DailyReportReconciliationTargetKind = 'revision_field' | 'report_identity' | 'activity' | 'measurement'
export type DailyReportReconciliationDecision = 'accepted' | 'corrected' | 'rejected' | 'unresolved'

export interface DailyReportFieldSource {
  field_key: string
  source_record_id: string
  source_path: string
}

export interface DailyReportImportPayload extends DailyReportCreatePayload {
  source_document_id: string
  source_record_id?: string | null
  source_region_id?: string | null
  source_page_number?: number | null
  field_sources?: DailyReportFieldSource[]
}

export interface DailyReportReconciliationPayload {
  expected_edit_version: number
  reason: string
  decisions: Array<{ target_key: string; decision: DailyReportReconciliationDecision }>
}

export interface DailyReportReconciliation {
  id: string
  target_key: string
  target_kind: DailyReportReconciliationTargetKind
  target_id: string | null
  field_key: string
  source_document_id: string
  source_record_id: string
  source_region_id: string | null
  source_page_number: number | null
  source_path: string
  source_review_version: number
  source_fingerprint: string
  source_value_hash: string
  proposed_value_hash: string
  proposal_matches_current: boolean
  resolution_state: Exclude<DailyReportResolutionState, 'manual'>
  reason: string | null
  decided_by: string | null
  decided_at: string | null
}

export interface DailyReportRevisionSummary {
  id: string
  report_id: string
  revision_number: number
  edit_version: number
  status: DailyReportStatus
  source_kind: string
  source_document_id: string | null
  source_record_id: string | null
  source_region_id: string | null
  source_page_number: number | null
  period_start_at: string | null
  period_end_at: string | null
  summary: string | null
  operations_summary: string | null
  safety_notes: string | null
  next_period_plan: string | null
  environmental_notes: string | null
  supersedes_revision_id: string | null
  created_by: string
  created_at: string | null
  updated_at: string | null
  submitted_by: string | null
  submitted_at: string | null
  decided_by: string | null
  decided_at: string | null
  decision_reason: string | null
  content_hash: string | null
}

export interface DailyReportActivity {
  id: string
  sequence: number
  activity_kind: string
  operation_kind: string | null
  npt_category: string | null
  title: string
  description: string | null
  start_at: string | null
  start_time_basis: DailyReportTimeBasis
  end_at: string | null
  end_time_basis: DailyReportTimeBasis
  duration_seconds: number | null
  duration_source_value: number | null
  duration_source_unit: string | null
  duration_basis: DailyReportTimeBasis
  depth_from_si: number | null
  depth_from_source_value: number | null
  depth_from_source_unit: string | null
  depth_to_si: number | null
  depth_to_source_value: number | null
  depth_to_source_unit: string | null
  depth_reference: string
  depth_basis: DailyReportTimeBasis
  cause_basis: string
  resolution_state: DailyReportResolutionState
  source_document_id: string | null
  source_record_id: string | null
  source_region_id: string | null
  source_page_number: number | null
  operation_id: string | null
  event_id: string | null
}

export interface DailyReportMeasurement {
  id: string
  parameter_key: string
  ordinal: number
  dimension: string
  canonical_unit: string
  value_si: number
  source_value: number
  source_unit: string
  accepted_input_value: number
  accepted_input_unit: string
  value_basis: DailyReportTimeBasis
  observed_at: string | null
  time_basis: DailyReportTimeBasis
  depth_si: number | null
  depth_source_value: number | null
  depth_source_unit: string | null
  depth_reference: string
  depth_basis: DailyReportTimeBasis
  resolution_state: DailyReportResolutionState
  source_document_id: string | null
  source_record_id: string | null
  source_region_id: string | null
  source_page_number: number | null
}

export interface DailyReportRevision extends DailyReportRevisionSummary {
  content_hash_verified: boolean
  activities: DailyReportActivity[]
  measurements: DailyReportMeasurement[]
  reconciliation: DailyReportReconciliation[]
}

export interface DailyReport {
  id: string
  well_id: string
  wellbore_id: string
  report_date: string
  report_timezone: string
  shift_code: string
  shift_label: string | null
  report_number: string | null
  identity_key: string
  latest_revision_number: number
  latest_approved_revision_number: number | null
  created_by: string
  created_at: string | null
  updated_at: string | null
  latest_revision: DailyReportRevisionSummary | null
}

export interface DailyReportList {
  items: DailyReport[]
  total: number
  limit: number
  offset: number
}

export interface DailyReportDetail {
  report: DailyReport
  latest_revision: DailyReportRevision
  latest_approved_revision: DailyReportRevisionSummary | null
}

export interface DailyReportRevisionDetail {
  report: DailyReport
  revision: DailyReportRevision
}

export interface DailyReportHistory {
  report: DailyReport
  items: DailyReportRevisionSummary[]
  total: number
  limit: number
  offset: number
}

export interface DailyReportMutationResponse {
  report: DailyReport
  revision: DailyReportRevision
}

export interface DailyReportDecisionPayload {
  expected_edit_version: number
  reason: string
}

// --------------------------------------------------------------------------- dependencies

export interface DependencyNode {
  key: string
  kind: string
  label: string
  action_level?: string | null
  validation_status?: string | null
}

export interface DependencyEdge {
  from: string
  to: string
  port: string
}

export interface DependencyGraph {
  nodes: DependencyNode[]
  edges: DependencyEdge[]
  ports: string[]
  generated_from: string
}

export interface ImpactEntry {
  engine_key: string
  engine_name: string
  version: string
  stale: boolean
  reason: string
  ran_before: boolean
  last_run_at: string | null
  outputs_hash: string | null
  affected_outputs: string[]
  recommended_inputs: string[]
}

export interface ImpactReport {
  well_id: string
  changed_ports: string[]
  unknown_ports: string[]
  affected: ImpactEntry[]
  recommendations_stale: boolean
  notes: string[]
}

// --------------------------------------------------------------------------- workflows

/**
 * A workflow definition, exactly as `workflow_out` serialises it.
 *
 * Note what is *not* here: a `well_id`. A definition is org/project scoped; the well belongs to the
 * run. Reading `workflow.well_id` gave `undefined` and produced unscoped runs, so the studio now asks
 * for the run's context explicitly instead of guessing it from the definition.
 */
export interface Workflow {
  id: string
  key: string
  name: string
  description: string | null
  category: string | null
  domain_pack: string
  project_id: string | null
  status: string
  current_version: number
  published_version_id: string | null
  is_template: boolean
  is_system_default: boolean
  is_editable: boolean
  forked_from_id: string | null
  owner: string | null
  tags: string[]
  permissions: string[]
  action_level: string
  created_at: string | null
  updated_at: string | null
}

/** The version metadata `GET /workflows/{id}` returns alongside the graph. */
export interface WorkflowVersionSummary {
  id: string
  version: number
  graph_hash: string
  node_count: number
  edge_count: number
  published_at: string | null
  validation: Record<string, unknown> | null
  notes: string | null
}

/** `GET /workflows/{id}` — the definition, the version it resolved to, and that version's graph. */
export interface WorkflowDetail {
  workflow: Workflow
  version: WorkflowVersionSummary
  graph?: WorkflowGraph | null
  summary?: Record<string, unknown>
}

/** `PUT /workflows/{id}/graph` — what the server actually created. */
export interface WorkflowVersionSaved {
  id: string
  version: number
  graph_hash: string
  node_count: number
  edge_count: number
  validation: Record<string, unknown> | null
  published_at: string | null
}

/** `POST /workflows/{id}/publish`. */
export interface WorkflowPublished {
  id: string
  workflow_id: string
  version: number
  graph_hash: string
  published_at: string | null
}

/** One row of `GET /workflows/{id}/versions`. */
/**
 * One row of a definition's version history, field for field.
 *
 * The list deliberately does not carry the graph: a history is a list of identities (hash, counts,
 * who, when, whether it is the published one), while the graph of a chosen version is fetched on
 * demand. It carries the validation error count so a history can show which versions were saved in a
 * state the server would refuse to publish.
 */
export interface WorkflowVersionHistoryRow {
  id: string
  version: number
  graph_hash: string
  node_count: number
  edge_count: number
  published_at: string | null
  created_at: string | null
  created_by: string | null
  change_reason: string | null
  notes: string | null
  validation_errors: number
}

export interface WorkflowGraphNode {
  id: string
  type: string
  name?: string | null
  config?: Record<string, unknown>
  inputs?: Record<string, unknown>
  on_error?: string
  retry?: Record<string, unknown>
  timeout_seconds?: number | null
  is_breakpoint?: boolean
  notes?: string | null
  position?: { x: number; y: number } | null
  action_level?: string | null
}

export interface WorkflowGraph {
  nodes: WorkflowGraphNode[]
  edges: Array<{
    id?: string | null
    source: string
    target: string
    source_handle?: string | null
    target_handle?: string | null
    condition?: string | null
    label?: string | null
    is_loop_back?: boolean
  }>
  variables?: Record<string, unknown>
  settings?: Record<string, unknown>
  version?: number
  description?: string | null
}

export interface WorkflowValidateIssue {
  code: string
  message: string
  severity: 'error' | 'warning'
  node_id: string | null
  edge_id?: string | null
  details?: Record<string, unknown>
}

/**
 * The server's validation report, field for field.
 *
 * `is_valid` is a computed field on the backend model, so it is present on every report — the
 * editor's `POST /workflows/validate` answer and the report stored on a version row alike. The
 * error and warning counts are *not* in the payload: a reader that needs them filters `issues` by
 * `severity` rather than expecting the server to have split the list.
 */
export interface WorkflowValidation {
  is_valid: boolean
  issues: WorkflowValidateIssue[]
  node_count: number
  edge_count: number
  entry_nodes: string[]
  exit_nodes: string[]
  node_types: Record<string, number>
  families: Record<string, number>
}

export interface IdentityRole {
  key: string
  name: string
  description: string
  max_action_level: ActionLevel
}

/**
 * Who the caller is, as the server resolved it.
 *
 * `permissions` are the caller's own patterns and `available_roles` describes the catalogue; the UI
 * reads them to avoid offering actions that would be refused, and for nothing else — every request
 * is still authorized server-side. No credential material is ever returned by this endpoint.
 */
export interface PlatformIdentity {
  principal_id: string
  principal_kind: string
  display_name?: string | null
  user_email?: string | null
  org_id: string | null
  session_id?: string | null
  role_keys: string[]
  roles: IdentityRole[]
  available_roles: Array<IdentityRole & { permissions: string[] }>
  permissions: string[]
  scopes?: string[]
  max_action_level: ActionLevel
  auth_enabled: boolean
  identity_source: 'session_cookie' | 'bearer_token' | 'development_header'
  development_presets: string[]
  locale: string
  note: string
  csrf_token?: string | null
}

export interface AuthUserSummary {
  id: string
  email: string | null
  display_name: string | null
  job_title?: string | null
  locale?: string
  unit_system?: string
}

export interface ManagedAuthUser {
  id: string
  email: string
  display_name: string
  job_title: string | null
  is_active: boolean
  role_keys: string[]
  last_login_at: string | null
  created_at: string | null
}

export interface ManagedAuthUsersResponse {
  items: ManagedAuthUser[]
  total: number
}

export interface AuthOrgSummary {
  id: string | null
  slug: string | null
  name: string | null
}

export interface AuthSessionResponse {
  session_id: string
  csrf_token: string
  expires_at: string
  user: AuthUserSummary
  organization: AuthOrgSummary
  organizations?: AuthOrgSummary[]
  principal: {
    principal_id: string
    principal_kind?: string
    display_name?: string | null
    user_email?: string | null
    org_id: string | null
    role_keys: string[]
    roles?: IdentityRole[]
    permissions: string[]
    max_action_level: ActionLevel
    auth_enabled?: boolean
    identity_source: 'session_cookie' | 'bearer_token' | 'development_header'
  }
}

export interface AuthMeResponse {
  authenticated: boolean
  auth_enabled: boolean
  identity_source: 'session_cookie' | 'bearer_token' | 'development_header'
  session_id: string | null
  csrf_token?: string
  user: AuthUserSummary
  organization: AuthOrgSummary
  principal: {
    principal_id: string
    principal_kind: string
    display_name: string | null
    org_id: string | null
    role_keys: string[]
    roles: IdentityRole[]
    permissions: string[]
    scopes: string[]
    max_action_level: ActionLevel
  }
}

export interface ApiTokenMetadata {
  id: string
  org_id: string
  user_id: string
  name: string
  token_prefix: string
  scopes: string[]
  created_at: string | null
  expires_at: string | null
  last_used_at: string | null
  revoked_at: string | null
  is_active: boolean
  token?: string
}

export interface NodeTypeSpec {
  key: string
  name: string
  family: string
  description: string
  version: string
  action_level: ActionLevel
  terminal: boolean
  required_inputs: string[]
  produces: string[]
  tags: string[]
  config_schema: Record<string, unknown> | null
}

export interface NodeTypeCatalogue {
  items: NodeTypeSpec[]
  families: Record<string, string[]>
  total: number
}

/**
 * A run, as the server serializes it.
 *
 * Every field here is one the API actually sends. The scope columns (`project_id`, `well_id`,
 * `wellbore_id`, `section_id`, `operation_id`) are what the run was started against, and `context` is
 * the scope record written at start time — a monitor shows both so a reader can tell a run that had
 * no well from a run whose well was not displayed.
 */
export interface RunSummary {
  id: string
  workflow_id: string
  workflow_version_id: string | null
  workflow_key: string | null
  version: number | null
  status: string
  trigger_type: string
  project_id: string | null
  well_id: string | null
  wellbore_id: string | null
  section_id: string | null
  operation_id: string | null
  context: Record<string, unknown>
  inputs: Record<string, unknown>
  outputs: Record<string, unknown>
  variables: Record<string, unknown>
  started_at: string | null
  finished_at: string | null
  duration_ms: number | null
  step_count: number
  error: string | null
  error_node_id: string | null
  cursor_node_id: string | null
  pending_approval_id: string | null
  is_dry_run: boolean
  initiated_by: string | null
  approved_by: string | null
  metrics: Record<string, unknown>
}

/**
 * One execution of one node, as `GET /runs/{id}/nodes` and the run envelope return it.
 *
 * The label the server sends is `node_name`; an earlier version of this interface read `name`, which
 * silently fell back to the node id for every row.
 */
export interface NodeRunState {
  id: string
  run_id: string
  node_id: string
  node_type: string
  node_name: string | null
  status: string
  attempt?: number
  max_attempts?: number
  duration_ms?: number | null
  resolution?: string | null
  started_at: string | null
  finished_at: string | null
  outputs?: Record<string, unknown>
  error?: Record<string, unknown> | null
  engine_run_id?: string | null
  llm_call_id?: string | null
  tool_call_id?: string | null
  approval_id?: string | null
}

/**
 * A run with everything recorded alongside it.
 *
 * `GET /runs/{id}` answers with an envelope, not a bare run row: the run, the definition it executed,
 * the node executions, the artifacts, the event log, the approval it may be waiting for, and whether
 * it can be resumed. Reading that envelope as if it were the run itself is why the interface showed
 * missing fields.
 */
export interface RunDetail {
  run: RunSummary
  workflow: { id: string; key: string; name: string; status: string } | null
  node_runs: NodeRunState[]
  artifacts: Array<Record<string, unknown>>
  events?: RunEvent[]
  pending_approval?: ApprovalRow | null
  resumable: boolean
}

export interface RunEvent {
  id: string
  run_id: string
  node_id: string | null
  type: string
  message: string | null
  level: string
  seq: number
  occurred_at: string | null
  created_at?: string | null
  payload?: Record<string, unknown>
  [key: string]: unknown
}

export interface RunStepResult {
  run_id: string
  status: string
  executed?: string[]
  awaiting_approval?: string | null
  finished?: boolean
  paused?: boolean
  [key: string]: unknown
}

/**
 * An approval, field for field as the server serializes it.
 *
 * The request and the response do **not** use the same name for the same idea: a decision is sent as
 * `note` and comes back as `decision_note`. Both spellings are the server's, so both are here, and
 * nothing in the interface may invent a third one — `comment` and `payload` were exactly that, and
 * they read fields this API has never sent.
 *
 * `conditions` are the terms a decision was granted under, `risk_notes` is what the requester
 * declared, `request_payload` is the request itself and `proposed_action` the recorded intent:
 * together, what an approver decides on.
 */
export interface ApprovalRow {
  id: string
  kind: string
  subject_kind: string | null
  subject_id: string | null
  run_id: string | null
  node_run_id: string | null
  node_id: string | null
  project_id: string | null
  well_id: string | null
  title: string
  description: string | null
  action_level: ActionLevel
  proposed_action: string | null
  request_payload: Record<string, unknown>
  risk_notes: string | null
  evidence_refs: string[]
  conditions: string[]
  required_role: string | null
  requested_by: string | null
  requested_at: string
  expires_at: string | null
  status: string
  decided_by: string | null
  decided_at: string | null
  decision_note: string | null
  /** Present on list rows only: whether the approval is past its expiry and still pending. */
  overdue?: boolean
}

// --------------------------------------------------------------------------- platform

export interface PlatformCapabilities {
  engines: { total: number; by_category: Record<string, number> }
  node_types: number
  tools: number
  actions: number
  context_sections: number
  extractors: number
  agents: number
  skills: number
  task_profiles: string[]
  integrations: Record<string, string | boolean>
  authorization: Record<string, unknown>
  [key: string]: unknown
}

export interface PlatformAgent {
  key: string
  name: string
  description: string
  version: string
  role_hint: string
  skills: string[]
  tools: string[]
  engines: string[]
  context_purpose: string
  context_sections: string[]
  llm_profile: string
  required_permission: string
  max_action_level: ActionLevel
  guardrails: string[]
  prompt_template_key: string | null
  limits: string[]
  tags: string[]
}

export interface PlatformSkill {
  key: string
  name: string
  description: string
  version: string
  kind: string
  inputs: Record<string, unknown>
  outputs: Record<string, unknown>
  tools: string[]
  engines: string[]
  context_sections: string[]
  required_permission: string
  action_level: ActionLevel
  limits: string[]
  tags: string[]
}

export interface AgentCatalogue {
  agents: PlatformAgent[]
  skills: PlatformSkill[]
  max_agent_autonomy: string
}

export interface ProviderCatalogue {
  items: Array<{ name: string; privacy_class: string; models: Array<Record<string, unknown>> }>
  total: number
  configured_provider: string | null
}

export type NotificationDeliveryStatus =
  | 'queued'
  | 'sending'
  | 'accepted'
  | 'sent'
  | 'failed_retryable'
  | 'failed_terminal'
  | 'dead_letter'
  | 'reconciliation_required'

export type NotificationRecipientDeliveryStatus = 'unknown' | 'sent' | 'delivered' | 'bounced'

export interface NotificationSummary {
  id: string
  channel: string
  status: NotificationDeliveryStatus
  attempts: number
  max_attempts: number
  next_attempt_at: string | null
  accepted_at: string | null
  acceptance_evidence: 'http_2xx' | 'smtp_server_accepted' | 'local_in_app_outbox' | null
  provider_message_id: string | null
  recipient_delivery_status: NotificationRecipientDeliveryStatus
  delivery_confirmed: false
  external_provider_verified: boolean
  recipient_present: boolean
  workflow_run_id: string | null
  well_id: string | null
  last_error_code: string | null
  last_attempt_at: string | null
  created_at: string | null
}

export interface NotificationOutboxPage {
  items: NotificationSummary[]
  limit: number
}

export interface NotificationRetryPayload {
  reason: string
  acknowledge_duplicate_risk: boolean
}

export interface NotificationRetryResponse {
  item: NotificationSummary
  requeued: boolean
}

export interface IntegrationState {
  [key: string]: unknown
}

export interface PlatformActions {
  items: Array<{ key: string; level: ActionLevel; description: string; permission: string }>
  total: number
  levels: Record<string, string>
}

export interface PlatformTools {
  items: Array<{
    key: string
    name: string
    description: string
    version: string
    permission: string
    action_level: ActionLevel
    side_effects: string[]
    idempotent: boolean
    requires_approval: boolean
    tags: string[]
    inputs: Record<string, unknown>
    outputs: Record<string, unknown> | null
  }>
  total: number
}

export interface PlatformExtractors {
  items: Array<{ key: string; name: string; version: string; doc_types: string[] }>
  total: number
}

export interface UnitRow {
  symbol: string
  name: string
  dimension: string
  factor: number
  offset: number
  kind: string
  aliases: string[]
  notes: string
  custom_conversion: boolean
}

export interface UnitCatalogue {
  items: UnitRow[]
  total: number
  dimensions: Array<{ dimension: string; canonical_unit: string }>
}

export interface AuditTrail {
  well_id: string
  engine_runs: Array<{
    id: string
    engine_key: string
    engine_version: string
    status: string
    is_feasible: boolean | null
    inputs_hash: string
    outputs_hash: string
    triggered_by: string
    created_at: string
  }>
  workflow_runs: Array<Record<string, unknown>>
  node_runs: Array<Record<string, unknown>>
  tool_calls: Array<Record<string, unknown>>
  llm_calls: Array<Record<string, unknown>>
  counts: Record<string, number>
}

export interface ContextSectionSummary {
  key: string
  title: string
  items: Array<Record<string, unknown>>
  empty_reason: string | null
  truncated: boolean
  omitted_items: number
  source_kind: string
  source_ids: string[]
  notes: string[]
}

export interface ContextBundle {
  bundle_id: string
  scope: Record<string, unknown>
  purpose: string
  unit_system: string
  locale: string
  built_at: string
  sections: ContextSectionSummary[]
  token_estimate: number
  token_budget: number
  truncated: boolean
  assumptions?: string[]
}

// --------------------------------------------------------------------------- telemetry & live operations

export type TelemetryQuality = 'good' | 'suspect' | 'bad' | 'missing' | 'estimated'
export type TelemetryFreshness = 'live' | 'stale' | 'missing'
export type TrendDirection = 'rising' | 'falling' | 'flat' | 'insufficient_data'

export interface TelemetryChannel {
  id: string
  well_id: string
  wellbore_id: string | null
  operation_id: string | null
  channel_key: string
  name: string
  dimension: string
  unit: string
  src_unit: string | null
  is_realtime: boolean
  source: string
  source_ref: string | null
  description: string | null
  sampling_hint_seconds: number | null
  point_count: number
  first_ts: string | null
  last_ts: string | null
  created?: boolean
  created_at: string | null
  updated_at: string | null
}

export interface TelemetryChannelCreatePayload {
  well_id: string
  wellbore_id?: string | null
  operation_id?: string | null
  channel_key: string
  name: string
  dimension: string
  unit?: string | null
  is_realtime?: boolean
  source?: string
  source_ref?: string | null
  description?: string | null
  sampling_hint_seconds?: number | null
}

export interface TelemetryPoint {
  id: string
  series_id: string
  ts: string
  received_at: string | null
  value: number | null
  src_value: number | null
  src_unit: string | null
  quality: TelemetryQuality | string
  is_late: boolean
  is_out_of_order: boolean
  source_point_id: string | null
  source_ref: string | null
  sequence: number | null
  depth_md_si: number | null
  revisions: number
}

export interface TelemetryPointInput {
  ts: string
  value?: number | null
  unit?: string | null
  quality?: TelemetryQuality | string
  source_point_id?: string | null
  source_ref?: string | null
  sequence?: number | null
  depth_md_si?: number | null
  received_at?: string | null
}

export interface TelemetryPointsBatchPayload {
  points: TelemetryPointInput[]
  source_ref?: string | null
  default_unit?: string | null
  on_conflict?: 'reject' | 'revise'
}

export interface TelemetryIngestReport {
  channel_id: string
  received: number
  accepted: number
  duplicates: number
  rejected: number
  late: number
  out_of_order: number
  revised: number
  written: number
  quality_counts: Record<string, number>
  first_ts: string | null
  last_ts: string | null
  conflicts: string[]
  rejections: Array<Record<string, unknown>>
  alerts_raised: number
  alerts_cleared: number
  evaluation?: Record<string, unknown>
  reconciled: boolean
}

export interface TelemetryWindowResponse {
  channel_id?: string
  unit?: string
  channel?: TelemetryChannel
  items: TelemetryPoint[]
  total?: number
  returned?: number
  limit?: number
  next_cursor?: string | null
  count?: number
  total_in_window?: number
  truncated: boolean
  downsampled?: boolean
  window?: {
    start: string | null
    end: string | null
    max_points: number
  }
}

export interface TelemetryLatestReading {
  channel_id: string
  point_id: string | null
  source_point_id: string | null
  channel_key: string
  label: string
  dimension: string
  unit: string
  value: number | null
  source_value: number | null
  source_unit: string | null
  quality: TelemetryQuality | string
  quality_flags: string[]
  is_trustworthy: boolean
  observed_at: string | null
  received_at: string | null
  age_seconds: number | null
  freshness: TelemetryFreshness | string
  source: string
  source_ref: string | null
  is_late: boolean
}

export interface WellLatestTelemetryResponse {
  well_id: string
  generated_at: string
  items: TelemetryLatestReading[]
  total: number
  fresh_seconds: number
  stale_seconds: number
}

export interface TelemetryTrend {
  channel_id: string
  channel_key: string
  unit: string
  direction: TrendDirection | string
  delta: number | null
  rate_per_minute: number | null
  samples: number
  window_seconds: number
  first_ts: string | null
  last_ts: string | null
  first_value: number | null
  last_value: number | null
  min_value: number | null
  max_value: number | null
}

export type AlertSeverity = 'low' | 'medium' | 'high' | 'critical'
export type AlertStatus = 'raised' | 'acknowledged' | 'cleared' | 'cancelled'
export type RuleOperator = 'gt' | 'gte' | 'lt' | 'lte' | 'eq' | 'neq'

export interface AlertRule {
  id: string
  rule_key: string
  name: string
  description: string | null
  channel_key: string
  well_id: string | null
  wellbore_id: string | null
  operation_id: string | null
  operator: RuleOperator | string
  threshold: number
  unit: string | null
  clear_operator: RuleOperator | string
  clear_threshold: number
  clear_is_explicit: boolean
  sustain_seconds: number
  clear_sustain_seconds: number
  cooldown_seconds: number
  severity: AlertSeverity | string
  enabled: boolean
  created_at: string | null
  updated_at: string | null
}

export interface AlertRuleCreatePayload {
  rule_key: string
  name: string
  channel_key: string
  operator: RuleOperator | string
  threshold: number
  unit?: string | null
  severity?: AlertSeverity | string
  well_id?: string | null
  wellbore_id?: string | null
  operation_id?: string | null
  clear_operator?: RuleOperator | string | null
  clear_threshold?: number | null
  sustain_seconds?: number
  clear_sustain_seconds?: number
  cooldown_seconds?: number
  description?: string | null
  enabled?: boolean
}

export interface AlertRuleUpdatePayload {
  expected_updated_at: string
  reason?: string | null
  name?: string | null
  operator?: RuleOperator | string | null
  threshold?: number | null
  unit?: string | null
  severity?: AlertSeverity | string | null
  clear_operator?: RuleOperator | string | null
  clear_threshold?: number | null
  sustain_seconds?: number | null
  clear_sustain_seconds?: number | null
  cooldown_seconds?: number | null
  description?: string | null
  enabled?: boolean | null
}

export interface AlertObserved {
  value: number | null
  threshold: number | null
  unit: string | null
  declared_threshold: number | null
  declared_unit: string | null
  timestamp: string | null
  sustained_seconds: number | null
  clear_value: number | null
}

export interface AlertRow {
  id: string
  kind: string
  severity: AlertSeverity | string
  status: AlertStatus | string
  title: string
  description: string | null
  action_level: ActionLevel
  well_id: string
  wellbore_id: string | null
  operation_id: string | null
  section_id: string | null
  subject: { kind: string | null; id: string | null }
  series_id: string | null
  channel_key?: string | null
  source_point_id: string | null
  rule_id: string | null
  rule_ref: string | null
  observed: AlertObserved
  raised_at: string | null
  raised_by: string | null
  acknowledged_at: string | null
  acknowledged_by: string | null
  cleared_at: string | null
  cancelled_reason: string | null
  reason: string | null
  allowed_transitions: string[]
  version: string | null
  transitioned_at: string | null
  evidence_url: string
  created_at: string | null
  updated_at: string | null
}

export interface AlertsPage extends Page<AlertRow> {
  statuses: string[]
  severities: string[]
}

export interface AlertEvidencePoint {
  id: string
  ts: string | null
  value: number | null
  quality: string
  quality_flags?: string[]
  is_late: boolean
  is_out_of_order: boolean
}

export interface AlertTimelineEntry {
  state: string
  at: string | null
  by: string | null
  reason: string | null
}

export interface AlertAuditEntry {
  id: string
  action: string
  actor_id: string | null
  actor_kind: string | null
  occurred_at: string | null
  reason: string | null
  before: Record<string, unknown>
  after: Record<string, unknown>
}

export interface AlertEvidence {
  alert: AlertRow
  rule: AlertRule | null
  rule_snapshot: Record<string, unknown> | null
  evaluation?: Record<string, unknown> | null
  observed: {
    value: number | null
    threshold: number | null
    clear_observed_value: number | null
    unit: string | null
    observed_at: string | null
    sustained_seconds: number | null
    declared_threshold: number | null
    declared_unit: string | null
  }
  provenance: {
    series_id: string | null
    channel_key?: string | null
    dimension?: string | null
    point_id: string | null
    rule_id: string | null
    rule_ref: string | null
    well_id?: string | null
    wellbore_id?: string | null
    section_id: string | null
    operation_id: string | null
  }
  points: AlertEvidencePoint[]
  timeline: AlertTimelineEntry[]
  audit_events?: AlertAuditEntry[]
}

export interface AlertEvaluationReport {
  evaluation_id: string
  well_id: string
  mode: 'auto_ingest' | 'manual' | 'recovery' | string
  trigger: string | null
  evaluated_at: string | null
  duration_ms: number
  trace_id: string | null
  channel_ids: string[]
  evaluated: number
  raised: number
  cleared: number
  held: number
  suppressed_cooldown: number
  already_open: number
  insufficient_data: number
  failed: number
  channels_without_points: number
  alerts: string[]
  evaluations: Array<Record<string, unknown>>
  failures: Array<Record<string, unknown>>
  reconciled: boolean
}

export interface WellLiveSnapshot {
  well_id: string
  generated_at: string
  telemetry_as_of: string | null
  operation_as_of?: string | null
  alerts_as_of: string | null
  stream_position: number
  cursor: string
  latest: TelemetryLatestReading[]
  trends: Record<string, TelemetryTrend>
  alerts: AlertRow[]
  connectors?: ConnectorRow[]
  freshness: Record<string, number>
}

// --------------------------------------------------------------------------- telemetry connectors

export interface ConnectorProfileSpec {
  profile: string
  provider: string
  read_only: boolean
  standard_version: string
  transport: string
  wire_encoding?: string
  auth_modes: string[]
  supported_operations: string[]
  supported_objects: string[]
  resume_mechanism: string
  is_synthetic: boolean
  is_test_only_encoding?: boolean
  production_supported?: boolean
  local_harness_verified: boolean
  conformance_verified?: boolean
  independent_peer_verified?: boolean
  evidence_tier?: string
  external_vendor_verified: boolean
  limitations: string
}

export interface ConnectorChannelMapping {
  source_mnemonic: string
  channel_uri?: string
  channel_key: string
  name: string
  dimension: string
  unit: string
  description?: string | null
  is_realtime?: boolean
}

export interface ConnectorMaskedSecretRef {
  slot: string
  ref: string
  backend: string
  configured: boolean
  masked_value: string
  redacted?: boolean
}

export interface ConnectorWorkerLease {
  worker_id: string | null
  lease_expires_at: string | null
  last_heartbeat_at: string | null
  fencing_token: number
  lease_active: boolean
  last_policy_revision?: number | null
  last_policy_sync_at?: string | null
  system_policy_revision?: number | null
  policy_stale?: boolean
}

export interface ConnectorHealthSummary {
  health_state:
    | 'disabled'
    | 'stopped'
    | 'failed'
    | 'backing_off'
    | 'degraded'
    | 'configured'
    | 'starting'
    | 'lease_expired'
    | 'no_data_yet'
    | 'stale_data'
    | 'low_quality_data'
    | 'live'
    | string
  is_live: boolean
  lease_active: boolean
  data_freshness: 'fresh' | 'stale' | 'missing' | string
  has_low_quality: boolean
  trustworthy_channels: number
  seconds_since_last_poll: number | null
  seconds_since_last_ingest: number | null
  consecutive_failures: number
  reconnect_count: number
  backoff_seconds: number
  next_poll_at: string | null
  last_transition_at: string | null
  last_connected_at: string | null
  last_poll_at: string | null
  last_successful_poll_at: string | null
  last_frame_at: string | null
  last_ingest_at: string | null
  last_error: string | null
  last_error_category: string | null
  last_error_at: string | null
  last_trace_id: string | null
}

export interface ConnectorRow {
  id: string
  org_id: string
  key: string
  name: string
  provider: string
  protocol_profile: string
  profile_spec: ConnectorProfileSpec | null
  wire_encoding?: string
  is_test_only_encoding?: boolean
  production_supported?: boolean
  conformance_verified?: boolean
  external_vendor_verified?: boolean
  is_synthetic: boolean
  source_classification: 'synthetic_test_only' | 'external_protocol' | string
  direction: string
  well_id: string | null
  wellbore_id: string | null
  operation_id: string | null
  project_id: string | null
  endpoint_url: string | null
  description: string | null
  is_enabled: boolean
  desired_state: 'enabled' | 'stopped' | 'disabled' | string
  status:
    | 'created'
    | 'configured'
    | 'stopped'
    | 'starting'
    | 'running'
    | 'backing_off'
    | 'degraded'
    | 'failed'
    | 'disabled'
    | string
  config_version: number
  version: string | null
  config: Record<string, unknown>
  channel_mappings: ConnectorChannelMapping[]
  mapped_channel_count: number
  secret_refs: Record<string, ConnectorMaskedSecretRef>
  cursor: Record<string, unknown>
  worker: ConnectorWorkerLease
  health: ConnectorHealthSummary
  allowed_actions: string[]
  created_by: string | null
  created_at: string | null
  updated_at: string | null
}

export interface ConnectorsPage extends Page<ConnectorRow> {
  profiles?: string[]
  statuses?: string[]
}

export interface ConnectorProfilesCatalogue {
  profiles: ConnectorProfileSpec[]
  allowed_secret_slots: string[]
  desired_states: string[]
  runtime_statuses: string[]
  egress_policy?: ConnectorEgressPolicy
}

export interface ConnectorRunRow {
  id: string
  org_id: string
  connector_id: string
  well_id: string | null
  worker_id: string | null
  fencing_token: number
  config_version: number
  run_kind: string
  status: string
  started_at: string | null
  finished_at: string | null
  duration_ms: number | null
  frames_received: number
  points_accepted: number
  points_duplicates: number
  points_revised: number
  points_rejected: number
  alerts_raised: number
  alerts_cleared: number
  cursor_before: Record<string, unknown>
  cursor_after: Record<string, unknown>
  error_category: string | null
  error_message: string | null
  trace_id: string | null
  checkpoint_status?: string | null
  manifest?: ConnectorRunManifest | null
  details: Record<string, unknown>
}

export interface ConnectorRunsPage {
  connector_id: string
  items: ConnectorRunRow[]
  total: number
  limit: number
}

export interface ConnectorTestMilestone {
  stage: string
  status: 'passed' | 'failed' | 'not_applicable' | 'not_reached' | string
  detail: string
}

export interface ConnectorTestResult {
  ok: boolean
  connector_id: string
  protocol_profile: string
  wire_encoding?: string
  is_test_only_encoding?: boolean
  is_synthetic: boolean
  tested_at: string
  duration_ms: number
  discovered_channels: Array<{
    channel_key: string
    name: string
    dimension: string
    unit: string
    is_realtime: boolean
  }>
  milestones?: ConnectorTestMilestone[]
  policy_revision?: number | null
  error_category: string | null
  error_message: string | null
  trace_id: string | null
}

export interface ConnectorPreviewResult {
  connector_id: string
  protocol_profile: string
  is_synthetic: boolean
  descriptors: Array<{
    channel_key: string
    name: string
    dimension: string
    unit: string
    is_realtime: boolean
  }>
  samples: Array<{
    channel_key: string
    ts: string
    value: number | null
    unit: string
    quality: string
    source_point_id: string | null
  }>
  sample_count: number
}

export interface ConnectorCreatePayload {
  key: string
  name: string
  protocol_profile: string
  well_id: string
  wellbore_id?: string | null
  operation_id?: string | null
  endpoint_url?: string | null
  description?: string | null
  config: Record<string, unknown>
  secret_refs?: Record<string, string>
}

export interface ConnectorUpdatePayload {
  expected_config_version: number
  reason: string
  name?: string | null
  description?: string | null
  endpoint_url?: string | null
  config?: Record<string, unknown> | null
  secret_refs?: Record<string, string> | null
  clear_secret_slots?: string[] | null
}

export interface ConnectorTransitionPayload {
  reason?: string | null
  expected_config_version?: number | null
}

export interface ConnectorRunManifest {
  pages_or_messages_received?: number
  source_records_discovered?: number
  mapped_frames_emitted?: number
  unmapped_skipped?: number
  unsubscribed_skipped?: number
  watermark_suppressed?: number
  in_batch_duplicates?: number
  deferred_over_cap?: number
  malformed_timestamp_rejected?: number
  unsupported_index_rejected?: number
  invalid_value_rejected?: number
  untrustworthy_quality_rejected?: number
  rejected_malformed_timestamp?: number
  rejected_unsupported_index?: number
  rejected_invalid_value?: number
  rejected_non_finite_value?: number
  rejected_unknown_channel?: number
  total_protocol_rejected?: number
  partial_page_or_stream?: boolean
  truncated_by_limit?: boolean
  partial_more_available?: boolean
  protocol_reconciled?: boolean
  ingestion_reconciled?: boolean
  reconciled?: boolean
  persisted?: boolean
  rolled_back?: boolean
  reconciliation_error?: string | null
  policy_revision?: number | null
  egress_policy_revision?: number | null
  checkpoint_status?:
    | 'complete'
    | 'partial'
    | 'unchanged'
    | 'advanced'
    | 'partial_page_deferred'
    | 'rolled_back'
    | string
  data_outcome?:
    | 'reconciliation_error'
    | 'dry_run_preview'
    | 'all_valid_accepted'
    | 'partial_with_rejections'
    | 'rejected_only'
    | 'partial_batch_capped'
    | 'filtered_only'
    | 'duplicates_only'
    | 'revisions_only'
    | 'revisions_and_duplicates'
    | 'no_data'
    | string
  dry_run?: boolean
  sample_rejections?: Array<Record<string, unknown>>
  protocol_rejections?: Array<Record<string, unknown>>
}

export interface ConnectorReplayPayload {
  reason: string
  from_timestamp?: string | null
  channel_keys?: string[] | null
  dry_run?: boolean
  expected_config_version?: number | null
}

export interface ConnectorReplayResponse {
  ok: boolean
  dry_run: boolean
  connector_id: string
  run: ConnectorRunRow
  connector: ConnectorRow
}

export interface ConnectorPollResponse {
  outcome: {
    connector_id: string
    protocol_profile: string
    status: string
    fencing_token: number
    frames_received: number
    points_accepted: number
    points_duplicates: number
    points_revised: number
    points_rejected: number
    alerts_raised: number
    alerts_cleared: number
    error_category: string | null
    error_message: string | null
    duration_ms: number
  }
  connector: ConnectorRow
}

export interface ProtocolHarnessStatus {
  witsml: {
    running: boolean
    endpoint_url: string | null
    fault_mode: string
    requests_received: number
    row_count: number
    secret_refs: Record<string, string>
  }
  etp: {
    running: boolean
    endpoint_url: string | null
    fault_mode: string
    sessions_opened: number
    point_count: number
    secret_refs: Record<string, string>
  }
  etp_binary?: {
    running: boolean
    endpoint_url: string | null
    fault_mode: string
    sessions_opened: number
    point_count: number
    secret_refs: Record<string, string>
  }
}

export interface ConnectorEgressPolicy {
  policy_id?: string
  policy_key?: string
  scope?: string
  status?: string
  policy_state?: string
  policy_store_failed?: boolean
  source?: string
  revision?: number
  updated_at?: string | null
  updated_by?: string | null
  updated_by_id?: string | null
  updated_by_display?: string | null
  updated_by_org_id?: string | null
  recovered_at?: string | null
  reason?: string | null
  allowed_hosts: string[]
  allowed_private_cidrs: string[]
  allowed_hosts_count?: number
  allowed_private_cidrs_count?: number
  redacted?: boolean
  actor_redacted?: boolean
  allow_loopback: boolean
  harness_owned_endpoints?: string[]
  harness_ports?: number[]
  is_production: boolean
}

export interface SyntheticChannelPlanPayload {
  channel_key: string
  name: string
  dimension: string
  unit: string
  values: number[]
  start?: string | null
  step_seconds?: number
  quality?: TelemetryQuality | string
  source_prefix?: string
}

export interface SyntheticCommissionPayload {
  wellbore_id?: string | null
  operation_id?: string | null
  channels: SyntheticChannelPlanPayload[]
  subscribe?: string[] | null
}

export interface SyntheticCommissionResponse {
  well_id: string
  report: {
    adapter: string
    source: string
    frames: number
    polls: number
    channels: string[]
    channels_created: number
    alerts_raised: number
    alerts_cleared: number
    totals: {
      received: number
      accepted: number
      duplicates: number
      rejected: number
    }
    per_channel: Record<string, TelemetryIngestReport>
  }
  health: {
    adapter_key: string
    source: string
    well_id: string
    status: string
    is_live: boolean
    polls_completed: number
    frames_received: number
    points_accepted: number
    points_duplicates: number
    points_rejected: number
    alerts_raised: number
    alerts_cleared: number
    reconnect_count: number
    consecutive_failures: number
    backoff_seconds: number
    started_at: string | null
    stopped_at: string | null
    last_poll_at: string | null
    last_successful_poll_at: string | null
    last_frame_at: string | null
    last_successful_ingest_at: string | null
    last_error: string | null
    last_error_at: string | null
    subscribed_channels: string[]
  }
}

