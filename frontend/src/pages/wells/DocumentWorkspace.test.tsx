import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { ApiError } from '../../api/client'
import userEvent from '@testing-library/user-event'
import type { ReactNode } from 'react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { DdrProcessingReport, DocumentDetail, DocumentRow, ExtractionRecord } from '../../api/types'
import { I18nProvider } from '../../i18n'
import DocumentWorkspace from './DocumentWorkspace'

const apiMock = vi.hoisted(() => ({
  listDocuments: vi.fn(),
  listWellbores: vi.fn(),
  listSections: vi.fn(),
  listOperations: vi.fn(),
  getDocument: vi.fn(),
  getExtractedRecord: vi.fn(),
  documentProvenance: vi.fn(),
  listEvidence: vi.fn(),
  uploadDocument: vi.fn(),
  processDocument: vi.fn(),
  reviewExtractedRecord: vi.fn(),
  documentFileUrl: vi.fn((documentId: string) => `/api/v1/documents/${documentId}/file`),
}))

vi.mock('../../api/endpoints', () => ({
  drillingApi: {
    listDocuments: apiMock.listDocuments,
    listWellbores: apiMock.listWellbores,
    listSections: apiMock.listSections,
    listOperations: apiMock.listOperations,
    getDocument: apiMock.getDocument,
    getExtractedRecord: apiMock.getExtractedRecord,
    documentProvenance: apiMock.documentProvenance,
    listEvidence: apiMock.listEvidence,
    uploadDocument: apiMock.uploadDocument,
    processDocument: apiMock.processDocument,
    reviewExtractedRecord: apiMock.reviewExtractedRecord,
    documentFileUrl: apiMock.documentFileUrl,
  },
}))

const documentRow: DocumentRow = {
  id: 'doc_review_1',
  project_id: null,
  well_id: 'well_review',
  wellbore_id: null,
  section_id: null,
  operation_id: null,
  doc_type: 'ddr',
  title: 'Daily drilling report',
  document_number: null,
  revision: null,
  issue_date: null,
  period_start: null,
  period_end: null,
  language: 'en',
  page_count: 1,
  status: 'indexed',
  extraction_summary: {
    pages: 1,
    regions: 1,
    chunks: 1,
    records: 1,
    evidence_links: 0,
    extractors: { ddr_header: '1.1.0' },
    doc_type: 'ddr',
  },
  has_tables: false,
  has_figures: false,
  ocr_required: false,
  raw_artifact_id: 'artifact_review_1',
  logical_key: null,
  is_demo_fixture: false,
  created_at: '2026-11-01T10:00:00Z',
}

const record: ExtractionRecord = {
  id: 'rec_review_1',
  document_id: documentRow.id,
  record_type: 'depth_reading',
  payload: { bit_depth_si: 1000 },
  payload_truncated: false,
  payload_schema_key: 'extracted.depth_reading',
  payload_schema_version: 1,
  page_number: 1,
  region_id: 'reg_review_1',
  depth_md_si: null,
  depth_md_basis: "unknown",
  depth_tvd_si: null,
  depth_tvd_basis: "unknown",
  observed_at: null,
  observed_at_basis: "unknown",
  method: 'label_value',
  method_version: '1.1.0',
  confidence: 0.7,
  validation_state: 'extracted',
  review_version: 1,
  validated_by: null,
  validated_at: null,
  validation_notes: '',
  validation_notes_truncated: false,
  region_unknown: false,
  validation_rule: null,
  quality_flags: [],
  unit_context: { bit_depth_si: 'm' },
  promoted_to_kind: null,
  promoted_to_id: null,
  is_demo_fixture: false,
}

const detail: DocumentDetail = {
  document: documentRow,
  ingestion_jobs: [],
  region_count: 1,
  chunks: [],
  records: [record],
  evidence_links: [],
}

function renderWorkspace() {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } })
  function Wrapper({ children }: { children: ReactNode }) {
    return (
      <I18nProvider>
        <QueryClientProvider client={queryClient}>
          <MemoryRouter initialEntries={[`/wells/${documentRow.well_id}/documents?document=${documentRow.id}`]}>
            <Routes>
              <Route path="/wells/:wellId/documents" element={children} />
            </Routes>
          </MemoryRouter>
        </QueryClientProvider>
      </I18nProvider>
    )
  }
  return render(<DocumentWorkspace />, { wrapper: Wrapper })
}

