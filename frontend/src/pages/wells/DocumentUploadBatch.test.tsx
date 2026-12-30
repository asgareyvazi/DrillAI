import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { ComponentProps } from 'react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { I18nProvider } from '../../i18n'
import { DocumentUploadBatch } from './DocumentUploadBatch'

const api = vi.hoisted(() => ({ uploadDocument: vi.fn() }))
vi.mock('../../api/endpoints', () => ({ drillingApi: { uploadDocument: api.uploadDocument } }))

const scope = { well_id: 'well_a', wellbore_id: 'bore_a', section_id: 'section_a', operation_id: 'operation_a', doc_type: 'ddr' }
const matchingDocument = { id: 'doc_a', title: 'synthetic.csv', ...scope }
const warning = /The upload response did not match the selected well/

function renderBatch(selectedScope: ComponentProps<typeof DocumentUploadBatch>['scope'] = scope) {
  const select = vi.fn()
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } })
  render(<I18nProvider><QueryClientProvider client={client}>
    <DocumentUploadBatch scope={selectedScope} onSelect={select} />
  </QueryClientProvider></I18nProvider>)
  return select
}

beforeEach(() => {
  window.localStorage.setItem('drillai.locale', 'en')
  api.uploadDocument.mockReset()
})

describe('document upload response scope', () => {
  it.each([
    ['missing document', null],
    ['blank id', { ...matchingDocument, id: '  ' }],
    ['missing title', { ...matchingDocument, title: null }],
    ['well', { ...matchingDocument, well_id: 'well_b' }],
    ['document type', { ...matchingDocument, doc_type: 'survey_report' }],
    ['wellbore', { ...matchingDocument, wellbore_id: 'bore_b' }],
    ['section', { ...matchingDocument, section_id: 'section_b' }],
    ['operation', { ...matchingDocument, operation_id: 'operation_b' }],
  ])('refuses a successful response with mismatched %s', async (_name, document) => {
    api.uploadDocument.mockResolvedValue({ document, job: { status: 'completed' } })
    const select = renderBatch()
    fireEvent.change(screen.getByTestId('document-upload-file'), { target: { files: [new File(['synthetic'], 'test.csv')] } })
    expect(await screen.findByText(warning)).toBeInTheDocument()
    expect(screen.getByText(/upload may have been saved/i)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Open document' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Retry this file' })).not.toBeInTheDocument()
    expect(select).not.toHaveBeenCalled()
    expect(api.uploadDocument).toHaveBeenCalledTimes(1)
  })

  it('pauses the rest of the batch and resumes only unsent items after an explicit action', async () => {
    const user = userEvent.setup()
    api.uploadDocument
      .mockResolvedValueOnce({ document: { ...matchingDocument, well_id: 'well_b' }, job: { status: 'completed' } })
      .mockResolvedValueOnce({ document: { ...matchingDocument, id: 'doc_b', title: 'second.csv' }, job: { status: 'completed' } })
    const select = renderBatch()
    const files = [new File(['a'], 'first.csv'), new File(['b'], 'second.csv')]
    fireEvent.change(screen.getByTestId('document-upload-file'), { target: { files } })
    await screen.findByText(warning)
    expect(await screen.findByText('Not sent. The current upload, if any, may still finish.')).toBeInTheDocument()
    expect(screen.getByText('Processed 1 of 2 files')).toBeInTheDocument()
    expect(api.uploadDocument).toHaveBeenCalledTimes(1)
    expect(select).not.toHaveBeenCalled()
    await user.click(screen.getByRole('button', { name: 'Upload unsent files' }))
    await screen.findByText('Processed 2 of 2 files')
    expect(api.uploadDocument.mock.calls.map((call) => call[0])).toEqual(files)
    expect(api.uploadDocument.mock.calls.every((call) => call[1].well_id === 'well_a')).toBe(true)
    expect(select).not.toHaveBeenCalled()
    await user.click(screen.getByRole('button', { name: 'Open document' }))
    expect(select).toHaveBeenCalledWith('doc_b')
  })

  it('warns in Persian that an unverified upload may have been saved', async () => {
    window.localStorage.setItem('drillai.locale', 'fa')
    api.uploadDocument.mockResolvedValue({ document: { ...matchingDocument, well_id: 'other-well' }, job: null })
    const select = renderBatch()
    fireEvent.change(screen.getByTestId('document-upload-file'), { target: { files: [new File(['a'], 'first.csv')] } })
    expect(await screen.findByText(/ممکن است فایل ذخیره شده باشد/)).toBeInTheDocument()
    expect(screen.queryByText('other-well')).not.toBeInTheDocument()
    expect(select).not.toHaveBeenCalled()
  })

  it('accepts server-derived details that the user did not explicitly supply', async () => {
    api.uploadDocument.mockResolvedValue({ document: matchingDocument, job: { status: 'skipped_duplicate' } })
    const select = renderBatch({ well_id: 'well_a', doc_type: 'ddr' })
    fireEvent.change(screen.getByTestId('document-upload-file'), { target: { files: [new File(['same'], 'same.csv')] } })
    await waitFor(() => expect(select).toHaveBeenCalledWith('doc_a'))
    expect(screen.getByText(/Identical content was already ingested/)).toBeInTheDocument()
    expect(screen.queryByText(warning)).not.toBeInTheDocument()
  })
})
