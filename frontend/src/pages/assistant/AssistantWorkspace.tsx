import { Fragment, useEffect, useMemo, useRef, useState } from 'react'
import { API_BASE, api, ApiError } from '../../api/client'

type Health = { status: string; provider: string; model: string; cloud_enabled: boolean; document_count: number }
type DocumentRecord = { id: string; filename: string; size_bytes: number; page_count: number; chunk_count: number; created_at: string }
type Citation = { index: number; document_id: string; filename: string; page: number; chunk_id: string; quote: string; score: number }
type Message = { id: string; conversation_id: string; role: 'user' | 'assistant'; content: string; citations: Citation[]; metadata: Record<string, unknown>; created_at: string }
type Conversation = { id: string; title: string; message_count: number; updated_at: string }
type AskResponse = { conversation_id: string; message: Message }
type Engine = { key: string; name: string; version: string; summary?: string; validation_status?: string }
type StreamEvent = { type: 'status'; message: string } | ({ type: 'answer' } & AskResponse) | { type: 'error'; status: number; message: string }

const questions = [
  'What mud weight was used in the 12.25 inch section?',
  'Which day did stuck pipe occur, and what evidence supports it?',
  'Summarise the casing shoe test results with page citations.',
  'List conflicting values for flow rate or standpipe pressure.',
]
const errorText = (value: unknown) => value instanceof ApiError || value instanceof Error ? value.message : String(value)
const sizeLabel = (bytes: number) => bytes < 1024 * 1024 ? `${(bytes / 1024).toFixed(1)} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`

function CitedText({ message }: { message: Message }) {
  const parts = message.content.split(/(\[\d+\])/g)
  return <div className="whitespace-pre-wrap text-sm leading-6">{parts.map((part, index) => {
    const match = /^\[(\d+)\]$/.exec(part)
    if (!match) return <Fragment key={index}>{part}</Fragment>
    const citation = message.citations.find((item) => item.index === Number(match[1]))
    return citation ? <a key={index} href={`#citation-${message.id}-${citation.index}`} className="rounded bg-cyan-400/10 px-1 text-cyan-200 underline decoration-cyan-400/50" title={`${citation.filename}, page ${citation.page}`}>{part}</a> : <Fragment key={index}>{part}</Fragment>
  })}</div>
}

async function readStream(payload: object, onStatus: (text: string) => void): Promise<AskResponse> {
  const response = await fetch(`${API_BASE}/assistant/ask/stream`, {
    method: 'POST', headers: { 'Content-Type': 'application/json', Accept: 'application/x-ndjson' }, body: JSON.stringify(payload),
  })
  if (!response.ok || !response.body) throw new Error(`Assistant stream failed (HTTP ${response.status}).`)
  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  while (true) {
    const { value, done } = await reader.read()
    buffer += decoder.decode(value, { stream: !done })
    const lines = buffer.split('\n'); buffer = lines.pop() ?? ''
    for (const line of lines) {
      if (!line.trim()) continue
      const event = JSON.parse(line) as StreamEvent
      if (event.type === 'status') onStatus(event.message)
      if (event.type === 'error') throw new Error(event.message)
      if (event.type === 'answer') return { conversation_id: event.conversation_id, message: event.message }
    }
    if (done) break
  }
  throw new Error('The assistant stream ended before a validated answer was returned.')
}