beforeEach(() => {
  apiMock.listDocuments.mockReset().mockResolvedValue({ items: [documentRow], total: 1 })
  apiMock.listWellbores.mockReset().mockResolvedValue({ items: [], total: 0 })
  apiMock.listSections.mockReset().mockResolvedValue({ items: [], total: 0 })
  apiMock.listOperations.mockReset().mockResolvedValue({ items: [], total: 0 })
  apiMock.getDocument.mockReset().mockResolvedValue(detail)
  apiMock.getExtractedRecord.mockReset().mockResolvedValue(record)
  apiMock.documentProvenance.mockReset().mockResolvedValue({ document_id: documentRow.id, record_count: 0, chain: [] })
  apiMock.listEvidence.mockReset().mockResolvedValue({ items: [], total: 0 })
  apiMock.reviewExtractedRecord.mockReset().mockResolvedValue(record)
  apiMock.processDocument.mockReset()
  apiMock.uploadDocument.mockReset().mockResolvedValue({
    document: { ...documentRow, id: 'doc_uploaded_xlsx', title: 'operations.xlsx' },
    job: { id: 'job_upload_xlsx', status: 'queued' },
  })
  apiMock.documentFileUrl.mockClear()
})

function processingReport(overrides: Partial<DdrProcessingReport> = {}): DdrProcessingReport {
  return {
    document_id: documentRow.id, well_id: documentRow.well_id, doc_type: 'ddr', dry_run: true,
    operations_created: [], operations_linked: [], events_created: [], events_updated: [],
    twin_aspects: [], trajectory_stations_created: 0, records_promoted: [], records_needing_review: [],
    not_promoted: [], warnings: [], npt_hours_classified: 0, operations_hours: 0,
    counts: { operations: 0, operations_linked: 0, events: 0, events_updated: 0, twin_aspects: 0, trajectory_stations: 0, promoted: 17, needs_review: 0 },
    ...overrides,
  }
}

function prepareSecondDocument() {
  const second = { ...documentRow, id: 'doc_second', title: 'Second report' }
  apiMock.listDocuments.mockResolvedValue({ items: [documentRow, second], total: 2 })
  apiMock.getDocument.mockImplementation(async (id: string) => ({ ...detail, document: id === second.id ? second : documentRow }))
  return second
}

