import { useState } from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import { drillingApi, type ArchitectureRecord, type CirculationSourceRecord } from '../../api/endpoints'
import { Button, Field } from '../../components/common'
import { useI18n } from '../../i18n'

const css = 'w-full rounded border border-graphite-300 bg-white px-2 py-1.5 text-sm dark:border-graphite-700 dark:bg-graphite-950'
const obj = (x: unknown): Record<string, unknown> => x && typeof x === 'object' && !Array.isArray(x) ? x as Record<string, unknown> : {}
const array = (x: unknown): Record<string, unknown>[] => Array.isArray(x) ? x.map(obj) : []
const text = (x: unknown) => x == null ? '' : String(x)
const num = (s: string) => { if (!s.trim() || !Number.isFinite(Number(s))) throw new Error('Enter explicit finite node depths and declared areas.'); return Number(s) }
type Node = { node_id: string; kind: string; md: string; basis: string }
type Edge = { edge_id: string; from_node: string; to_node: string; kind: string; geometry_id: string; area: string; basis: string }
const newNode = (): Node => ({ node_id: '', kind: 'junction', md: '', basis: '' })
const newEdge = (): Edge => ({ edge_id: '', from_node: '', to_node: '', kind: 'internal', geometry_id: '', area: '', basis: '' })

