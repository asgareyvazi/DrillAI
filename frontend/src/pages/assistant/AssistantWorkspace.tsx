import { useEffect, useMemo, useRef, useState } from 'react'
import { api, ApiError } from '../../api/client'

type AssistantHealth = {
  status: string
  profile: string
  provider: string
  model: string
  local_endpoint: boolean
  cloud_enabled: boolean
  document_count: number
}

type DocumentRecord = {
  id: string
  filename: string
  media_type: string
  sha256: string
  size_bytes: number
  page_count: number
  chunk_count: number
  created_at: string
}

type Citation = {
  index: number
  document_id: string
  filename: string
  page: number
  chunk_id: string
  quote: string
  score: number
}

type AssistantMessage = {
  id: string
  conversation_id: string
  role: 'user' | 'assistant'
  content: string
  citations: Citation[]
  metadata: Record<string, unknown>
  created_at: string
}

type Conversation = {
  id: string
  title: string
  created_at: string
  updated_at: string
  message_count: number
}

type AskResponse = {
  conversation_id: string
  message: AssistantMessage
}

type EngineSummary = {
  key: string
  name: string
  version: string
  category?: string
  summary?: string
  validation_status?: string
  input_schema?: Record<string, unknown>
}

function sizeLabel(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

function errorText(error: unknown): string {
  if (error instanceof ApiError) return error.message
  if (error instanceof Error) return error.message
  return String(error)
}

function createdDate(value: string): string {
  try {
    return new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(value))
  } catch {
    return value
  }
}

const exampleQuestions = [
  'What mud weight was used in the 12.25 inch section?',
  'Which day did stuck pipe occur, and what evidence supports it?',
  'Summarise the casing shoe test results with page citations.',
  'List conflicting values for flow rate or standpipe pressure.',
]

