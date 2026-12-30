/**
 * Document Workspace — the DDR → structured engineering data path.
 *
 * Upload a report, see what the extractors found, promote it into operations/events/twin state, and
 * inspect the provenance chain (page → region → extraction → record → evidence) that every promoted
 * value carries. A dry run is offered first because promotion writes to the well's operational
 * record and an engineer should be able to see what would change.
 */

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { ApiError } from '../../api/client'
import { drillingApi } from '../../api/endpoints'
import type {
  DdrProcessingReport,
  DocumentRow,
  ExtractedRecordReviewRequest,
} from '../../api/types'
import { ExtractedRecordReviewForm } from '../../components/documents/ExtractedRecordReviewForm'
import { EvidenceList, EvidencePanel, evidenceItemToCitation } from '../../components/evidence/EvidencePanel'
import { PageHeader } from '../../components/layout/AppShell'
import {
  Async,
  Badge,
  Button,
  Card,
  Drawer,
  EmptyState,
  ErrorState,
  Field,
  Json,
  Loading,
  Table,
  Tabs,
} from '../../components/common'
import { useI18n } from '../../i18n'
import { formatDateTime, formatNumber, humanise } from '../../lib/format'
import { DocumentUploadBatch } from './DocumentUploadBatch'

function ProcessingReportView({ report }: { report: DdrProcessingReport }) {
  const { t } = useI18n()
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-2">
        <Badge tone={report.dry_run ? 'info' : 'neutral'}>{report.dry_run ? t('documents.previewBadge') : t('documents.resultBadge')}</Badge>
        <Badge tone="neutral">{report.doc_type}</Badge>
        {!report.dry_run && <Badge tone="neutral">{t('documents.recordCount', { count: report.counts.promoted })}</Badge>}
        {report.counts.operations_linked > 0 && (
          <Badge tone="info">{t(report.dry_run ? 'documents.linksPreview' : 'documents.linksActual', { count: report.counts.operations_linked })}</Badge>
        )}
        {report.counts.needs_review > 0 && (
          <Badge tone="warning">{t('documents.reviewCount', { count: report.counts.needs_review })}</Badge>
        )}
      </div>
      {report.dry_run && <p className="text-xs text-graphite-600 dark:text-graphite-300">{t('documents.previewExplanation')}</p>}

      <dl className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        {[
          [t(report.dry_run ? 'documents.operationsPreview' : 'documents.operationsActual'), report.counts.operations],
          [t(report.dry_run ? 'documents.eventsPreview' : 'documents.eventsActual'), report.counts.events],
          [t(report.dry_run ? 'documents.eventsUpdatedPreview' : 'documents.eventsUpdatedActual'), report.counts.events_updated],
          [t(report.dry_run ? 'documents.surveysPreview' : 'documents.surveysActual'), report.counts.trajectory_stations],
          ...(!report.dry_run ? [[t('documents.recordsActual'), report.counts.promoted]] : []),
          [t('documents.operationsHours'), report.operations_hours],
          [t('documents.nptHours'), report.npt_hours_classified],
        ].map(([label, value]) => (
          <div key={String(label)} className="rounded-md border border-graphite-100 p-2 dark:border-graphite-800">
            <dt className="text-[11px] text-graphite-500 uppercase">{String(label)}</dt>
            <dd className="font-mono text-lg">{String(value)}</dd>
          </div>
        ))}
      </dl>

      {report.twin_aspects.length > 0 && (
        <p className="text-xs text-graphite-600 dark:text-graphite-300">
          {t(report.dry_run ? 'documents.twinsPreview' : 'documents.twinsActual')}:{' '}
          {report.twin_aspects.map((aspect) => aspect.aspect).join(', ')}
        </p>
      )}

      {report.warnings.length > 0 && (
        <div className="rounded-md border border-warning/40 bg-amber-50/50 p-2 dark:bg-amber-950/20">
          <p className="text-xs font-medium text-warning">{t('documents.warnings')}</p>
          <ul className="mt-1 list-disc ps-4 text-[11px]">
            {report.warnings.map((warning) => (
              <li key={warning}>{warning}</li>
            ))}
          </ul>
        </div>
      )}

      {report.not_promoted.length === 0 ? (
        <p className="text-xs text-graphite-500">
          {t(report.dry_run ? 'documents.noExcludedPreview' : 'documents.noExcludedActual')}
        </p>
      ) : (
        <div>
          <p className="mb-1 text-xs font-medium">{t('documents.notPromoted')}</p>
          <Table
            rows={report.not_promoted}
            rowKey={(row) => row.record_id}
            columns={[
              {
                key: 'record_type',
                header: 'Record',
                render: (row) => <Badge tone="neutral">{row.record_type}</Badge>,
              },
              { key: 'record_id', header: 'Id', render: (row) => <code className="text-[11px]">{row.record_id}</code> },
              { key: 'reason', header: 'Reason', render: (row) => row.reason },
            ]}
          />
          <p className="mt-1 text-[11px] text-graphite-500">
            Records that were not promoted stay visible here with the reason: nothing is dropped
            silently.
          </p>
        </div>
      )}
    </div>
  )
}