export default function FlowTopologyEditor({ wellId, wellbore, items, architectures, refresh }: { wellId: string; wellbore: string; items: CirculationSourceRecord[]; architectures: ArchitectureRecord[]; refresh: () => void }) {
  const { locale } = useI18n(); const tr = (en: string, fa: string) => locale === 'fa' ? fa : en
  const bhas = items.filter(x => x.artifact.kind === 'bha_assembly'); const graphs = items.filter(x => x.artifact.kind === 'flow_topology')
  const [editing, setEditing] = useState(''); const [rebind, setRebind] = useState(false); const [title, setTitle] = useState(''); const [archId, setArchId] = useState(''); const [bhaId, setBhaId] = useState(''); const [basis, setBasis] = useState(''); const [reason, setReason] = useState('')
  const [nodes, setNodes] = useState<Node[]>([]); const [edges, setEdges] = useState<Edge[]>([]); const [node, setNode] = useState<Node>(newNode); const [edge, setEdge] = useState<Edge>(newEdge); const [error, setError] = useState('')
  const history = useQuery({ queryKey: ['circulation-source-history', editing], queryFn: ({ signal }) => drillingApi.circulationSourceHistory(editing, signal), enabled: Boolean(editing) })
  const currentArch = architectures.find(a => a.artifact.id === archId); const currentBha = bhas.find(a => a.artifact.id === bhaId)
  const save = useMutation({ mutationFn: () => {
    if (!currentArch || currentArch.changed_sources.length || !currentBha || currentBha.changed_sources?.length) throw new Error('Choose a current physical architecture and BHA.')
    const topology = { architecture: { artifact_id: currentArch.artifact.id, revision_id: currentArch.version.id }, bha: { artifact_id: currentBha.artifact.id, revision_id: currentBha.version.id }, basis,
      nodes: nodes.map(n => ({ node_id: n.node_id, kind: n.kind, md_si: num(n.md), basis: n.basis })), edges: edges.map(e => ({ edge_id: e.edge_id, from_node: e.from_node, to_node: e.to_node, kind: e.kind, geometry_id: e.geometry_id, basis: e.basis, area_si: e.kind === 'internal' || e.kind === 'annulus' ? null : num(e.area) })) }
    if (editing && !rebind) throw new Error('Confirm explicit rebinding to the current BHA and architecture revisions.')
    if (editing) { const current = graphs.find(x => x.artifact.id === editing); if (!current) throw new Error('Topology not available.'); return drillingApi.reviseCirculationSource(editing, { expected_current_version: current.version.version, change_reason: reason, topology }) }
    return drillingApi.createCirculationSource(wellId, { title, wellbore_id: wellbore, kind: 'flow_topology', topology })
  }, onSuccess: () => { setEditing(''); setTitle(''); setNodes([]); setEdges([]); setReason(''); setError(''); refresh() }, onError: e => setError(e instanceof Error ? e.message : String(e)) })
  function load(item: CirculationSourceRecord) {
    const t = obj(item.version.payload.topology); setRebind(false); setEditing(item.artifact.id); setTitle(item.artifact.title); setArchId(text(obj(t.architecture).artifact_id)); setBhaId(text(obj(t.bha).artifact_id)); setBasis(text(t.basis)); setReason('')
    setNodes(array(t.nodes).map(n => ({ node_id: text(n.node_id), kind: text(n.kind), md: text(n.md_si), basis: text(n.basis) })))
    setEdges(array(t.edges).map(e => ({ edge_id: text(e.edge_id), from_node: text(e.from_node), to_node: text(e.to_node), kind: text(e.kind), geometry_id: text(e.geometry_id), area: text(e.area_si), basis: text(e.basis) })))
  }
  const textField = (label: string, value: string, set: (v: string) => void) => <Field label={label}><input className={css} value={value} onChange={e => set(e.target.value)} /></Field>
  const snapshots = array(currentBha?.version.payload.component_snapshots)
  return <section className="my-4 space-y-3 rounded border p-3" aria-label={tr('Declared flow topology editor', 'ویرایشگر توپولوژی جریان اظهاری')}>
    <h3 className="font-semibold">{tr('Explicit flow topology — bounded draft', 'توپولوژی صریح جریان — پیش‌نویس محدود')}</h3>
    <p className="text-xs">{tr('Declare every node and edge; nothing is connected automatically. Straight tubular internal edges and explicit tool-passage edges follow components top-to-bottom; annular edges follow exact physical annulus segments bottom-to-top. Nozzle and connection areas are user declarations. The graph checks structure, not tool internals, port validity, flow distribution, pressure loss or approval.', 'هر گره و یال را اظهاری ثبت کنید؛ هیچ ارتباطی خودکار ایجاد نمی‌شود. یال داخلی از بالای هر جزء BHA به پایین و یال حلقوی در بخش دقیق هندسی از پایین به بالا است. سطح نازل و اتصال اظهاری است. نمودار ساختار را بررسی می‌کند نه داخل ابزار، اعتبار پورت، توزیع جریان، افت فشار یا تصویب.')}</p>
    {editing && <p>{tr('Revising', 'در حال بازنگری')}: {title} <Button onClick={() => { setEditing(''); setTitle(''); setNodes([]); setEdges([]); setReason('') }}>{tr('New topology', 'توپولوژی جدید')}</Button></p>}
    <div className="grid gap-2 md:grid-cols-3">
      {!editing && textField(tr('Topology title', 'عنوان توپولوژی'), title, setTitle)}
      <Field label={tr('Physical architecture', 'ساختار فیزیکی')}><select className={css} value={archId} onChange={e => setArchId(e.target.value)}><option value="">{tr('Select', 'انتخاب')}</option>{architectures.filter(x => x.version.payload.physical_inputs).map(x => <option key={x.artifact.id} value={x.artifact.id} disabled={x.changed_sources.length > 0}>{x.artifact.title} · v{x.version.version}</option>)}</select></Field>
      <Field label={tr('Exact BHA revision', 'نسخه دقیق BHA')}><select className={css} value={bhaId} onChange={e => setBhaId(e.target.value)}><option value="">{tr('Select', 'انتخاب')}</option>{bhas.map(x => <option key={x.artifact.id} value={x.artifact.id} disabled={Boolean(x.changed_sources?.length)}>{x.artifact.title} · v{x.version.version}</option>)}</select></Field>
      {textField(tr('Topology basis', 'مبنای توپولوژی'), basis, setBasis)}{editing && textField(tr('Topology revision reason', 'دلیل بازنگری توپولوژی'), reason, setReason)}
    </div>
    {snapshots.length > 0 && <p className="text-xs">{tr('BHA component IDs', 'شناسه اجزای BHA')}: {snapshots.map(s => text(obj(s.instance).component_id)).join(', ')}</p>}
    <fieldset className="space-y-2 rounded border p-2"><legend>{tr('Add pressure node', 'افزودن گره فشار')}</legend><div className="grid gap-2 md:grid-cols-4">
      {textField(tr('Node ID', 'شناسه گره'), node.node_id, v => setNode({ ...node, node_id: v }))}<Field label={tr('Node kind', 'نوع گره')}><select className={css} value={node.kind} onChange={e => setNode({ ...node, kind: e.target.value })}>{['pump_discharge', 'return', 'junction', 'tool_port', 'bit_plenum'].map(x => <option key={x}>{x}</option>)}</select></Field>{textField(tr('Node MD (m)', 'عمق گره MD (m)'), node.md, v => setNode({ ...node, md: v }))}{textField(tr('Node basis', 'مبنای گره'), node.basis, v => setNode({ ...node, basis: v }))}</div>
      <Button onClick={() => { setNodes([...nodes, node]); setNode(newNode()) }}>{tr('Add node', 'افزودن گره')}</Button><ul>{nodes.map((n, i) => <li key={i} dir="ltr">{n.node_id} · {n.kind} · MD {n.md} m <Button onClick={() => setNodes(nodes.filter((_, j) => j !== i))}>{tr('Remove', 'حذف')}</Button></li>)}</ul></fieldset>
    <fieldset className="space-y-2 rounded border p-2"><legend>{tr('Add directed passage', 'افزودن مسیر جهت‌دار')}</legend><div className="grid gap-2 md:grid-cols-3">
      {textField(tr('Edge ID', 'شناسه یال'), edge.edge_id, v => setEdge({ ...edge, edge_id: v }))}
      <Field label={tr('From node', 'از گره')}><select className={css} value={edge.from_node} onChange={e => setEdge({ ...edge, from_node: e.target.value })}><option value="">{tr('Select', 'انتخاب')}</option>{nodes.map((n, i) => <option key={i} value={n.node_id}>{n.node_id}</option>)}</select></Field>
      <Field label={tr('To node', 'به گره')}><select className={css} value={edge.to_node} onChange={e => setEdge({ ...edge, to_node: e.target.value })}><option value="">{tr('Select', 'انتخاب')}</option>{nodes.map((n, i) => <option key={i} value={n.node_id}>{n.node_id}</option>)}</select></Field>
      <Field label={tr('Passage kind', 'نوع مسیر')}><select className={css} value={edge.kind} onChange={e => setEdge({ ...edge, kind: e.target.value, area: '' })}>{['internal', 'tool_passage', 'annulus', 'nozzle', 'declared_connection'].map(x => <option key={x}>{x}</option>)}</select></Field>
      {textField(tr('Component or annulus ID', 'شناسه جزء یا حلقوی'), edge.geometry_id, v => setEdge({ ...edge, geometry_id: v }))}{(edge.kind === 'nozzle' || edge.kind === 'declared_connection' || edge.kind === 'tool_passage') && textField(tr('Declared area (m²)', 'سطح اظهاری (m²)'), edge.area, v => setEdge({ ...edge, area: v }))}{textField(tr('Passage basis', 'مبنای مسیر'), edge.basis, v => setEdge({ ...edge, basis: v }))}</div>
      <Button onClick={() => { setEdges([...edges, edge]); setEdge(newEdge()) }}>{tr('Add passage', 'افزودن مسیر')}</Button><ol>{edges.map((e, i) => <li key={i} dir="ltr">{e.edge_id}: {e.from_node} → {e.to_node} · {e.kind} · {e.geometry_id} {e.area && `· ${e.area} m²`} <Button onClick={() => setEdges(edges.filter((_, j) => j !== i))}>{tr('Remove', 'حذف')}</Button></li>)}</ol></fieldset>
    {nodes.length > 0 && nodes.length <= 60 && <div className="overflow-auto"><p className="text-xs">{tr('Directed draft graph; layout is illustrative, not a physical well schematic.', 'نمودار جهت‌دار پیش‌نویس؛ چیدمان نمایشی است، نه نقشه فیزیکی چاه.')}</p><svg role="img" aria-label={tr('Declared directed flow graph', 'نمودار جریان جهت‌دار اظهاری')} viewBox={`0 0 600 ${Math.max(100, Math.ceil(nodes.length / 3) * 100)}`} className="min-w-96 w-full border"><defs><marker id="flow-arrow" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto"><path d="M0,0 L0,6 L6,3 z" fill="currentColor" /></marker></defs>{edges.map((e, i) => { const a = nodes.findIndex(n => n.node_id === e.from_node); const b = nodes.findIndex(n => n.node_id === e.to_node); if (a < 0 || b < 0) return null; return <line key={i} x1={100 + (a % 3) * 200} y1={40 + Math.floor(a / 3) * 100} x2={100 + (b % 3) * 200} y2={40 + Math.floor(b / 3) * 100} stroke="currentColor" markerEnd="url(#flow-arrow)" /> })}{nodes.map((n, i) => <g key={i}><circle cx={100 + (i % 3) * 200} cy={40 + Math.floor(i / 3) * 100} r="9" fill="#2563eb" /><text x={112 + (i % 3) * 200} y={44 + Math.floor(i / 3) * 100} fontSize="11" fill="currentColor">{n.node_id}</text></g>)}</svg></div>}
    {editing && <label className="block text-xs"><input type="checkbox" checked={rebind} onChange={e => setRebind(e.target.checked)} /> {tr('Explicitly rebind to the selected current BHA and architecture revisions; review all passages.', 'اتصال مجدد صریح به نسخه جاری BHA و ساختار انتخاب‌شده؛ همه مسیرها را بازبینی کنید.')}</label>}
    <Button disabled={save.isPending} onClick={() => save.mutate()}>{editing ? tr('Validate and save topology revision', 'اعتبارسنجی و ذخیره نسخه توپولوژی') : tr('Validate and save topology', 'اعتبارسنجی و ذخیره توپولوژی')}</Button>
    {error && <p role="alert">{error}</p>}
    {history.data && editing && <ul>{history.data.items.map(x => <li key={x.version.id} dir="ltr">v{x.version.version} · {x.version.id} · {x.version.content_hash}</li>)}</ul>}
    {graphs.map(g => <article key={g.artifact.id} className="rounded border p-2"><h4>{g.artifact.title} · v{g.version.version}</h4><p role={g.changed_sources?.length ? 'alert' : 'status'}>{g.changed_sources?.length ? `${tr('Changed sources', 'منابع تغییرکرده')}: ${g.changed_sources.join(', ')}` : tr('Sources current; graph is declared and not verified.', 'منابع جاری؛ نمودار اظهاری و تأییدنشده است.')}</p><ol>{array(obj(g.version.payload.topology).edges).map(e => <li key={text(e.edge_id)} dir="ltr">{text(e.from_node)} → {text(e.to_node)} · {text(e.kind)} · {text(e.geometry_id)}</li>)}</ol><Button onClick={() => load(g)}>{tr('Revise topology', 'بازنگری توپولوژی')}</Button></article>)}
  </section>
}