describe('Document processing context', () => {
  it('keeps a delayed processing result with its original document instead of the current one', async () => {
    const user = userEvent.setup()
    const second = prepareSecondDocument()
    let resolve!: (result: { processing: DdrProcessingReport }) => void
    apiMock.processDocument.mockReturnValue(new Promise((done) => { resolve = done }))
    renderWorkspace()
    await user.click(await screen.findByRole('button', { name: 'Dry run' }))
    expect(apiMock.processDocument).toHaveBeenCalledWith(documentRow.id, { dry_run: true })
    expect(await screen.findByText('Preparing preview…')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /Second report/ }))
    expect(screen.queryByText('Preparing preview…')).not.toBeInTheDocument()
    expect(screen.getByText(/Another document is still processing/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Dry run' })).toBeDisabled()
    await act(async () => { resolve({ processing: processingReport() }) })
    await waitFor(() => expect(screen.queryByText(/Another document is still processing/)).not.toBeInTheDocument())
    expect(screen.queryByText('17 records reported promoted')).not.toBeInTheDocument()
    expect(screen.getByText('Run a dry run or a real promotion to see the plan.')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /Daily drilling report/ }))
    expect(await screen.findByText('dry run')).toBeInTheDocument()
    expect(screen.queryByText('17 records reported promoted')).not.toBeInTheDocument()
    expect(second.id).not.toBe(documentRow.id)
  })

  it('labels preview counts as proposals and never treats an empty exclusion list as success', async () => {
    const user = userEvent.setup()
    apiMock.processDocument.mockResolvedValue({ processing: processingReport({
      counts: { operations: 2, operations_linked: 1, events: 1, events_updated: 0, twin_aspects: 1, trajectory_stations: 0, promoted: 17, needs_review: 0 },
      warnings: ['document has no extracted records to promote'],
      twin_aspects: [{ aspect: 'mud_program', state_kind: 'actual', dry_run: 'true' }],
    }) })
    renderWorkspace()
    await user.click(await screen.findByRole('button', { name: 'Dry run' }))
    expect(await screen.findByText('Preview only: no changes were saved. The server does not report a prospective total of promoted records; actual results can differ if the source or well changes.')).toBeInTheDocument()
    expect(screen.getByText('Operations proposed')).toBeInTheDocument()
    expect(screen.getByText('Events proposed')).toBeInTheDocument()
    expect(screen.getByText(/Twin aspects that would change/)).toBeInTheDocument()
    expect(screen.getByText('document has no extracted records to promote')).toBeInTheDocument()
    expect(screen.getByText('No excluded records were listed in this preview. This does not mean any records would be promoted.')).toBeInTheDocument()
    expect(screen.queryByText(/17 records reported promoted/)).not.toBeInTheDocument()
    expect(screen.queryByText('Every extracted record was admitted to the well record.')).not.toBeInTheDocument()
  })

  it('distinguishes an actual result with no exclusions from proof of promotion', async () => {
    const user = userEvent.setup()
    apiMock.processDocument.mockResolvedValue({ processing: processingReport({
      dry_run: false,
      warnings: ['document has no extracted records to promote'],
      counts: { operations: 0, operations_linked: 0, events: 0, events_updated: 0, twin_aspects: 0, trajectory_stations: 0, promoted: 0, needs_review: 0 },
    }) })
    renderWorkspace()
    await user.click(await screen.findByRole('button', { name: 'Extract engineering data' }))
    expect(await screen.findByText('processing result')).toBeInTheDocument()
    expect(screen.getByText('0 records reported promoted')).toBeInTheDocument()
    expect(screen.getByText('Operations created')).toBeInTheDocument()
    expect(screen.getByText('No unpromoted records were listed in this result. This does not mean any records were promoted.')).toBeInTheDocument()
    expect(screen.getByText('document has no extracted records to promote')).toBeInTheDocument()
    expect(screen.queryByText('Every extracted record was admitted to the well record.')).not.toBeInTheDocument()
  })

  it('explains the preview limitation in Persian', async () => {
    const user = userEvent.setup()
    window.localStorage.setItem('drillai.locale', 'fa')
    apiMock.processDocument.mockResolvedValue({ processing: processingReport() })
    renderWorkspace()
    await user.click(await screen.findByRole('button', { name: 'اجرای آزمایشی' }))
    expect(await screen.findByText(/فقط پیش‌نمایش است: تغییری ذخیره نشد/)).toBeInTheDocument()
    expect(screen.getByText(/در این پیش‌نمایش رکورد مستثناشده‌ای فهرست نشده است/)).toBeInTheDocument()
    expect(screen.queryByText(/17 رکورد بنا بر گزارش ارتقا یافت/)).not.toBeInTheDocument()
  })

  it('does not display an error for one document as an error for another', async () => {
    const user = userEvent.setup()
    prepareSecondDocument()
    let reject!: (reason: Error) => void
    apiMock.processDocument.mockReturnValue(new Promise((_resolve, fail) => { reject = fail }))
    renderWorkspace()
    await user.click(await screen.findByRole('button', { name: 'Dry run' }))
    await user.click(screen.getByRole('button', { name: /Second report/ }))
    await act(async () => { reject(new Error('original document failed')) })
    expect(screen.queryByText('original document failed')).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /Daily drilling report/ }))
    expect(await screen.findByText('original document failed')).toBeInTheDocument()
  })

  it.each([
    ['document', { document_id: 'another_document' }],
    ['well', { well_id: 'another_well' }],
    ['mode', { dry_run: false }],
  ])('refuses a processing response with a mismatched %s', async (_field, overrides) => {
    const user = userEvent.setup()
    apiMock.processDocument.mockResolvedValue({ processing: processingReport(overrides) })
    renderWorkspace()
    await user.click(await screen.findByRole('button', { name: 'Dry run' }))
    expect(await screen.findByText(/Processing response does not match/)).toBeInTheDocument()
    expect(screen.queryByText('17 records reported promoted')).not.toBeInTheDocument()
  })
})