export default function AssistantWorkspace() {
  const [health, setHealth] = useState<AssistantHealth | null>(null)
  const [documents, setDocuments] = useState<DocumentRecord[]>([])
  const [conversations, setConversations] = useState<Conversation[]>([])
  const [messages, setMessages] = useState<AssistantMessage[]>([])
  const [selectedConversation, setSelectedConversation] = useState<string | null>(null)
  const [selectedDocuments, setSelectedDocuments] = useState<Set<string>>(new Set())
  const [question, setQuestion] = useState('')
  const [useCloud, setUseCloud] = useState(false)
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [engines, setEngines] = useState<EngineSummary[]>([])
  const [engineKey, setEngineKey] = useState('')
  const [engineInput, setEngineInput] = useState('{\n  \n}')
  const [engineOutput, setEngineOutput] = useState<Record<string, unknown> | null>(null)
  const fileInput = useRef<HTMLInputElement | null>(null)
  const bottomRef = useRef<HTMLDivElement | null>(null)

  const selectedDocumentIds = useMemo(() => Array.from(selectedDocuments), [selectedDocuments])

  async function loadAll() {
    setError(null)
    try {
      const [nextHealth, nextDocuments, nextConversations, nextEngines] = await Promise.all([
        api.get<AssistantHealth>('/assistant/health'),
        api.get<DocumentRecord[]>('/assistant/documents'),
        api.get<Conversation[]>('/assistant/conversations'),
        api.get<EngineSummary[]>('/assistant/engines'),
      ])
      setHealth(nextHealth)
      setDocuments(nextDocuments)
      setConversations(nextConversations)
      setEngines(nextEngines)
      if (!engineKey && nextEngines.length) setEngineKey(nextEngines[0].key)
    } catch (cause) {
      setError(errorText(cause))
    }
  }

  useEffect(() => {
    void loadAll()
  }, [])

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [messages.length, busy])

  async function upload(files: FileList | null) {
    if (!files?.length) return
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      for (const file of Array.from(files)) {
        const form = new FormData()
        form.append('file', file)
        const result = await api.upload<{ document: DocumentRecord; created: boolean }>('/assistant/documents', form, {
          timeoutMs: null,
        })
        setNotice(result.created ? `Indexed ${result.document.filename}.` : `${result.document.filename} was already indexed.`)
      }
      await loadAll()
    } catch (cause) {
      setError(errorText(cause))
    } finally {
      setBusy(false)
      if (fileInput.current) fileInput.current.value = ''
    }
  }

  async function removeDocument(documentId: string) {
    if (!confirm('Remove this document from the local DrillAI library?')) return
    setBusy(true)
    setError(null)
    try {
      await api.delete<void>(`/assistant/documents/${documentId}`)
      setSelectedDocuments((current) => {
        const next = new Set(current)
        next.delete(documentId)
        return next
      })
      await loadAll()
    } catch (cause) {
      setError(errorText(cause))
    } finally {
      setBusy(false)
    }
  }

  async function openConversation(id: string) {
    setSelectedConversation(id)
    setError(null)
    try {
      setMessages(await api.get<AssistantMessage[]>(`/assistant/conversations/${id}/messages`))
    } catch (cause) {
      setError(errorText(cause))
    }
  }

  function newConversation() {
    setSelectedConversation(null)
    setMessages([])
    setQuestion('')
  }

  async function deleteConversation(id: string) {
    if (!confirm('Delete this conversation?')) return
    setBusy(true)
    try {
      await api.delete<void>(`/assistant/conversations/${id}`)
      if (selectedConversation === id) newConversation()
      await loadAll()
    } catch (cause) {
      setError(errorText(cause))
    } finally {
      setBusy(false)
    }
  }

  async function ask() {
    const trimmed = question.trim()
    if (!trimmed) return
    setQuestion('')
    setBusy(true)
    setError(null)
    const localUserMessage: AssistantMessage = {
      id: `local-${Date.now()}`,
      conversation_id: selectedConversation ?? 'pending',
      role: 'user',
      content: trimmed,
      citations: [],
      metadata: {},
      created_at: new Date().toISOString(),
    }
    setMessages((current) => [...current, localUserMessage])
    try {
      const response = await api.post<AskResponse>(
        '/assistant/ask',
        {
          question: trimmed,
          conversation_id: selectedConversation,
          document_ids: selectedDocumentIds.length ? selectedDocumentIds : null,
          use_cloud: useCloud,
        },
        { timeoutMs: 180_000 },
      )
      setSelectedConversation(response.conversation_id)
      setMessages((current) => [...current, response.message])
      await loadAll()
    } catch (cause) {
      setError(errorText(cause))
    } finally {
      setBusy(false)
    }
  }

  async function runEngine() {
    if (!engineKey) return
    setBusy(true)
    setError(null)
    setEngineOutput(null)
    try {
      const inputs = JSON.parse(engineInput)
      const response = await api.post<Record<string, unknown>>(`/assistant/engines/${encodeURIComponent(engineKey)}/run`, {
        inputs,
      })
      setEngineOutput(response)
    } catch (cause) {
      setError(errorText(cause))
    } finally {
      setBusy(false)
    }
  }

  const activeEngine = engines.find((engine) => engine.key === engineKey)

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      <div className="border-b border-white/10 bg-slate-950/95 px-6 py-4 backdrop-blur">
        <div className="mx-auto flex max-w-[1680px] flex-wrap items-center justify-between gap-4">
          <div>
            <div className="flex items-center gap-3">
              <div className="grid h-10 w-10 place-items-center rounded-2xl bg-cyan-400 text-lg font-black text-slate-950">D</div>
              <div>
                <h1 className="text-xl font-semibold tracking-tight">DrillAI</h1>
                <p className="text-xs text-slate-400">Local-first drilling document assistant with citations and deterministic engineering tools</p>
              </div>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <span className="rounded-full border border-emerald-400/40 bg-emerald-400/10 px-3 py-1 text-emerald-200">
              {health?.status === 'ok' ? 'Local API ready' : 'Checking API'}
            </span>
            <span className="rounded-full border border-white/10 bg-white/5 px-3 py-1 text-slate-300">
              {health?.provider ?? 'provider'} · {health?.model ?? 'model'}
            </span>
            <span className="rounded-full border border-white/10 bg-white/5 px-3 py-1 text-slate-300">
              {documents.length} documents
            </span>
          </div>
        </div>
      </div>

      <div className="mx-auto grid max-w-[1680px] grid-cols-1 gap-4 p-4 xl:grid-cols-[330px_minmax(0,1fr)_380px]">
        <aside className="space-y-4">
          <section className="rounded-3xl border border-white/10 bg-white/[0.04] p-4 shadow-2xl shadow-black/20">
            <div className="flex items-center justify-between gap-3">
              <div>
                <h2 className="font-semibold">Document library</h2>
                <p className="text-xs text-slate-400">PDF, DOCX, TXT, MD and XLSX. Indexed locally in SQLite.</p>
              </div>
              <button
                className="rounded-xl bg-cyan-400 px-3 py-2 text-xs font-semibold text-slate-950 hover:bg-cyan-300 disabled:opacity-50"
                disabled={busy}
                onClick={() => fileInput.current?.click()}
              >
                Add
              </button>
              <input
                ref={fileInput}
                type="file"
                multiple
                className="hidden"
                accept=".pdf,.docx,.txt,.md,.xlsx"
                onChange={(event) => void upload(event.currentTarget.files)}
              />
            </div>
            <div className="mt-4 max-h-[420px] space-y-2 overflow-auto pr-1">
              {documents.length === 0 && (
                <div className="rounded-2xl border border-dashed border-white/15 p-4 text-sm text-slate-400">
                  Add a drilling report, procedure, programme or standard to start.
                </div>
              )}
              {documents.map((document) => (
                <div key={document.id} className="rounded-2xl border border-white/10 bg-slate-900/70 p-3">
                  <label className="flex cursor-pointer gap-3">
                    <input
                      type="checkbox"
                      className="mt-1 h-4 w-4 accent-cyan-400"
                      checked={selectedDocuments.has(document.id)}
                      onChange={(event) => {
                        setSelectedDocuments((current) => {
                          const next = new Set(current)
                          if (event.currentTarget.checked) next.add(document.id)
                          else next.delete(document.id)
                          return next
                        })
                      }}
                    />
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-sm font-medium">{document.filename}</span>
                      <span className="mt-1 block text-[11px] text-slate-400">
                        {document.page_count} pages · {document.chunk_count} chunks · {sizeLabel(document.size_bytes)}
                      </span>
                      <span className="mt-1 block text-[10px] text-slate-500">{createdDate(document.created_at)}</span>
                    </span>
                  </label>
                  <div className="mt-2 flex justify-end">
                    <button className="text-[11px] text-rose-300 hover:text-rose-200" onClick={() => void removeDocument(document.id)}>
                      remove
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </section>

          <section className="rounded-3xl border border-white/10 bg-white/[0.04] p-4">
            <div className="flex items-center justify-between">
              <h2 className="font-semibold">Conversations</h2>
              <button className="rounded-lg border border-white/10 px-2 py-1 text-xs text-slate-300 hover:bg-white/10" onClick={newConversation}>
                New
              </button>
            </div>
            <div className="mt-3 max-h-[300px] space-y-2 overflow-auto">
              {conversations.map((conversation) => (
                <div
                  key={conversation.id}
                  className={`rounded-2xl border p-3 ${selectedConversation === conversation.id ? 'border-cyan-400/60 bg-cyan-400/10' : 'border-white/10 bg-slate-900/60'}`}
                >
                  <button className="block w-full text-left text-sm font-medium" onClick={() => void openConversation(conversation.id)}>
                    {conversation.title}
                  </button>
                  <div className="mt-1 flex items-center justify-between text-[11px] text-slate-400">
                    <span>{conversation.message_count} messages</span>
                    <button className="text-rose-300 hover:text-rose-200" onClick={() => void deleteConversation(conversation.id)}>
                      delete
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </section>
        </aside>

        <main className="flex min-h-[calc(100vh-112px)] flex-col rounded-3xl border border-white/10 bg-white/[0.04] shadow-2xl shadow-black/20">
          <div className="border-b border-white/10 p-4">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <h2 className="text-lg font-semibold">Cited drilling Q&A</h2>
                <p className="text-sm text-slate-400">
                  Every answer must cite source excerpts. If evidence is missing, DrillAI refuses instead of guessing.
                </p>
              </div>
              <label className="flex max-w-sm items-start gap-2 rounded-2xl border border-amber-300/30 bg-amber-300/10 p-3 text-xs text-amber-100">
                <input type="checkbox" className="mt-0.5 accent-amber-300" checked={useCloud} onChange={(event) => setUseCloud(event.currentTarget.checked)} />
                <span>Use cloud LLM for this question. Document excerpts may leave this computer. Disabled unless configured.</span>
              </label>
            </div>
            <div className="mt-3 flex flex-wrap gap-2">
              {exampleQuestions.map((item) => (
                <button
                  key={item}
                  className="rounded-full border border-white/10 px-3 py-1 text-xs text-slate-300 hover:bg-white/10"
                  onClick={() => setQuestion(item)}
                >
                  {item}
                </button>
              ))}
            </div>
          </div>

          <div className="flex-1 space-y-4 overflow-auto p-4">
            {messages.length === 0 && (
              <div className="grid h-full place-items-center text-center">
                <div className="max-w-xl rounded-3xl border border-white/10 bg-slate-900/60 p-8">
                  <h3 className="text-xl font-semibold">Ask from your drilling documents</h3>
                  <p className="mt-2 text-sm text-slate-400">
                    Upload reports, programmes, procedures or standards. Then ask a technical question in English. DrillAI answers with page citations and keeps engineering calculations inside deterministic engines.
                  </p>
                </div>
              </div>
            )}
            {messages.map((message) => (
              <article key={message.id} className={`flex ${message.role === 'user' ? 'justify-end' : 'justify-start'}`}>
                <div className={`max-w-[82%] rounded-3xl p-4 ${message.role === 'user' ? 'bg-cyan-400 text-slate-950' : 'bg-slate-900 text-slate-100 ring-1 ring-white/10'}`}>
                  <div className="whitespace-pre-wrap text-sm leading-6">{message.content}</div>
                  {message.role === 'assistant' && message.citations.length > 0 && (
                    <div className="mt-4 space-y-2 border-t border-white/10 pt-3">
                      <p className="text-xs font-semibold text-slate-300">Sources</p>
                      {message.citations.map((citation) => (
                        <details key={`${message.id}-${citation.index}`} className="rounded-2xl bg-white/[0.04] p-3 text-xs">
                          <summary className="cursor-pointer text-cyan-200">
                            [{citation.index}] {citation.filename}, page {citation.page} · score {citation.score}
                          </summary>
                          <p className="mt-2 leading-5 text-slate-300">{citation.quote}</p>
                        </details>
                      ))}
                    </div>
                  )}
                  {message.role === 'assistant' && message.metadata?.model && (
                    <p className="mt-3 text-[11px] text-slate-400">
                      Model: {String(message.metadata.model)} · Privacy: {String(message.metadata.privacy ?? 'local')}
                    </p>
                  )}
                </div>
              </article>
            ))}
            {busy && <div className="text-sm text-slate-400">Working...</div>}
            <div ref={bottomRef} />
          </div>

          <div className="border-t border-white/10 p-4">
            {error && <div className="mb-3 rounded-2xl border border-rose-300/30 bg-rose-300/10 p-3 text-sm text-rose-100">{error}</div>}
            {notice && <div className="mb-3 rounded-2xl border border-emerald-300/30 bg-emerald-300/10 p-3 text-sm text-emerald-100">{notice}</div>}
            <div className="flex gap-3">
              <textarea
                value={question}
                onChange={(event) => setQuestion(event.currentTarget.value)}
                onKeyDown={(event) => {
                  if (event.key === 'Enter' && !event.shiftKey) {
                    event.preventDefault()
                    void ask()
                  }
                }}
                placeholder="Ask a drilling question in English..."
                className="min-h-[64px] flex-1 resize-none rounded-2xl border border-white/10 bg-slate-950 px-4 py-3 text-sm outline-none ring-cyan-400/30 placeholder:text-slate-500 focus:ring-4"
              />
              <button
                className="rounded-2xl bg-cyan-400 px-6 py-3 text-sm font-semibold text-slate-950 hover:bg-cyan-300 disabled:opacity-50"
                disabled={busy || !question.trim()}
                onClick={() => void ask()}
              >
                Ask
              </button>
            </div>
          </div>
        </main>

        <aside className="space-y-4">
          <section className="rounded-3xl border border-white/10 bg-white/[0.04] p-4">
            <h2 className="font-semibold">Deterministic tools</h2>
            <p className="mt-1 text-xs text-slate-400">Use engines for engineering numbers. The language model does not calculate.</p>
            <label className="mt-4 block text-xs text-slate-400">
              Engine
              <select
                value={engineKey}
                onChange={(event) => setEngineKey(event.currentTarget.value)}
                className="mt-1 w-full rounded-2xl border border-white/10 bg-slate-950 px-3 py-2 text-sm text-slate-100"
              >
                {engines.map((engine) => (
                  <option key={engine.key} value={engine.key}>{engine.key}</option>
                ))}
              </select>
            </label>
            {activeEngine && (
              <div className="mt-3 rounded-2xl border border-white/10 bg-slate-900/70 p-3 text-xs text-slate-300">
                <p className="font-medium text-slate-100">{activeEngine.name}</p>
                <p className="mt-1">{activeEngine.summary}</p>
                <p className="mt-2 text-slate-500">v{activeEngine.version} · {activeEngine.validation_status}</p>
              </div>
            )}
            <label className="mt-4 block text-xs text-slate-400">
              JSON input
              <textarea
                value={engineInput}
                onChange={(event) => setEngineInput(event.currentTarget.value)}
                spellCheck={false}
                className="mt-1 h-44 w-full resize-y rounded-2xl border border-white/10 bg-slate-950 p-3 font-mono text-xs text-slate-100 outline-none focus:ring-4 focus:ring-cyan-400/20"
              />
            </label>
            <button
              className="mt-3 w-full rounded-2xl bg-white px-4 py-2 text-sm font-semibold text-slate-950 hover:bg-slate-200 disabled:opacity-50"
              disabled={busy || !engineKey}
              onClick={() => void runEngine()}
            >
              Run deterministic engine
            </button>
            {engineOutput && (
              <pre className="mt-4 max-h-80 overflow-auto rounded-2xl border border-white/10 bg-black/40 p-3 text-xs text-slate-200">
                {JSON.stringify(engineOutput, null, 2)}
              </pre>
            )}
          </section>

          <section className="rounded-3xl border border-white/10 bg-white/[0.04] p-4">
            <h2 className="font-semibold">Professional guardrails</h2>
            <ul className="mt-3 space-y-2 text-sm text-slate-300">
              <li>• Citation required for every sourced answer.</li>
              <li>• Missing evidence returns a refusal, not a guess.</li>
              <li>• Cloud output is blocked unless explicitly enabled.</li>
              <li>• Engineering numbers come from deterministic engines.</li>
              <li>• All documents are stored locally by default.</li>
            </ul>
          </section>
        </aside>
      </div>
    </div>
  )
}