export default function AssistantWorkspace() {
  const [health, setHealth] = useState<Health | null>(null)
  const [documents, setDocuments] = useState<DocumentRecord[]>([])
  const [conversations, setConversations] = useState<Conversation[]>([])
  const [messages, setMessages] = useState<Message[]>([])
  const [conversationId, setConversationId] = useState<string | null>(null)
  const [selected, setSelected] = useState<Set<string>>(new Set())
  const [question, setQuestion] = useState('')
  const [useCloud, setUseCloud] = useState(false)
  const [busy, setBusy] = useState(false)
  const [status, setStatus] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [engines, setEngines] = useState<Engine[]>([])
  const [engineKey, setEngineKey] = useState('')
  const [engineInput, setEngineInput] = useState('{\n  \n}')
  const [engineOutput, setEngineOutput] = useState<object | null>(null)
  const fileInput = useRef<HTMLInputElement>(null)
  const end = useRef<HTMLDivElement>(null)
  const documentIds = useMemo(() => [...selected], [selected])

  async function refresh() {
    try {
      const [h, d, c, e] = await Promise.all([
        api.get<Health>('/assistant/health'), api.get<DocumentRecord[]>('/assistant/documents'),
        api.get<Conversation[]>('/assistant/conversations'), api.get<Engine[]>('/assistant/engines'),
      ])
      setHealth(h); setDocuments(d); setConversations(c); setEngines(e)
      if (!engineKey && e.length) setEngineKey(e[0].key)
    } catch (cause) { setError(errorText(cause)) }
  }
  useEffect(() => { void refresh() }, [])
  useEffect(() => { end.current?.scrollIntoView({ behavior: 'smooth' }) }, [messages, status])

  async function upload(files: FileList | null) {
    if (!files?.length) return
    setBusy(true); setError(null)
    try {
      for (const file of Array.from(files)) {
        const form = new FormData(); form.append('file', file)
        const result = await api.upload<{ document: DocumentRecord; created: boolean }>('/assistant/documents', form, { timeoutMs: null })
        setNotice(result.created ? `Indexed ${result.document.filename}.` : `${result.document.filename} was already indexed.`)
      }
      await refresh()
    } catch (cause) { setError(errorText(cause)) } finally { setBusy(false); if (fileInput.current) fileInput.current.value = '' }
  }

  async function ask() {
    const text = question.trim(); if (!text || busy) return
    setQuestion(''); setBusy(true); setError(null); setStatus('Preparing the cited answer...')
    const local: Message = { id: `local-${Date.now()}`, conversation_id: conversationId ?? 'pending', role: 'user', content: text, citations: [], metadata: {}, created_at: new Date().toISOString() }
    setMessages((value) => [...value, local])
    try {
      const result = await readStream({ question: text, conversation_id: conversationId, document_ids: documentIds.length ? documentIds : null, use_cloud: useCloud }, setStatus)
      setConversationId(result.conversation_id); setMessages((value) => [...value, result.message]); await refresh()
    } catch (cause) { setError(errorText(cause)) } finally { setBusy(false); setStatus('') }
  }

  async function openConversation(id: string) {
    setError(null)
    try { setMessages(await api.get<Message[]>(`/assistant/conversations/${id}/messages`)); setConversationId(id) } catch (cause) { setError(errorText(cause)) }
  }
  async function removeDocument(id: string) {
    if (!confirm('Remove this document from the local library?')) return
    try { await api.delete(`/assistant/documents/${id}`); setSelected((old) => { const next = new Set(old); next.delete(id); return next }); await refresh() } catch (cause) { setError(errorText(cause)) }
  }
  async function removeConversation(id: string) {
    if (!confirm('Delete this conversation?')) return
    try { await api.delete(`/assistant/conversations/${id}`); if (conversationId === id) { setConversationId(null); setMessages([]) }; await refresh() } catch (cause) { setError(errorText(cause)) }
  }
  async function runEngine() {
    setBusy(true); setError(null); setEngineOutput(null)
    try { setEngineOutput(await api.post<object>(`/assistant/engines/${encodeURIComponent(engineKey)}/run`, { inputs: JSON.parse(engineInput) })) } catch (cause) { setError(errorText(cause)) } finally { setBusy(false) }
  }

  return <div className="min-h-screen bg-slate-950 text-slate-100">
    <header className="border-b border-white/10 bg-slate-950/95 px-6 py-4">
      <div className="mx-auto flex max-w-[1680px] items-center justify-between gap-4">
        <div className="flex items-center gap-3"><div className="grid h-10 w-10 place-items-center rounded-2xl bg-cyan-400 font-black text-slate-950">D</div><div><h1 className="text-xl font-semibold">DrillAI</h1><p className="text-xs text-slate-400">Cited drilling intelligence · deterministic engineering tools</p></div></div>
        <div className="flex gap-2 text-xs"><span className={`rounded-full border px-3 py-1 ${health ? 'border-emerald-400/40 text-emerald-200' : 'border-amber-400/40 text-amber-200'}`}>{health ? 'Local API ready' : 'Connecting'}</span><span className="rounded-full border border-white/10 px-3 py-1 text-slate-300">{health?.provider ?? 'provider'} · {health?.model ?? 'model'}</span></div>
      </div>
    </header>
    <div className="mx-auto grid max-w-[1680px] grid-cols-1 gap-4 p-4 xl:grid-cols-[320px_minmax(0,1fr)_360px]">
      <aside className="space-y-4">
        <section className="rounded-3xl border border-white/10 bg-white/[.04] p-4"><div className="flex items-start justify-between"><div><h2 className="font-semibold">Document library</h2><p className="text-xs text-slate-400">Stored and indexed locally in SQLite.</p></div><button disabled={busy} onClick={() => fileInput.current?.click()} className="rounded-xl bg-cyan-400 px-3 py-2 text-xs font-semibold text-slate-950 disabled:opacity-50">Add</button><input ref={fileInput} hidden multiple type="file" accept=".pdf,.docx,.txt,.md,.xlsx" onChange={(event) => void upload(event.currentTarget.files)} /></div>
          <p className="mt-3 rounded-xl border border-amber-300/20 bg-amber-300/5 p-2 text-[11px] text-amber-100">Scanned/image-only PDFs need OCR and are rejected in this version. Searchable PDFs work normally.</p>
          <div className="mt-3 max-h-[410px] space-y-2 overflow-auto">{!documents.length && <p className="rounded-2xl border border-dashed border-white/15 p-4 text-sm text-slate-400">Add an English drilling document to begin.</p>}{documents.map((doc) => <div key={doc.id} className="rounded-2xl border border-white/10 bg-slate-900/70 p-3"><label className="flex gap-2"><input className="accent-cyan-400" type="checkbox" checked={selected.has(doc.id)} onChange={(event) => setSelected((old) => { const next = new Set(old); event.currentTarget.checked ? next.add(doc.id) : next.delete(doc.id); return next })}/><span className="min-w-0 flex-1"><span className="block truncate text-sm font-medium">{doc.filename}</span><span className="text-[11px] text-slate-400">{doc.page_count} pages · {doc.chunk_count} chunks · {sizeLabel(doc.size_bytes)}</span></span></label><button className="mt-2 float-right text-[11px] text-rose-300" onClick={() => void removeDocument(doc.id)}>remove</button><div className="clear-both" /></div>)}</div>
        </section>
        <section className="rounded-3xl border border-white/10 bg-white/[.04] p-4"><div className="flex justify-between"><h2 className="font-semibold">Conversations</h2><button className="text-xs text-cyan-200" onClick={() => { setConversationId(null); setMessages([]) }}>New</button></div><div className="mt-3 max-h-64 space-y-2 overflow-auto">{conversations.map((item) => <div key={item.id} className={`rounded-xl border p-3 ${conversationId === item.id ? 'border-cyan-400/50 bg-cyan-400/10' : 'border-white/10'}`}><button className="block w-full truncate text-left text-sm" onClick={() => void openConversation(item.id)}>{item.title}</button><div className="mt-1 flex justify-between text-[11px] text-slate-400"><span>{item.message_count} messages</span><button className="text-rose-300" onClick={() => void removeConversation(item.id)}>delete</button></div></div>)}</div></section>
      </aside>
      <main className="flex min-h-[calc(100vh-112px)] flex-col rounded-3xl border border-white/10 bg-white/[.04]">
        <div className="border-b border-white/10 p-4"><div className="flex flex-wrap justify-between gap-3"><div><h2 className="text-lg font-semibold">Cited drilling Q&A</h2><p className="text-sm text-slate-400">Unsupported claims are refused. Source markers open the exact retrieved excerpt.</p></div><label className="flex max-w-xs gap-2 rounded-2xl border border-amber-300/30 bg-amber-300/10 p-3 text-xs text-amber-100"><input type="checkbox" checked={useCloud} onChange={(e) => setUseCloud(e.currentTarget.checked)} className="accent-amber-300"/><span>Use cloud for this question. Excerpts may leave this computer.</span></label></div><div className="mt-3 flex flex-wrap gap-2">{questions.map((item) => <button key={item} onClick={() => setQuestion(item)} className="rounded-full border border-white/10 px-3 py-1 text-xs text-slate-300">{item}</button>)}</div></div>
        <div className="flex-1 space-y-4 overflow-auto p-4">{!messages.length && <div className="grid h-full place-items-center text-center"><div className="max-w-lg rounded-3xl border border-white/10 bg-slate-900/60 p-8"><h3 className="text-xl font-semibold">Ask from your drilling documents</h3><p className="mt-2 text-sm text-slate-400">Upload reports, programmes, procedures, standards or handbooks, then ask in English.</p></div></div>}{messages.map((message) => <article key={message.id} className={`flex ${message.role === 'user' ? 'justify-end' : 'justify-start'}`}><div className={`max-w-[85%] rounded-3xl p-4 ${message.role === 'user' ? 'bg-cyan-400 text-slate-950' : 'bg-slate-900 ring-1 ring-white/10'}`}>{message.role === 'assistant' ? <CitedText message={message}/> : <div className="whitespace-pre-wrap text-sm leading-6">{message.content}</div>}{message.citations.length > 0 && <div className="mt-4 space-y-2 border-t border-white/10 pt-3"><p className="text-xs font-semibold text-slate-300">Sources</p>{message.citations.map((citation) => <details id={`citation-${message.id}-${citation.index}`} key={citation.index} className="scroll-mt-8 rounded-xl bg-white/[.04] p-3 text-xs"><summary className="cursor-pointer text-cyan-200">[{citation.index}] {citation.filename}, page {citation.page}</summary><p className="mt-2 leading-5 text-slate-300">{citation.quote}</p></details>)}</div>}{message.role === 'assistant' && message.metadata.model && <p className="mt-3 text-[11px] text-slate-500">Model: {String(message.metadata.model)} · Privacy: {String(message.metadata.privacy ?? 'local')}</p>}</div></article>)}{busy && <p className="animate-pulse text-sm text-cyan-200">{status || 'Working...'}</p>}<div ref={end}/></div>
        <div className="border-t border-white/10 p-4">{error && <p className="mb-3 rounded-xl border border-rose-300/30 bg-rose-300/10 p-3 text-sm text-rose-100">{error}</p>}{notice && <p className="mb-3 rounded-xl border border-emerald-300/30 bg-emerald-300/10 p-3 text-sm text-emerald-100">{notice}</p>}<div className="flex gap-3"><textarea value={question} onChange={(e) => setQuestion(e.currentTarget.value)} onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); void ask() } }} placeholder="Ask a drilling question in English..." className="min-h-16 flex-1 resize-none rounded-2xl border border-white/10 bg-slate-950 px-4 py-3 text-sm outline-none focus:ring-4 focus:ring-cyan-400/20"/><button disabled={busy || !question.trim()} onClick={() => void ask()} className="rounded-2xl bg-cyan-400 px-6 font-semibold text-slate-950 disabled:opacity-50">Ask</button></div></div>
      </main>
      <aside className="space-y-4"><section className="rounded-3xl border border-white/10 bg-white/[.04] p-4"><h2 className="font-semibold">Deterministic tools</h2><p className="mt-1 text-xs text-slate-400">Engineering numbers are calculated here, never by the LLM.</p><select value={engineKey} onChange={(e) => setEngineKey(e.currentTarget.value)} className="mt-4 w-full rounded-xl border border-white/10 bg-slate-950 p-2 text-sm">{engines.map((engine) => <option key={engine.key} value={engine.key}>{engine.key}</option>)}</select><textarea value={engineInput} onChange={(e) => setEngineInput(e.currentTarget.value)} spellCheck={false} className="mt-3 h-44 w-full rounded-xl border border-white/10 bg-slate-950 p-3 font-mono text-xs"/><button disabled={busy || !engineKey} onClick={() => void runEngine()} className="mt-3 w-full rounded-xl bg-white px-4 py-2 text-sm font-semibold text-slate-950 disabled:opacity-50">Run deterministic engine</button>{engineOutput && <pre className="mt-3 max-h-80 overflow-auto rounded-xl bg-black/40 p-3 text-xs">{JSON.stringify(engineOutput, null, 2)}</pre>}</section><section className="rounded-3xl border border-white/10 bg-white/[.04] p-4"><h2 className="font-semibold">Safety boundary</h2><ul className="mt-3 space-y-2 text-sm text-slate-300"><li>• Citations required for sourced answers.</li><li>• Missing evidence returns a refusal.</li><li>• Cloud requires configuration and per-question consent.</li><li>• Documents remain local by default.</li></ul></section></aside>
    </div>
  </div>
}
