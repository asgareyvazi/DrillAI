import { useEffect, useRef, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { ApiError } from '../../api/client'
import { drillingApi } from '../../api/endpoints'
import { Button, ErrorState } from '../../components/common'
import { useI18n } from '../../i18n'

type Scope = {
  well_id: string
  wellbore_id?: string
  section_id?: string
  operation_id?: string
  doc_type: string
}
type UploadResult = Awaited<ReturnType<typeof drillingApi.uploadDocument>>
type UploadEntry = {
  id: number
  file: File
  scope: Scope
  phase: 'waiting' | 'uploading' | 'done' | 'error'
  result?: UploadResult
  error?: unknown
}

/** Files are submitted serially to the existing scoped endpoint; no implicit retry or promotion. */
export function DocumentUploadBatch({ scope, onSelect }: { scope: Scope; onSelect: (documentId: string) => void }) {
  const { t } = useI18n()
  const queryClient = useQueryClient()
  const [entries, setEntries] = useState<UploadEntry[]>([])
  const [busy, setBusy] = useState(false)
  const busyRef = useRef(false)
  const mounted = useRef(false)
  const nextId = useRef(0)

  useEffect(() => {
    mounted.current = true
    return () => { mounted.current = false }
  }, [])

  useEffect(() => {
    if (!busy) return
    const warn = (event: BeforeUnloadEvent) => {
      event.preventDefault()
      event.returnValue = ''
    }
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [busy])

  async function send(batch: UploadEntry[], autoSelect: boolean) {
    if (busyRef.current || batch.length === 0) return
    busyRef.current = true
    setBusy(true)
    try {
      for (const item of batch) {
        // Stop queued files after leaving the workspace. The request already sent may have committed.
        if (!mounted.current) break
        setEntries((current) => current.map((entry) => entry.id === item.id
          ? { ...entry, phase: 'uploading', error: undefined } : entry))
        try {
          const result = await drillingApi.uploadDocument(item.file, item.scope)
          // Refresh the captured well, never whichever well the user navigated to later.
          void queryClient.invalidateQueries({ queryKey: ['documents', item.scope.well_id] })
          if (!mounted.current) break
          setEntries((current) => current.map((entry) => entry.id === item.id
            ? { ...entry, phase: 'done', result, error: undefined } : entry))
          if (autoSelect) onSelect(result.document.id)
        } catch (error) {
          // A server-side ingestion failure or lost response may still have stored a document.
          void queryClient.invalidateQueries({ queryKey: ['documents', item.scope.well_id] })
          if (!mounted.current) break
          setEntries((current) => current.map((entry) => entry.id === item.id
            ? { ...entry, phase: 'error', error, result: undefined } : entry))
        }
      }
    } finally {
      busyRef.current = false
      if (mounted.current) setBusy(false)
    }
  }

  function choose(files: FileList | null) {
    if (busyRef.current || !files?.length) return
    const captured = { ...scope }
    const batch = Array.from(files, (file): UploadEntry => ({
      id: ++nextId.current, file, scope: captured, phase: 'waiting',
    }))
    setEntries(batch)
    void send(batch, batch.length === 1)
  }

  return (
    <div className="space-y-2">
      <label htmlFor="document-upload-file" className="text-xs font-medium">{t('documents.chooseFiles')}</label>
      <input
        id="document-upload-file"
        type="file"
        multiple
        disabled={busy || entries.length > 0}
        data-testid="document-upload-file"
        accept=".pdf,.docx,.xlsx,.xlsm,.csv,.tsv,.txt,.md,.log"
        className="w-full rounded border border-graphite-300 p-1.5 text-xs dark:border-graphite-700"
        onChange={(event) => {
          choose(event.target.files)
          // The same file may be selected again after a failure.
          event.target.value = ''
        }}
      />
      <p className="text-[11px] text-graphite-500">{t('documents.batchScopeHint')}</p>
      {entries.length > 0 && (
        <div aria-live="polite" data-testid="document-upload-batch" className="space-y-2">
          <p className="text-xs font-medium">{t('documents.batchProgress', {
            completed: entries.filter((entry) => entry.phase === 'done' || entry.phase === 'error').length,
            total: entries.length,
          })}</p>
          <ul className="space-y-2">
            {entries.map((entry) => (
              <li key={entry.id} data-testid="document-upload-item" className="rounded border border-graphite-200 p-2 text-xs dark:border-graphite-700">
                <p className="break-all font-medium">{entry.file.name}</p>
                {entry.phase === 'waiting' && <p>{t('documents.batchWaiting')}</p>}
                {entry.phase === 'uploading' && <p>{t('documents.batchUploading')}</p>}
                {entry.phase === 'done' && entry.result && (
                  <>
                    <p>{entry.result.job?.status === 'skipped_duplicate'
                      ? t('documents.batchReused', { title: entry.result.document.title })
                      : t('documents.batchUploaded', { title: entry.result.document.title, status: entry.result.job?.status ?? t('documents.batchNoJob') })}</p>
                    <Button size="sm" onClick={() => onSelect(entry.result!.document.id)}>{t('documents.batchOpen')}</Button>
                  </>
                )}
                {entry.phase === 'error' && (
                  <>
                    <ErrorState error={entry.error} showCancelled />
                    {entry.error instanceof ApiError && entry.error.isRetryable && (
                      <>
                        <p className="my-1 text-[11px]">{t('documents.batchRetryWarning')}</p>
                        <Button size="sm" disabled={busy} onClick={() => void send([entry], false)}>{t('documents.batchRetry')}</Button>
                      </>
                    )}
                  </>
                )}
              </li>
            ))}
          </ul>
          <Button size="sm" disabled={busy} onClick={() => setEntries([])}>{t('documents.batchClear')}</Button>
        </div>
      )}
    </div>
  )
}