describe('DocumentWorkspace extracted-record review', () => {
  it('offers supported multi-format uploads and starts the scoped ingestion pipeline', async () => {
    const file = new File(['synthetic operations table'], 'operations.xlsx', {
      type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    })
    renderWorkspace()

    const upload = await screen.findByTestId('document-upload-file')
    expect(upload).toHaveAttribute('accept', '.pdf,.docx,.xlsx,.xlsm,.csv,.tsv,.txt,.md,.log')
    expect(screen.getByText('PDF, DOCX, XLSX/XLSM, CSV/TSV, TXT, Markdown or LOG. Scanned PDF OCR is opt-in.')).toBeInTheDocument()
    expect(screen.getByTestId('document-upload-type')).toContainElement(screen.getByRole('option', { name: 'Drilling document' }))
    fireEvent.change(upload, { target: { files: [file] } })

    await waitFor(() => expect(apiMock.uploadDocument).toHaveBeenCalledOnce())
    expect(apiMock.uploadDocument).toHaveBeenCalledWith(file, {
      well_id: documentRow.well_id,
      doc_type: 'ddr',
    })
  })

  it('processes multiple files serially and reports duplicate and validation failure separately', async () => {
    const user = userEvent.setup()
    let finishFirst!: (value: unknown) => void
    const first = new Promise((resolve) => { finishFirst = resolve })
    apiMock.uploadDocument
      .mockReturnValueOnce(first)
      .mockResolvedValueOnce({ document: { ...documentRow, id: 'doc_first', title: 'first.csv' }, job: { status: 'skipped_duplicate' } })
      .mockRejectedValueOnce(new ApiError(422, 'platform.validation_failed', 'empty file', {}, null, false, { messageFromServer: true }))
    renderWorkspace()
    const upload = await screen.findByTestId('document-upload-file')
    const files = [
      new File(['a'], 'first.csv', { type: 'text/csv' }),
      new File(['a'], 'same.csv', { type: 'text/csv' }),
      new File([], 'empty.csv', { type: 'text/csv' }),
    ]
    fireEvent.change(upload, { target: { files } })
    await waitFor(() => expect(apiMock.uploadDocument).toHaveBeenCalledTimes(1))
    expect(upload).toBeDisabled()
    expect(screen.getByText('Uploading and ingesting…')).toBeInTheDocument()
    expect(screen.getAllByText('Waiting to upload')).toHaveLength(2)
    finishFirst({ document: { ...documentRow, id: 'doc_first', title: 'first.csv' }, job: { status: 'completed' } })
    await waitFor(() => expect(apiMock.uploadDocument).toHaveBeenCalledTimes(3))
    await screen.findByText('Processed 3 of 3 files')
    const items = screen.getAllByTestId('document-upload-item')
    expect(within(items[0]!).getByText(/Uploaded first.csv/)).toBeInTheDocument()
    expect(within(items[1]!).getByText(/Identical content was already ingested/)).toBeInTheDocument()
    expect(within(items[2]!).getByTestId('error-state')).toHaveAttribute('data-http-status', '422')
    expect(within(items[2]!).queryByRole('button', { name: /retry/i })).not.toBeInTheDocument()
    expect(apiMock.uploadDocument.mock.calls.map((call) => call[0])).toEqual(files)
    expect(apiMock.uploadDocument.mock.calls.every((call) => call[1].well_id === documentRow.well_id)).toBe(true)
    expect(upload).toBeDisabled() // results cannot be silently replaced by another selection
    await user.click(screen.getByRole('button', { name: 'Clear completed batch' }))
    expect(upload).toBeEnabled()
  })

  it('requires an explicit user retry after an ambiguous network failure', async () => {
    const user = userEvent.setup()
    apiMock.listWellbores.mockResolvedValue({ items: [
      { id: 'wb_first', well_id: documentRow.well_id, name: 'First bore' },
      { id: 'wb_second', well_id: documentRow.well_id, name: 'Second bore' },
    ], total: 2 })
    apiMock.uploadDocument.mockRejectedValueOnce(new ApiError(0, 'network.timeout', 'timed out', {}, null, true, { kind: 'timeout' }))
      .mockResolvedValueOnce({ document: { ...documentRow, id: 'doc_reused', title: 'retry.csv', wellbore_id: 'wb_first' }, job: { status: 'skipped_duplicate' } })
    renderWorkspace()
    await screen.findByRole('option', { name: /First bore/ })
    await user.selectOptions(screen.getByTestId('document-upload-wellbore'), 'wb_first')
    const file = new File(['a'], 'retry.csv', { type: 'text/csv' })
    fireEvent.change(await screen.findByTestId('document-upload-file'), { target: { files: [file] } })
    const button = await screen.findByRole('button', { name: 'Retry this file' })
    expect(apiMock.uploadDocument).toHaveBeenCalledTimes(1)
    expect(screen.getByText(/earlier request may have reached the server/i)).toBeInTheDocument()
    await user.selectOptions(screen.getByTestId('document-upload-wellbore'), 'wb_second')
    await user.click(button)
    await screen.findByText(/Identical content was already ingested/)
    expect(apiMock.uploadDocument).toHaveBeenCalledTimes(2)
    expect(apiMock.uploadDocument.mock.calls[1]![0]).toBe(file)
    expect(apiMock.uploadDocument.mock.calls[1]![1]).toEqual(apiMock.uploadDocument.mock.calls[0]![1])
    expect(apiMock.uploadDocument.mock.calls[1]![1].wellbore_id).toBe('wb_first')
  })

  it('stops only unsent files and resumes them explicitly with their original scope', async () => {
    const user = userEvent.setup()
    apiMock.listWellbores.mockResolvedValue({ items: [
      { id: 'wb_first', well_id: documentRow.well_id, name: 'First bore' },
      { id: 'wb_second', well_id: documentRow.well_id, name: 'Second bore' },
    ], total: 2 })
    let finishFirst!: (value: unknown) => void
    let finishSecond!: (value: unknown) => void
    apiMock.uploadDocument
      .mockReturnValueOnce(new Promise((resolve) => { finishFirst = resolve }))
      .mockReturnValueOnce(new Promise((resolve) => { finishSecond = resolve }))
      .mockResolvedValueOnce({ document: { ...documentRow, id: 'doc_third', title: 'third.csv' }, job: { status: 'completed' } })
    renderWorkspace()
    await screen.findByRole('option', { name: /First bore/ })
    await user.selectOptions(screen.getByTestId('document-upload-wellbore'), 'wb_first')
    const files = ['first.csv', 'second.csv', 'third.csv'].map((name) => new File([name], name))
    fireEvent.change(await screen.findByTestId('document-upload-file'), { target: { files } })
    await waitFor(() => expect(apiMock.uploadDocument).toHaveBeenCalledTimes(1))
    await user.click(screen.getByRole('button', { name: 'Stop queued files' }))
    expect(screen.getAllByText('Not sent. The current upload, if any, may still finish.')).toHaveLength(2)
    expect(screen.queryByRole('button', { name: 'Upload unsent files' })).not.toBeInTheDocument()
    expect(apiMock.uploadDocument).toHaveBeenCalledTimes(1)
    finishFirst({ document: { ...documentRow, id: 'doc_first', title: 'first.csv' }, job: { status: 'completed' } })
    const resume = await screen.findByRole('button', { name: 'Upload unsent files' })
    expect(screen.getByText('Processed 1 of 3 files')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Discard unsent files and clear results' })).toBeInTheDocument()
    await user.selectOptions(screen.getByTestId('document-upload-wellbore'), 'wb_second')
    expect(apiMock.uploadDocument).toHaveBeenCalledTimes(1)
    await user.click(resume)
    await waitFor(() => expect(apiMock.uploadDocument).toHaveBeenCalledTimes(2))
    await user.click(screen.getByRole('button', { name: 'Stop queued files' }))
    expect(screen.getAllByText('Not sent. The current upload, if any, may still finish.')).toHaveLength(1)
    finishSecond({ document: { ...documentRow, id: 'doc_second', title: 'second.csv' }, job: { status: 'completed' } })
    await user.click(await screen.findByRole('button', { name: 'Upload unsent files' }))
    await screen.findByText('Processed 3 of 3 files')
    expect(apiMock.uploadDocument.mock.calls.map((call) => call[0])).toEqual(files)
    expect(apiMock.uploadDocument.mock.calls.every((call) => call[1].wellbore_id === 'wb_first')).toBe(true)
    expect(screen.queryByText('Not sent. The current upload, if any, may still finish.')).not.toBeInTheDocument()
  })

  it('does not retry an ambiguous in-flight failure when unsent files are resumed', async () => {
    const user = userEvent.setup()
    let rejectFirst!: (reason: Error) => void
    apiMock.uploadDocument
      .mockReturnValueOnce(new Promise((_resolve, reject) => { rejectFirst = reject }))
      .mockResolvedValueOnce({ document: { ...documentRow, id: 'doc_second', title: 'second.csv' }, job: { status: 'completed' } })
    renderWorkspace()
    const files = [new File(['a'], 'first.csv'), new File(['b'], 'second.csv')]
    fireEvent.change(await screen.findByTestId('document-upload-file'), { target: { files } })
    await user.click(await screen.findByRole('button', { name: 'Stop queued files' }))
    rejectFirst(new ApiError(0, 'network.timeout', 'timed out', {}, null, true, { kind: 'timeout' }))
    await screen.findByRole('button', { name: 'Retry this file' })
    expect(screen.getByText(/earlier request may have reached the server/i)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Upload unsent files' }))
    await screen.findByText('Processed 2 of 2 files')
    expect(apiMock.uploadDocument.mock.calls.map((call) => call[0])).toEqual(files)
    expect(screen.getByRole('button', { name: 'Retry this file' })).toBeInTheDocument()
  })

  it('explains stopped and resumable files in Persian', async () => {
    const user = userEvent.setup()
    window.localStorage.setItem('drillai.locale', 'fa')
    let finish!: (value: unknown) => void
    apiMock.uploadDocument.mockReturnValueOnce(new Promise((resolve) => { finish = resolve }))
    renderWorkspace()
    fireEvent.change(await screen.findByTestId('document-upload-file'), { target: { files: [
      new File(['a'], 'first.csv'), new File(['b'], 'second.csv'),
    ] } })
    await user.click(await screen.findByRole('button', { name: 'توقف فایل‌های در صف' }))
    expect(screen.getByText(/ارسال نشده است/)).toBeInTheDocument()
    finish({ document: { ...documentRow, id: 'doc_first', title: 'first.csv' }, job: { status: 'completed' } })
    expect(await screen.findByRole('button', { name: 'بارگذاری فایل‌های ارسال‌نشده' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'حذف فایل‌های ارسال‌نشده و پاک‌کردن نتایج' })).toBeInTheDocument()
    expect(apiMock.uploadDocument).toHaveBeenCalledTimes(1)
  })

  it('does not send queued files after leaving the workspace', async () => {
    let finishFirst!: (value: unknown) => void
    apiMock.uploadDocument.mockReturnValueOnce(new Promise((resolve) => { finishFirst = resolve }))
    const view = renderWorkspace()
    fireEvent.change(await screen.findByTestId('document-upload-file'), { target: { files: [
      new File(['a'], 'first.csv'), new File(['b'], 'second.csv'),
    ] } })
    await waitFor(() => expect(apiMock.uploadDocument).toHaveBeenCalledTimes(1))
    view.unmount()
    finishFirst({ document: { ...documentRow, id: 'doc_first', title: 'first.csv' }, job: { status: 'completed' } })
    await new Promise((resolve) => setTimeout(resolve, 0))
    expect(apiMock.uploadDocument).toHaveBeenCalledTimes(1)
  })

  it('uploads with explicit wellbore and section scope from the selected hierarchy', async () => {
    const user = userEvent.setup()
    apiMock.listWellbores.mockResolvedValue({
      items: [{ id: 'wb_review_1', well_id: documentRow.well_id, name: 'Main bore' }],
      total: 1,
    })
    apiMock.listSections.mockResolvedValue({
      items: [{ id: 'sec_review_1', wellbore_id: 'wb_review_1', name: '12-1/4 inch section' }],
      total: 1,
    })
    renderWorkspace()

    await screen.findByRole('option', { name: /Main bore/ })
    await user.selectOptions(screen.getByTestId('document-upload-wellbore'), 'wb_review_1')
    await screen.findByRole('option', { name: /12-1\/4 inch section/ })
    await user.selectOptions(screen.getByTestId('document-upload-section'), 'sec_review_1')
    const file = new File(['synthetic source'], 'scoped-ddr.csv', { type: 'text/csv' })
    fireEvent.change(await screen.findByTestId('document-upload-file'), { target: { files: [file] } })

    await waitFor(() => expect(apiMock.uploadDocument).toHaveBeenCalledOnce())
    expect(apiMock.uploadDocument).toHaveBeenCalledWith(file, {
      well_id: documentRow.well_id,
      wellbore_id: 'wb_review_1',
      section_id: 'sec_review_1',
      doc_type: 'ddr',
    })
  })

  it('opens a bilingual review surface and submits an optimistic, audited correction through the API wrapper', async () => {
    const user = userEvent.setup()
    apiMock.listEvidence.mockResolvedValue({
      items: [{
        id: 'evidence_record_review_1',
        subject_kind: 'extracted_record.depth_reading',
        subject_id: record.id,
        evidence_kind: 'document_region',
        evidence_id: 'reg_review_1',
        document_id: documentRow.id,
        region_id: 'reg_review_1',
        page_number: 1,
        well_id: documentRow.well_id,
        locator: {
          source: { format: 'xlsx', kind: 'table_row', sheet: 'Shift report', row: 12 },
          field_locations: { bit_depth_si: { format: 'xlsx', sheet: 'Shift report', cell: 'D12' } },
        },
        excerpt: 'Bit depth: 1000 m',
        confidence: 0.7,
        relevance: 1,
        weight: 1,
        method: 'label_value',
        quote_verified: true,
        quote_check: 'region_text',
        created_at: '2026-11-01T10:00:00Z',
      }],
      total: 1,
    })
    renderWorkspace()

    await user.click(await screen.findByTestId(`extracted-record-review-open-${record.id}`))
    expect(await screen.findByRole('heading', { name: 'Review extracted record' })).toBeInTheDocument()
    const sourceEvidence = await screen.findByTestId('extracted-record-review-evidence')
    expect(sourceEvidence).toHaveTextContent('Source locator')
    expect(sourceEvidence).toHaveTextContent('field_locations')
    expect(sourceEvidence).toHaveTextContent('D12')
    fireEvent.change(screen.getByTestId('extracted-record-review-payload'), {
      target: { value: '{\n  "bit_depth_si": 1001.5\n}' },
    })
    await user.type(screen.getByTestId('extracted-record-review-reason'), 'Checked against the source page')
    await user.click(screen.getByTestId('extracted-record-review-submit'))

    await waitFor(() => expect(apiMock.reviewExtractedRecord).toHaveBeenCalledOnce())
    expect(apiMock.reviewExtractedRecord).toHaveBeenCalledWith(
      documentRow.id,
      record.id,
      {
        expected_version: 1,
        decision: 'validate',
        reason: 'Checked against the source page',
        changes: { payload: { bit_depth_si: 1001.5 } },
      },
      expect.stringMatching(/^ui-record-review-rec_review_1-v1-/),
    )
  })

  it('does not offer editing of a payload still truncated by the bounded review endpoint', async () => {
    const user = userEvent.setup()
    apiMock.getExtractedRecord.mockResolvedValue({ ...record, payload_truncated: true })
    renderWorkspace()

    await user.click(await screen.findByTestId(`extracted-record-review-open-${record.id}`))

    expect(await screen.findByRole('alert')).toHaveTextContent('exceeds the safe review payload limit')
    expect(screen.queryByTestId('extracted-record-review-form')).not.toBeInTheDocument()
  })

  it('renders the review form in Persian with RTL layout and an LTR JSON editor', async () => {
    const user = userEvent.setup()
    window.localStorage.setItem('drillai.locale', 'fa')
    renderWorkspace()

    await user.click(await screen.findByTestId(`extracted-record-review-open-${record.id}`))

    expect(await screen.findByRole('heading', { name: 'بازبینی رکورد استخراج‌شده' })).toBeInTheDocument()
    expect(document.documentElement.dir).toBe('rtl')
    expect(screen.getByTestId('extracted-record-review-payload')).toHaveAttribute('dir', 'ltr')
    expect(screen.getByText('استخراج‌شده')).toBeInTheDocument()
  })
})