export default function DocumentWorkspace() {
  const { t, locale } = useI18n()
  const { wellId } = useParams<{ wellId: string }>()
  const id = wellId as string
  const queryClient = useQueryClient()
  const [searchParams, setSearchParams] = useSearchParams()
  const selectedId = searchParams.get('document')
  const [tab, setTab] = useState('overview')
  const [docType, setDocType] = useState('ddr')
  const [wellboreId, setWellboreId] = useState('')
  const [sectionId, setSectionId] = useState('')
  const [operationSelection, setOperationSelection] = useState({ wellId: id, operationId: '' })
  const operationId = operationSelection.wellId === id ? operationSelection.operationId : ''
  useEffect(() => {
    setWellboreId('')
    setSectionId('')
    setOperationSelection({ wellId: id, operationId: '' })
  }, [id])
  const [reviewRecordId, setReviewRecordId] = useState<string | null>(null)
  const closeReview = useCallback(() => setReviewRecordId(null), [])

  const documents = useQuery({
    queryKey: ['documents', id],
    queryFn: ({ signal }) => drillingApi.listDocuments({ well_id: id }, signal),
  })
  const sections = useQuery({
    queryKey: ['sections', wellboreId, 'document-upload'],
    queryFn: ({ signal }) => drillingApi.listSections(wellboreId, signal),
    enabled: Boolean(wellboreId),
  })
  const operations = useQuery({
    queryKey: ['operations', id, 'document-upload'],
    queryFn: ({ signal }) => drillingApi.listOperations({ well_id: id, limit: 200 }, signal),
  })

  const selected = useMemo<DocumentRow | null>(
    () => documents.data?.items.find((row) => row.id === selectedId) ?? null,
    [documents.data, selectedId],
  )

  const detail = useQuery({
    queryKey: ['document', selectedId],
    queryFn: ({ signal }) => drillingApi.getDocument(selectedId as string, signal),
    enabled: Boolean(selectedId),
  })
  const wellbores = useQuery({
    queryKey: ['wellbores', id, 'document-upload'],
    queryFn: ({ signal }) => drillingApi.listWellbores(id, signal),
    // A cross-well document deep link must not trigger a secondary read against the address's
    // untrusted/possibly nonexistent well. A normal workspace may list wellbores immediately;
    // when a document is selected, wait until its ownership has been established.
    enabled: !selectedId || (detail.isSuccess && detail.data.document.well_id === id),
  })
  const reviewRecordQuery = useQuery({
    queryKey: ['document-record-review', selectedId, reviewRecordId],
    queryFn: ({ signal }) =>
      drillingApi.getExtractedRecord(selectedId as string, reviewRecordId as string, signal),
    enabled: Boolean(selectedId && reviewRecordId),
    retry: false,
  })
  const reviewRecord = reviewRecordQuery.data ?? null
  const reviewEvidenceQuery = useQuery({
    queryKey: ['document-record-evidence', selectedId, reviewRecordId],
    queryFn: ({ signal }) =>
      drillingApi.listEvidence({ subject_id: reviewRecordId as string, document_id: selectedId as string, limit: 50 }, signal),
    enabled: Boolean(selectedId && reviewRecordId),
    retry: false,
  })

  /*
   * Two ways a URL can name a document that must not be presented as this well's:
   *
   * * it is not among this well's documents at all (deleted, or never here), or
   * * it exists and belongs to *another* well — the read succeeds, which is exactly why the page has
   *   to check: showing another well's extraction, provenance and evidence under this well's header
   *   would be a context mismatch dressed as data.
   *
   * The document read is the only place either fact can be established, so both are decided from it,
   * and nothing about the document is rendered until they are settled.
   */
  const detailWellId = detail.data?.document.well_id ?? null
  const documentElsewhere = Boolean(selectedId) && detailWellId !== null && detailWellId !== id
  // A 404 is an answer, not a failure: it says the id names nothing this caller can read. Any other
  // failure is a read that did not happen, and is reported as such rather than as an absence.
  const detailNotFound = detail.error instanceof ApiError && detail.error.status === 404
  const documentAbsent =
    Boolean(selectedId) &&
    !selected &&
    !documentElsewhere &&
    documents.isSuccess &&
    (detail.isSuccess || detailNotFound)
  const provenance = useQuery({
    queryKey: ['document-provenance', selectedId],
    queryFn: ({ signal }) => drillingApi.documentProvenance(selectedId as string, signal),
    enabled: Boolean(selectedId) && tab === 'provenance',
  })
  const documentEvidence = useQuery({
    queryKey: ['document-evidence', selectedId],
    queryFn: ({ signal }) => drillingApi.listEvidence({ document_id: selectedId as string, limit: 200 }, signal),
    enabled: Boolean(selectedId) && tab === 'evidence',
  })

  const process = useMutation({
    mutationFn: async ({ documentId, wellId, dryRun }: { documentId: string; wellId: string; dryRun: boolean }) => {
      const result = await drillingApi.processDocument(documentId, { dry_run: dryRun })
      // Never present a response as another document's plan, even if a server or proxy misroutes it.
      if (result?.processing?.document_id !== documentId || result.processing.well_id !== wellId || result.processing.dry_run !== dryRun) {
        throw new Error(t('documents.processingContextMismatch'))
      }
      return result
    },
    onSettled: (_result, _error, input) => {
      // A failed or interrupted response can still have written changes. Refresh the original well.
      void queryClient.invalidateQueries({ queryKey: ['well-state', input.wellId] })
      void queryClient.invalidateQueries({ queryKey: ['well-timeline', input.wellId] })
    },
  })
  const processingForSelection = process.variables?.documentId === selectedId && process.variables?.wellId === id
  const report = processingForSelection ? process.data?.processing : undefined

  const recordReview = useMutation({
    mutationFn: (input: {
      documentId: string
      recordId: string
      body: ExtractedRecordReviewRequest
      key: string
    }) => drillingApi.reviewExtractedRecord(input.documentId, input.recordId, input.body, input.key),
    onSuccess: (_record, input) => {
      setReviewRecordId(null)
      queryClient.invalidateQueries({ queryKey: ['document', input.documentId] })
      queryClient.invalidateQueries({ queryKey: ['document-record-review', input.documentId, input.recordId] })
      queryClient.invalidateQueries({ queryKey: ['documents', id] })
    },
  })

  const onSelect = useCallback(
    (documentId: string) => {
      setSearchParams({ document: documentId })
      setReviewRecordId(null)
    },
    [setSearchParams],
  )

  const documentTabs = [
    { key: 'overview', label: 'Extraction' },
    { key: 'provenance', label: t('documents.provenance') },
    {
      key: 'evidence',
      label: t('common.evidence'),
      badge: documentEvidence.data && <Badge tone="neutral">{documentEvidence.data.total}</Badge>,
    },
    { key: 'processing', label: t('documents.processing') },
  ]

  return (
    <div className="space-y-4">
      <PageHeader
        title={t('documents.title')}
        description="Upload a report, see what was extracted and how, then promote it into the well record."
        breadcrumb={<Link to={`/wells/${id}/cockpit`}>{t('nav.cockpit')}</Link>}
      />

      <div className="grid gap-3 lg:grid-cols-[320px_1fr]">
        <Card title={t('documents.upload')} subtitle={t('documents.uploadFormats')}>
          <div className="space-y-2">
            <Field label={t('documents.docType')} hint="The type selects the extractor set; it does not guarantee success.">
              <select
                data-testid="document-upload-type"
                value={docType}
                onChange={(event) => setDocType(event.target.value)}
                className="w-full rounded border border-graphite-300 bg-white px-2 py-1.5 text-sm dark:border-graphite-700 dark:bg-graphite-900"
              >
                {[
                  'ddr',
                  'drilling_document',
                  'daily_log',
                  'drilling_program',
                  'well_program',
                  'end_of_well_report',
                  'mud_report',
                  'survey_report',
                  'service_report',
                  'other',
                ].map(
                  (value) => (
                    <option key={value} value={value}>
                      {humanise(value)}
                    </option>
                  ),
                )}
              </select>
            </Field>
            <Field label={t('documents.wellboreScope')} hint={t('documents.wellboreScopeHint')}>
              <select
                data-testid="document-upload-wellbore"
                value={wellboreId}
                onChange={(event) => {
                  setWellboreId(event.target.value)
                  setSectionId('')
                  setOperationSelection({ wellId: id, operationId: '' })
                }}
                className="w-full rounded border border-graphite-300 bg-white px-2 py-1.5 text-sm dark:border-graphite-700 dark:bg-graphite-900"
              >
                <option value="">{t('documents.noWellboreScope')}</option>
                {wellbores.data?.items.map((wellbore) => (
                  <option key={wellbore.id} value={wellbore.id}>{wellbore.name} · {wellbore.id}</option>
                ))}
              </select>
            </Field>
            {wellbores.isLoading && <Loading label={t('documents.wellboreLoading')} />}
            {wellbores.error && <ErrorState error={wellbores.error} />}
            <Field label={t('documents.sectionScope')} hint={t('documents.sectionScopeHint')}>
              <select
                data-testid="document-upload-section"
                value={sectionId}
                disabled={!wellboreId}
                onChange={(event) => {
                  setSectionId(event.target.value)
                  setOperationSelection({ wellId: id, operationId: '' })
                }}
                className="w-full rounded border border-graphite-300 bg-white px-2 py-1.5 text-sm dark:border-graphite-700 dark:bg-graphite-900"
              >
                <option value="">{t('documents.noSectionScope')}</option>
                {sections.data?.items.map((section) => (
                  <option key={section.id} value={section.id}>{section.name} · {section.id}</option>
                ))}
              </select>
            </Field>
            {wellboreId && sections.isPending && <Loading label={t('documents.sectionLoading')} />}
            {sections.error && <ErrorState error={sections.error} />}
            {docType === 'ddr' && !wellboreId && (
              <p role="note" className="rounded border border-warning/40 bg-amber-50/50 p-2 text-[11px] text-graphite-700 dark:bg-amber-950/20 dark:text-graphite-200">
                {t('documents.ddrWellboreRequiredHint')}
              </p>
            )}
            <Field label={t('documents.operationScope')} hint={t('documents.operationScopeHint')}>
              <select
                value={operationId}
                onChange={(event) => {
                  const selectedOperationId = event.target.value
                  setOperationSelection({ wellId: id, operationId: selectedOperationId })
                  const operation = operations.data?.items.find((item) => item.id === selectedOperationId)
                  if (operation?.wellbore_id) {
                    setWellboreId(operation.wellbore_id)
                    setSectionId(operation.section_id ?? '')
                  }
                }}
                className="w-full rounded border border-graphite-300 bg-white px-2 py-1.5 text-sm dark:border-graphite-700 dark:bg-graphite-900"
              >
                <option value="">{t('documents.wellScope')}</option>
                {operations.data?.items.map((operation) => (
                  <option key={operation.id} value={operation.id}>
                    {operation.sequence}. {operation.name} ({humanise(operation.status)})
                  </option>
                ))}
              </select>
            </Field>
            {operations.isPending && <Loading label={t('documents.operationLoading')} />}
            {operations.error && <ErrorState error={operations.error} />}
            <DocumentUploadBatch
              key={id}
              scope={{
                well_id: id,
                ...(wellboreId ? { wellbore_id: wellboreId } : {}),
                ...(sectionId ? { section_id: sectionId } : {}),
                ...(operationId ? { operation_id: operationId } : {}),
                doc_type: docType,
              }}
              onSelect={onSelect}
            />
          </div>

          <div className="mt-4 border-t border-graphite-100 pt-3 dark:border-graphite-800">
            <p className="mb-1 text-xs font-medium">Documents for this well</p>
            <Async query={documents} empty={(data) => (data.items.length === 0 ? <EmptyState message={t('empty.noDocuments')} /> : false)}>
              {(data) => (
                <ul className="space-y-1">
                  {data.items.map((row) => (
                    <li key={row.id}>
                      <button
                        type="button"
                        onClick={() => onSelect(row.id)}
                        className={`w-full rounded border px-2 py-1.5 text-start text-xs ${
                          row.id === selectedId
                            ? 'border-signal bg-signal/5'
                            : 'border-graphite-200 hover:bg-graphite-50 dark:border-graphite-800 dark:hover:bg-graphite-800'
                        }`}
                      >
                        <span className="block truncate font-medium">{row.title}</span>
                        <span className="block text-[10px] text-graphite-500">
                          {row.doc_type} · {row.page_count} pages · {row.extraction_summary.records} records
                        </span>
                        <span className="mt-0.5 flex flex-wrap gap-1">
                          {row.is_demo_fixture && <Badge tone="info">synthetic</Badge>}
                          {row.has_figures && <Badge tone="warning">figures present</Badge>}
                        </span>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </Async>
          </div>
        </Card>

        <div className="space-y-3">
          {!selectedId && (
            <EmptyState message="Select a document to inspect its extraction, provenance and evidence." />
          )}

          {/*
            A document the link names that this page will not show, and why. The two reasons read
            differently because they are different facts, and neither of them is "you selected nothing".
          */}
          {documentElsewhere && (
            <div data-testid="document-other-well">
              <EmptyState
                message={t('empty.documentOtherWell', { id: selectedId ?? '', well: detailWellId ?? '' })}
                hint={t('empty.documentNotInListHint')}
              />
            </div>
          )}
          {documentAbsent && (
            <div data-testid="document-not-in-list">
              <EmptyState
                message={t('empty.documentNotInList', { id: selectedId ?? '' })}
                hint={t('empty.documentNotInListHint')}
              />
            </div>
          )}
          {!selected && detail.error && !detailNotFound && (
            <ErrorState error={detail.error} onRetry={() => void detail.refetch()} />
          )}

          {selected && (
            <>
              <Card
                title={selected.title}
                subtitle={`${selected.doc_type} · ${formatDateTime(selected.created_at)} · ${selected.page_count} pages`}
                actions={
                  <>
                    <Button
                      size="sm"
                      onClick={() => { setTab('processing'); process.mutate({ documentId: selected.id, wellId: id, dryRun: true }) }}
                      disabled={process.isPending}
                    >
                      {t('documents.processDryRun')}
                    </Button>
                    <Button
                      size="sm"
                      variant="primary"
                      onClick={() => { setTab('processing'); process.mutate({ documentId: selected.id, wellId: id, dryRun: false }) }}
                      disabled={process.isPending}
                    >
                      {t('documents.process')}
                    </Button>
                  </>
                }
              >
                {process.isPending && !processingForSelection && (
                  <p role="status" className="mb-3 rounded border border-warning/40 bg-amber-50/50 p-2 text-xs dark:bg-amber-950/20">
                    {t('documents.processingOtherDocument')}
                  </p>
                )}
                {selected.is_demo_fixture && (
                  <p className="mb-3 rounded border border-signal/30 bg-signal/5 p-2 text-[11px]">
                    {t('documents.demoFixture')}
                  </p>
                )}
                <div className="flex flex-wrap gap-2 text-xs">
                  <Badge tone="neutral">pages {selected.extraction_summary.pages}</Badge>
                  <Badge tone="neutral">regions {selected.extraction_summary.regions}</Badge>
                  <Badge tone="neutral">chunks {selected.extraction_summary.chunks}</Badge>
                  <Badge tone="neutral">records {selected.extraction_summary.records}</Badge>
                  <Badge tone="neutral">evidence {selected.extraction_summary.evidence_links}</Badge>
                  {/*
                    The API reports the extractor set that ran, not the ones that produced rows. Saying
                    "extractors matched" here would claim work that did not happen, so the set is named
                    as a set and the absence of rows is stated separately.
                  */}
                  {Object.keys(selected.extraction_summary.extractors).length > 0 && (
                    <Badge tone="info">
                      extractor set: {Object.keys(selected.extraction_summary.extractors).join(', ')}
                    </Badge>
                  )}
                  {selected.extraction_summary.records === 0 && (
                    <Badge tone="warning">no records extracted</Badge>
                  )}
                </div>
                <div className="mt-3">
                  <a
                    href={drillingApi.documentFileUrl(selected.id)}
                    className="text-xs text-signal-deep underline-offset-2 hover:underline dark:text-signal-light"
                    target="_blank"
                    rel="noreferrer"
                  >
                    Download the original upload
                  </a>
                </div>
              </Card>

              <Tabs tabs={documentTabs} active={tab} onChange={setTab}>

              {tab === 'overview' && (
                <Card title={t('documents.extractedRecords')}>
                  <Async query={detail}>
                    {(data) => {
                      const records = data.records
                      if (records.length === 0)
                        return (
                          <EmptyState
                            message="No structured record was extracted from this document."
                            hint={`The extractor set (${Object.keys(selected.extraction_summary.extractors).join(', ') || 'none'}) ran and produced no rows. The text is still searchable for retrieval.`}
                          />
                        )
                      return (
                        <Table
                          rows={records}
                          rowKey={(record) => record.id}
                          columns={[
                            {
                              key: 'kind',
                              header: 'Record',
                              render: (record) => (
                                <span>
                                  <span className="font-medium">{humanise(record.record_type)}</span>
                                  <span className="block font-mono text-[10px] text-graphite-500">
                                    {record.method ?? 'method not recorded'}
                                    {record.method_version ? `@${record.method_version}` : ''} · confidence{' '}
                                    {formatNumber(record.confidence, locale, 2)}
                                  </span>
                                </span>
                              ),
                            },
                            {
                              key: 'validation',
                              header: 'Validation',
                              render: (record) => <Badge tone="neutral">{humanise(record.validation_state)}</Badge>,
                            },
                            {
                              key: 'review',
                              header: t('documents.reviewOpen'),
                              render: (record) => {
                                const reviewable =
                                  selected.status !== 'archived' &&
                                  ['extracted', 'rule_validated', 'human_validated'].includes(record.validation_state)
                                return reviewable ? (
                                  <Button
                                    size="sm"
                                    onClick={() => {
                                      recordReview.reset()
                                      setReviewRecordId(record.id)
                                    }}
                                    data-testid={`extracted-record-review-open-${record.id}`}
                                  >
                                    {t('documents.reviewOpen')}
                                  </Button>
                                ) : (
                                  <span className="text-graphite-500">—</span>
                                )
                              },
                            },
                            {
                              key: 'payload',
                              header: 'Content',
                              render: (record) => <Json value={record.payload} max={80} />,
                            },
                            {
                              key: 'page',
                              header: t('common.page'),
                              render: (record) => formatNumber(record.page_number, locale, 0),
                              align: 'end',
                            },
                          ]}
                        />
                      )
                    }}
                  </Async>
                </Card>
              )}

              {tab === 'provenance' && (
                <Card title={t('documents.provenance')} subtitle="region → extraction → record">
                  <Async query={provenance}>
                    {(data) =>
                      data.record_count === 0 ? (
                        <EmptyState message="Nothing was extracted, so there is no provenance chain." />
                      ) : (
                        <ul className="space-y-2">
                          {data.chain.map((link, index) => (
                            <li
                              key={index}
                              className="rounded-md border border-graphite-100 p-2.5 text-xs dark:border-graphite-800"
                            >
                              <div className="flex flex-wrap gap-2">
                                <Badge tone="info">{humanise(link.record.record_type)}</Badge>
                                <Badge tone="neutral">{link.record.method ?? 'method not recorded'}</Badge>
                                {link.region && (
                                  <Badge tone="neutral">
                                    page {formatNumber(link.region.page_number, locale, 0)} ·{' '}
                                    {humanise(link.region.region_kind)}
                                  </Badge>
                                )}
                                {!link.region && <Badge tone="warning">no region captured</Badge>}
                              </div>
                              <Json value={link.record} max={60} />
                            </li>
                          ))}
                        </ul>
                      )
                    }
                  </Async>
                </Card>
              )}

              {tab === 'evidence' && (
                <Card title={t('common.evidence')} subtitle="what was quoted, from where, by which method">
                  <Async query={documentEvidence}>
                    {(data) => (
                      <EvidenceList
                        citations={data.items.map((item) => ({
                          evidence_id: item.id,
                          document_id: item.document_id,
                          page: item.page_number,
                          region: typeof item.locator?.region === 'string' ? item.locator.region : null,
                          excerpt: item.excerpt,
                          method: item.method,
                          confidence: item.confidence,
                          quote_verified: item.quote_verified,
                          locator: item.locator,
                        }))}
                      />
                    )}
                  </Async>
                </Card>
              )}

              {tab === 'processing' && (
                <Card title={t('documents.processing')}>
                  {processingForSelection && process.isPending && <Loading label={t(process.variables?.dryRun ? 'documents.previewLoading' : 'documents.processingLoading')} />}
                  {processingForSelection && process.error && (
                    <p className="text-sm text-danger">
                      {process.error instanceof Error ? process.error.message : String(process.error)}
                    </p>
                  )}
                  {!report && !(processingForSelection && process.isPending) && !(processingForSelection && process.error) && (
                    <EmptyState
                      message="Run a dry run or a real promotion to see the plan."
                      hint={t('documents.previewHint')}
                    />
                  )}
                  {report && <ProcessingReportView report={report} />}
                </Card>
              )}
              </Tabs>
            </>
          )}
        </div>
      </div>

      <Drawer
        open={Boolean(reviewRecordId)}
        wide
        title={t('documents.reviewTitle')}
        onClose={closeReview}
      >
        {reviewRecordQuery.isLoading ? <Loading label={t('documents.reviewLoading')} /> : null}
        {reviewRecordQuery.error ? (
          <ErrorState error={reviewRecordQuery.error} onRetry={() => void reviewRecordQuery.refetch()} />
        ) : null}
        {reviewRecord?.payload_truncated ? (
          <p role="alert" className="rounded border border-warning/40 bg-amber-50 p-3 text-sm text-warning dark:bg-amber-950/20">
            {t('documents.reviewPayloadTruncated')}
          </p>
        ) : null}
        {reviewRecord && selectedId && !reviewRecord.payload_truncated ? (
          <div className="space-y-3">
            <div className="flex flex-wrap gap-2">
              <Badge tone="info">{humanise(reviewRecord.record_type)}</Badge>
              <Badge tone="neutral">{humanise(reviewRecord.validation_state)}</Badge>
              {reviewRecord.page_number !== null ? (
                <Badge tone="neutral">{t('common.page')} {formatNumber(reviewRecord.page_number, locale, 0)}</Badge>
              ) : null}
            </div>
            <section className="space-y-2 rounded-md border border-graphite-200 p-3 dark:border-graphite-700" aria-label={t('common.evidence')} data-testid="extracted-record-review-evidence">
              <h3 className="text-xs font-semibold">{t('common.evidence')}</h3>
              <Async
                query={reviewEvidenceQuery}
                empty={(data) => data.items.length === 0 ? <EmptyState message={t('empty.noEvidence')} /> : false}
              >
                {(data) => <EvidenceList citations={data.items.map(evidenceItemToCitation)} />}
              </Async>
            </section>
            <ExtractedRecordReviewForm
              key={`${reviewRecord.id}-v${reviewRecord.review_version}`}
              record={reviewRecord}
              onSubmit={(body, key) =>
                recordReview.mutate({
                  documentId: selectedId,
                  recordId: reviewRecord.id,
                  body,
                  key,
                })
              }
              onCancel={closeReview}
              onChanged={() => recordReview.reset()}
              onRefresh={() => {
                recordReview.reset()
                void reviewRecordQuery.refetch()
              }}
              pending={recordReview.isPending}
              error={recordReview.error}
            />
          </div>
        ) : null}
      </Drawer>

      <EvidencePanel
        open={false}
        onClose={() => undefined}
        documentId={selectedId ?? undefined}
        wellId={id}
      />
    </div>
  )
}
