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
  phase: 'waiting' | 'uploading' | 'done' | 'error' | 'not_sent'
  result?: UploadResult
  error?: unknown
}

/** A successful HTTP response must still describe the requested document and supplied scope. */
function matchesUploadScope(result: UploadResult, scope: Scope): boolean {
  const document = result?.document
  return Boolean(
    document && typeof document.id === 'string' && document.id.trim() &&
    typeof document.title === 'string' && document.well_id === scope.well_id &&
    document.doc_type === scope.doc_type &&
    (!scope.wellbore_id || document.wellbore_id === scope.wellbore_id) &&
    (!scope.section_id || document.section_id === scope.section_id) &&
    (!scope.operation_id || document.operation_id === scope.operation_id),
  )
}

class UploadContextError extends Error {}

/** Files are submitted serially to the existing scoped endpoint; no implicit retry or promotion. */
export function DocumentUploadBatch({ scope, onSelect }: { scope: Scope; onSelect: (documentId: string) => void }) {
  const { t } = useI18n()
  const queryClient = useQueryClient()
  const [entries, setEntries] = useState<UploadEntry[]>([])
  const [busy, setBusy] = useState(false)
  const busyRef = useRef(false)
  const stopRequested = useRef(false)
  const mounted = useRef(false)
  const nextId = useRef(0)
  const hasUnsent = entries.some((entry) => entry.phase === 'not_sent')

  useEffect(() => {
    mounted.current = true
    return () => { mounted.current = false }
  }, [])

  useEffect(() => {
    if (!busy && !hasUnsent) return
    const warn = (event: BeforeUnloadEvent) => {
      event.preventDefault()
      event.returnValue = ''
    }
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [busy, hasUnsent])

  async function send(batch: UploadEntry[], autoSelect: boolean) {
    if (busyRef.current || batch.length === 0) return
    busyRef.current = true
    stopRequested.current = false
    setBusy(true)
    // A resumed batch can contain only files explicitly marked not sent. Restore their waiting
    // state before the first request; failed or completed entries are never retried implicitly.
    const resumedIds = new Set(batch.filter((entry) => entry.phase === 'not_sent').map((entry) => entry.id))
    if (resumedIds.size) {
      setEntries((current) => current.map((entry) => resumedIds.has(entry.id)
        ? { ...entry, phase: 'waiting' } : entry))
    }
    try {
      for (const item of batch) {
        // Stop queued files after leaving the workspace or on user request. The current request is
        // never aborted: it may already have been committed, even if the response is lost.
        if (!mounted.current || stopRequested.current) break
        setEntries((current) => current.map((entry) => entry.id === item.id
          ? { ...entry, phase: 'uploading', error: undefined } : entry))
        try {
          const result = await drillingApi.uploadDocument(item.file, item.scope)
          // Refresh the captured well, never whichever well the user navigated to later.
          void queryClient.invalidateQueries({ queryKey: ['documents', item.scope.well_id] })
          if (!mounted.current) break
          if (!matchesUploadScope(result, item.scope)) {
            throw new UploadContextError(t('documents.batchContextMismatch'))
          }
          setEntries((current) => current.map((entry) => entry.id === item.id
            ? { ...entry, phase: 'done', result, error: undefined } : entry))
          if (autoSelect) onSelect(result.document.id)
        } catch (error) {
          // A server-side ingestion failure or lost response may still have stored a document.
          void queryClient.invalidateQueries({ queryKey: ['documents', item.scope.well_id] })
          if (!mounted.current) break
          if (error instanceof UploadContextError) stopRequested.current = true
          setEntries((current) => current.map((entry) => {
            if (entry.id === item.id) return { ...entry, phase: 'error', error, result: undefined }
            if (error instanceof UploadContextError && entry.phase === 'waiting') return { ...entry, phase: 'not_sent' }
            return entry
          }))
        }
      }
    } finally {
      busyRef.current = false
      if (mounted.current) setBusy(false)
    }
  }

  function stopQueued() {
    if (!busyRef.current) return
    stopRequested.current = true
    setEntries((current) => current.map((entry) => entry.phase === 'waiting'
      ? { ...entry, phase: 'not_sent' } : entry))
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
                {entry.phase === 'not_sent' && <p>{t('documents.batchNotSent')}</p>}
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
          {!busy && hasUnsent && (
            <p className="text-xs text-graphite-600 dark:text-graphite-300" role="note">
              {t('documents.batchUnsentNavigationWarning')}
            </p>
          )}
          <div className="flex flex-wrap gap-2">
            {busy && entries.some((entry) => entry.phase === 'waiting') && (
              <Button size="sm" onClick={stopQueued}>{t('documents.batchStopQueued')}</Button>
            )}
            {!busy && hasUnsent && (
              <Button size="sm" onClick={() => void send(entries.filter((entry) => entry.phase === 'not_sent'), false)}>
                {t('documents.batchResumeUnsent')}
              </Button>
            )}
            <Button size="sm" disabled={busy} onClick={() => setEntries([])}>
              {t(hasUnsent ? 'documents.batchDiscardUnsent' : 'documents.batchClear')}
            </Button>
          </div>
        </div>
      )}
    </div>
  )
}
