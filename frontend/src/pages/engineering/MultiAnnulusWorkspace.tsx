import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { drillingApi, type ArchitectureRecord } from '../../api/endpoints'
import { Button, Card, ErrorState, Field } from '../../components/common'
import { useI18n } from '../../i18n'

type Row = { component_id: string; string_id: string; kind: string; name: string; status: string; from_depth_si: string; to_depth_si: string; od_si: string; id_si: string; diameter_basis: string; source_reference: string; source_revision: string; grade: string; connection: string; linear_mass_si: string; section: string }
type Stage = { stage_id: string; annulus_id: string; from_depth_si: string; to_depth_si: string; excess_percent: string; basis: string; spacer_volume_si: string; displacement_volume_si: string }
type Segment = { annulus_id: string; from_depth_si: number; to_depth_si: number; inner_od_si: number; outer_bore_si: number; capacity_si: number; volume_si: number }
type Total = { annulus_id: string; volume_si: number }
const control = 'w-full rounded border border-graphite-300 bg-white p-1 text-sm dark:border-graphite-700 dark:bg-graphite-900'
const blank = (): Row => ({ component_id: '', string_id: '', kind: 'hole', name: '', status: 'planned', from_depth_si: '', to_depth_si: '', od_si: '', id_si: '', diameter_basis: 'nominal', source_reference: '', source_revision: '', grade: '', connection: '', linear_mass_si: '', section: '' })
const blankStage = (): Stage => ({ stage_id: '', annulus_id: '', from_depth_si: '', to_depth_si: '', excess_percent: '', basis: '', spacer_volume_si: '', displacement_volume_si: '' })
const kinds = ['hole', 'casing', 'liner', 'tieback', 'riser', 'drillpipe', 'hwdp', 'drillcollar', 'tubing', 'bha']
const fmt = (n: number) => n.toPrecision(6)
const val = (value: unknown) => value == null ? '' : String(value)

function fromRecord(record: ArchitectureRecord): Row[] {
  const components = record.version.payload.physical_inputs?.components
  if (!Array.isArray(components)) return [blank()]
  return components.map((item: Record<string, unknown>, index: number) => ({
    component_id: val(item.component_id), string_id: val(item.string_id), kind: val(item.kind), name: val(item.name), status: val(item.status),
    from_depth_si: val(item.from_depth_si), to_depth_si: val(item.to_depth_si), od_si: val(item.od_si), id_si: val(item.id_si),
    diameter_basis: val(item.diameter_basis), source_reference: val(item.source_reference), source_revision: val(item.source_revision),
    grade: val(item.grade), connection: val(item.connection), linear_mass_si: val(item.linear_mass_si),
    section: record.version.payload.section_links.find((link) => link.element_index === index)?.section_id ?? '',
  }))
}

function stagesFromRecord(record: ArchitectureRecord): Stage[] {
  const stages = record.version.payload.physical_inputs?.cement_stages
  if (!Array.isArray(stages)) return []
  return stages.map((item: Record<string, unknown>) => ({ stage_id: val(item.stage_id), annulus_id: val(item.annulus_id), from_depth_si: val(item.from_depth_si),
    to_depth_si: val(item.to_depth_si), excess_percent: val(Number(item.excess_fraction) * 100), basis: val(item.basis),
    spacer_volume_si: val(item.spacer_volume_si), displacement_volume_si: val(item.displacement_volume_si) }))
}

/** Saved declared geometry is visualized, not an operational well schematic. */
function Schematic({ record, tr }: { record: ArchitectureRecord; tr: (en: string, fa: string) => string }) {
  const rows = fromRecord(record).map((r) => ({ ...r, top: Number(r.from_depth_si), bottom: Number(r.to_depth_si), diameter: Number(r.od_si) }))
  const maxDepth = Math.max(...rows.map((r) => r.bottom), 1)
  const maxDiameter = Math.max(...rows.map((r) => r.diameter), 0.001)
  return <div className="flex flex-wrap gap-4"><svg viewBox="0 0 240 430" className="h-96 w-56 border" role="img" aria-label={tr('Saved physical architecture by measured depth', 'ساختار فیزیکی ذخیره‌شده بر اساس عمق اندازه‌گیری‌شده')}>
    <line x1="120" y1="10" x2="120" y2="410" stroke="currentColor" strokeDasharray="3 3" />
    {[...rows].sort((a, b) => b.diameter - a.diameter).map((r) => {
      const width = 190 * r.diameter / maxDiameter
      return <rect key={r.component_id} x={120 - width / 2} y={10 + 400 * r.top / maxDepth} width={width} height={400 * (r.bottom - r.top) / maxDepth} fill={r.kind === 'hole' ? '#2563eb' : '#d97706'} fillOpacity="0.2" stroke={r.kind === 'hole' ? '#1d4ed8' : '#b45309'}><title>{`${r.component_id} / ${r.string_id}: ${r.top}–${r.bottom} m, OD ${r.od_si} m, ID ${r.id_si || '—'} m`}</title></rect>
    })}<text x="4" y="13" fontSize="9">0 m</text><text x="4" y="425" fontSize="9">{maxDepth} m MD</text>
  </svg><ol className="list-decimal ps-5 text-xs">{rows.map((r) => <li key={r.component_id}><bdi>{r.component_id} · {r.string_id} · {r.kind} · {r.top}–{r.bottom} m · OD {r.od_si} m · ID {r.id_si || '—'} m · {r.status}</bdi></li>)}</ol></div>
}

export default function MultiAnnulusWorkspace({ wellId, wellbore }: { wellId: string; wellbore: string }) {
  const { locale } = useI18n()
  const tr = (en: string, fa: string) => locale === 'fa' ? fa : en
  const queryClient = useQueryClient()
  const records = useQuery({ queryKey: ['well-architectures', wellId, wellbore], queryFn: ({ signal }) => drillingApi.listArchitectures(wellId, wellbore, signal) })
  const sections = useQuery({ queryKey: ['circulation-sections', wellbore], queryFn: ({ signal }) => drillingApi.listSections(wellbore, signal) })
  const [id, setId] = useState('')
  const [revisionId, setRevisionId] = useState('')
  const [title, setTitle] = useState('')
  const [reason, setReason] = useState('')
  const [rows, setRows] = useState<Row[]>([blank()])
  const [stages, setStages] = useState<Stage[]>([])
  const [complete, setComplete] = useState(false)
  const [dirty, setDirty] = useState(false)
  const [error, setError] = useState('')
  const current = records.data?.items.find((r) => r.artifact.id === id && r.version.payload.physical_inputs)
  const revisions = useQuery({ queryKey: ['architecture-revisions', id], queryFn: ({ signal }) => drillingApi.architectureRevisions(id, signal), enabled: Boolean(id) })
  const shown = revisionId ? revisions.data?.items.find((r) => r.version.id === revisionId) : current
  const save = useMutation({
    mutationFn: (body: unknown) => current ? drillingApi.reviseArchitecture(id, body) : drillingApi.createArchitecture(wellId, body),
    onSuccess: (record) => { setId(record.artifact.id); setRevisionId(''); setRows(fromRecord(record)); setStages(stagesFromRecord(record)); setReason(''); setDirty(false); setError(''); void queryClient.invalidateQueries({ queryKey: ['well-architectures', wellId, wellbore] }); void queryClient.invalidateQueries({ queryKey: ['architecture-revisions', record.artifact.id] }) },
  })
  const calculate = useMutation({ mutationFn: () => drillingApi.calculateArchitecture(id, current!.version.id), onSuccess: () => { void queryClient.invalidateQueries({ queryKey: ['well-architectures', wellId, wellbore] }); void queryClient.invalidateQueries({ queryKey: ['architecture-revisions', id] }) } })
  function setRow(i: number, updates: Partial<Row>) { setDirty(true); setError(''); calculate.reset(); setRows((all) => all.map((r, j) => i === j ? { ...r, ...updates } : r)) }
  function load(record?: ArchitectureRecord) {
    if (dirty && !window.confirm(tr('Discard unsaved physical geometry?', 'هندسه فیزیکی ذخیره‌نشده کنار گذاشته شود؟'))) return
    calculate.reset(); save.reset(); setRevisionId(''); setId(record?.artifact.id ?? ''); setRows(record ? fromRecord(record) : [blank()]); setStages(record ? stagesFromRecord(record) : []); setTitle(''); setReason(''); setComplete(Boolean(record)); setDirty(false); setError('')
  }
  function submit() {
    try {
      if (!complete) throw new Error(tr('Declare the component list complete before saving.', 'پیش از ذخیره، کامل بودن فهرست اجزا را اظهار کنید.'))
      if (!current && !title.trim()) throw new Error(tr('A title is required.', 'عنوان الزامی است.'))
      if (current && !reason.trim()) throw new Error(tr('A revision reason is required.', 'دلیل نسخه جدید الزامی است.'))
      const number = (s: string) => { if (!s.trim() || !Number.isFinite(Number(s))) throw new Error(tr('Enter all required dimensions.', 'همه ابعاد الزامی را وارد کنید.')); return Number(s) }
      const components = rows.map((r) => ({ component_id: r.component_id.trim(), string_id: r.string_id.trim(), kind: r.kind, name: r.name.trim(), status: r.status,
        from_depth_si: number(r.from_depth_si), to_depth_si: number(r.to_depth_si), od_si: number(r.od_si), ...(r.kind === 'hole' ? {} : { id_si: number(r.id_si) }),
        diameter_basis: r.diameter_basis, ...(r.source_reference.trim() ? { source_reference: r.source_reference.trim() } : {}),
        ...(r.source_revision.trim() ? { source_revision: r.source_revision.trim() } : {}), ...(r.grade.trim() ? { grade: r.grade.trim() } : {}),
        ...(r.connection.trim() ? { connection: r.connection.trim() } : {}), ...(r.linear_mass_si.trim() ? { linear_mass_si: number(r.linear_mass_si) } : {}) }))
      const section_links = rows.flatMap((r, element_index) => r.section && (r.kind === 'hole' || r.kind === 'casing' || r.kind === 'liner') ? [{ element_index, section_id: r.section, kind: r.kind === 'hole' ? 'hole' : 'casing' }] : [])
      const cement_stages = stages.map((stage) => ({ stage_id: stage.stage_id.trim(), annulus_id: stage.annulus_id.trim(),
        from_depth_si: number(stage.from_depth_si), to_depth_si: number(stage.to_depth_si), excess_fraction: number(stage.excess_percent) / 100,
        basis: stage.basis.trim(), ...(stage.spacer_volume_si.trim() ? { spacer_volume_si: number(stage.spacer_volume_si) } : {}),
        ...(stage.displacement_volume_si.trim() ? { displacement_volume_si: number(stage.displacement_volume_si) } : {}) }))
      const physical_inputs = { components, cement_stages, geometry_complete_declared: true }
      save.mutate(current ? { physical_inputs, section_links, expected_current_version: current.version.version, change_reason: reason.trim() } : { physical_inputs, section_links, wellbore_id: wellbore, title: title.trim() })
    } catch (e) { setError(e instanceof Error ? e.message : String(e)) }
  }
  const run = shown?.runs.find((r) => r.engine_key === 'wellbore.multi_annulus_capacity')
  const outputs = run?.outputs as Record<string, unknown> | undefined
  const segments = (Array.isArray(outputs?.annulus_segments) ? outputs.annulus_segments : []) as Segment[]
  const totals = (Array.isArray(outputs?.annulus_totals) ? outputs.annulus_totals : []) as Total[]
  return <Card title={tr('Physical strings and independent annuli', 'رشته‌های فیزیکی و فضاهای حلقوی مستقل')} subtitle={tr('Revisioned declared concentric geometry; not a field-verified schematic or cement design.', 'هندسه هم‌مرکز اظهاری نسخه‌بندی‌شده؛ نه نقشه تأییدشده میدانی یا طراحی سیمان.')}>
    <p role="note" className="text-xs">{tr('Enter every relevant component. Nominal hole size is not a caliper measurement. Geometric annuli do not establish connectivity, cement placement or fitness for operation.', 'همه اجزای مربوط را وارد کنید. اندازه اسمی چاه اندازه‌گیری کالیپر نیست. فضای حلقوی هندسی اتصال جریان، جای‌گذاری سیمان یا صلاحیت عملیات را اثبات نمی‌کند.')}</p>
    {records.isError && <ErrorState error={records.error} />}{sections.isError && <ErrorState error={sections.error} />}
    <Field label={tr('Physical architecture', 'ساختار فیزیکی')}><select className={control} value={id} onChange={(e) => load(records.data?.items.find((r) => r.artifact.id === e.target.value))}><option value="">{tr('New physical draft', 'پیش‌نویس فیزیکی جدید')}</option>{records.data?.items.filter((r) => r.version.payload.physical_inputs).map((r) => <option key={r.artifact.id} value={r.artifact.id}>{r.artifact.title} · v{r.version.version}</option>)}</select></Field>
    {!current && <Field label={tr('Physical draft title', 'عنوان پیش‌نویس فیزیکی')}><input className={control} value={title} onChange={(e) => setTitle(e.target.value)} /></Field>}
    {current && <><p dir="ltr">v{current.version.version} · {current.version.id} · SHA256 {current.version.content_hash}</p>
      {current.changed_sources.length > 0 && <div role="alert">{tr('Linked master geometry is stale; refresh values and save a new revision.', 'هندسه داده اصلی کهنه است؛ مقادیر را به‌روز و نسخه جدید ذخیره کنید.')} {current.changed_sources.map((x) => <p key={`${x.section_id}-${x.element_index}`}><bdi>{x.section_id} · {x.reason} {x.fields.map((f) => `${f.field}: ${f.before} → ${f.after}`).join('; ')}</bdi></p>)}</div>}
      <Field label={tr('Physical revision history', 'تاریخچه نسخه فیزیکی')}><select className={control} value={revisionId} onChange={(e) => setRevisionId(e.target.value)}><option value="">{tr('Current revision', 'نسخه جاری')}</option>{revisions.data?.items.filter((r) => r.version.id !== current.version.id).map((r) => <option key={r.version.id} value={r.version.id}>v{r.version.version} · {r.version.id}</option>)}</select></Field>
      <Field label={tr('Physical revision reason', 'دلیل نسخه فیزیکی')}><input className={control} value={reason} onChange={(e) => setReason(e.target.value)} /></Field></>}
    <div className="space-y-3">{rows.map((r, i) => <fieldset className="grid gap-2 rounded border p-2 sm:grid-cols-4" key={i}><legend>{tr('Physical component', 'جزء فیزیکی')} {i + 1}</legend>
      {([['component_id', 'Component ID', 'شناسه جزء'], ['string_id', 'String ID', 'شناسه رشته'], ['name', 'Component name', 'نام جزء']] as const).map(([key, en, fa]) => <Field key={key} label={`${tr(en, fa)} ${i + 1}`}><input className={control} value={r[key]} onChange={(e) => setRow(i, { [key]: e.target.value })} /></Field>)}
      <Field label={`${tr('Component type', 'نوع جزء')} ${i + 1}`}><select className={control} value={r.kind} onChange={(e) => setRow(i, { kind: e.target.value, section: '' })}>{kinds.map((k) => <option key={k}>{k}</option>)}</select></Field>
      <Field label={`${tr('Component status', 'وضعیت جزء')} ${i + 1}`}><select className={control} value={r.status} onChange={(e) => setRow(i, { status: e.target.value })}><option value="planned">{tr('Planned', 'برنامه‌ای')}</option><option value="installed">{tr('Installed', 'نصب‌شده')}</option><option value="observed">{tr('Observed', 'مشاهده‌شده')}</option></select></Field>
      {([['from_depth_si', 'Physical top MD (m)', 'عمق بالایی فیزیکی MD (m)'], ['to_depth_si', 'Physical bottom MD (m)', 'عمق پایینی فیزیکی MD (m)'], ['od_si', 'Physical OD / hole diameter (m)', 'قطر بیرونی / چاه (m)'], ['id_si', 'Physical ID (m)', 'قطر داخلی فیزیکی (m)']] as const).map(([key, en, fa]) => <Field key={key} label={`${tr(en, fa)} ${i + 1}`}><input type="number" step="any" disabled={key === 'id_si' && r.kind === 'hole'} className={control} value={r[key]} onChange={(e) => setRow(i, { [key]: e.target.value })} /></Field>)}
      <Field label={`${tr('Diameter basis', 'مبنای قطر')} ${i + 1}`}><select className={control} value={r.diameter_basis} onChange={(e) => setRow(i, { diameter_basis: e.target.value })}><option value="nominal">{tr('Nominal', 'اسمی')}</option><option value="caliper">{tr('Caliper', 'کالیپر')}</option><option value="measured">{tr('Measured', 'اندازه‌گیری‌شده')}</option></select></Field>
      {([['source_reference', 'Source reference', 'مرجع منبع'], ['source_revision', 'Source revision', 'نسخه منبع'], ['grade', 'Declared grade', 'گرید اظهاری'], ['connection', 'Declared connection', 'اتصال اظهاری'], ['linear_mass_si', 'Linear mass (kg/m)', 'جرم طولی (kg/m)']] as const).map(([key, en, fa]) => <Field key={key} label={`${tr(en, fa)} ${i + 1}`}><input className={control} value={r[key]} onChange={(e) => setRow(i, { [key]: e.target.value })} /></Field>)}
      {['hole', 'casing', 'liner'].includes(r.kind) && <Field label={`${tr('Link master section', 'پیوند مقطع اصلی')} ${i + 1}`}><select className={control} value={r.section} onChange={(e) => {
        const section = sections.data?.items.find((x) => x.id === e.target.value)
        if (!section) { setRow(i, { section: '' }); return }
        const hole = r.kind === 'hole'
        setRow(i, { section: section.id, from_depth_si: val(hole ? section.planned_top_md_si : section.casing_top_md_si), to_depth_si: val(hole ? section.planned_bottom_md_si : section.casing_shoe_md_si), od_si: val(hole ? section.hole_diameter_si : section.casing_od_si) })
      }}><option value="">{tr('No section link', 'بدون پیوند مقطع')}</option>{sections.data?.items.map((x) => <option key={x.id} value={x.id}>{x.name} · {x.id}</option>)}</select></Field>}
      <Button onClick={() => { setRows(rows.filter((_, j) => j !== i)); setDirty(true); calculate.reset() }} disabled={rows.length === 1}>{tr('Remove component', 'حذف جزء')}</Button>
    </fieldset>)}<Button onClick={() => { setRows([...rows, blank()]); setDirty(true); calculate.reset() }}>{tr('Add physical component', 'افزودن جزء فیزیکی')}</Button></div>
    <div className="mt-3 space-y-2"><p>{tr('Optional cement volume stages', 'مراحل اختیاری حجم سیمان')}</p><p className="text-xs">{tr('Enter an exact derived annulus ID and an explicit excess percentage and basis. This is geometry only, not placement or job design.', 'شناسه دقیق فضای حلقوی و درصد اضافه و مبنای صریح را وارد کنید. این فقط هندسه است، نه جای‌گذاری یا طراحی عملیات.')}</p>
      {stages.map((stage, i) => <fieldset className="grid gap-2 rounded border p-2 sm:grid-cols-4" key={i}><legend>{tr('Volume stage', 'مرحله حجم')} {i + 1}</legend>
        {([['stage_id', 'Stage ID', 'شناسه مرحله'], ['annulus_id', 'Exact annulus ID', 'شناسه دقیق فضای حلقوی'], ['from_depth_si', 'Stage top MD (m)', 'عمق بالایی مرحله (m)'], ['to_depth_si', 'Stage bottom MD (m)', 'عمق پایینی مرحله (m)'], ['excess_percent', 'Excess (%)', 'اضافه (%)'], ['basis', 'Excess basis', 'مبنای اضافه'], ['spacer_volume_si', 'Spacer volume (m³; optional)', 'حجم سیال فاصله‌انداز (m³؛ اختیاری)'], ['displacement_volume_si', 'Displacement volume (m³; optional)', 'حجم جابجایی (m³؛ اختیاری)']] as const).map(([key, en, fa]) => <Field key={key} label={`${tr(en, fa)} ${i + 1}`}><input className={control} value={stage[key]} onChange={(e) => { setStages(stages.map((s, j) => i === j ? { ...s, [key]: e.target.value } : s)); setDirty(true); calculate.reset() }} /></Field>)}
        <Button onClick={() => { setStages(stages.filter((_, j) => i !== j)); setDirty(true); calculate.reset() }}>{tr('Remove volume stage', 'حذف مرحله حجم')}</Button></fieldset>)}
      <Button onClick={() => { setStages([...stages, blankStage()]); setDirty(true); calculate.reset() }}>{tr('Add volume stage', 'افزودن مرحله حجم')}</Button></div>
    <label className="mt-3 flex gap-2 text-xs"><input type="checkbox" checked={complete} onChange={(e) => { setComplete(e.target.checked); setDirty(true) }} />{tr('I declare the modeled concentric component list complete for this scenario.', 'کامل بودن فهرست اجزای هم‌مرکز برای این سناریو را اظهار می‌کنم.')}</label>
    <Button onClick={submit} disabled={save.isPending || Boolean(revisionId)}>{current ? tr('Save physical revision', 'ذخیره نسخه فیزیکی') : tr('Save physical draft', 'ذخیره پیش‌نویس فیزیکی')}</Button>
    {error && <p role="alert">{error}</p>}{save.isError && <ErrorState error={save.error} />}{calculate.isError && <ErrorState error={calculate.error} />}
    {shown && <div className="mt-3 space-y-2"><p>{tr('Saved revision geometry', 'هندسه نسخه ذخیره‌شده')}: <bdi>{shown.version.id} · v{shown.version.version}</bdi>{!shown.is_current_revision && ` · ${tr('historical, not current', 'تاریخی، نه جاری')}`}</p><Schematic record={shown} tr={tr} />
      {dirty && <p role="note">{tr('Editor changes are unsaved. The schematic and results show the saved revision only.', 'تغییرات ویرایشگر ذخیره نشده‌اند؛ نمودار و نتایج فقط نسخه ذخیره‌شده را نشان می‌دهند.')}</p>}
      <Button onClick={() => calculate.mutate()} disabled={!current || Boolean(revisionId) || dirty || current.changed_sources.length > 0 || calculate.isPending}>{tr('Calculate saved physical revision', 'محاسبه نسخه فیزیکی ذخیره‌شده')}</Button>
      {run && outputs && <section aria-label={tr('Physical annulus results', 'نتایج فضای حلقوی فیزیکی')}><p dir="ltr">{run.id} · {run.engine_key} v{run.engine_version} · input SHA {run.inputs_hash} · output SHA {run.outputs_hash}</p>
        <p>{tr('Distinct annuli', 'فضاهای حلقوی مستقل')}</p><ul>{totals.map((x) => <li key={x.annulus_id}><bdi>{x.annulus_id}: {fmt(x.volume_si)} m³</bdi></li>)}</ul>
        <div className="overflow-x-auto"><table aria-label={tr('Physical annulus intervals', 'بازه‌های حلقوی فیزیکی')} className="w-full text-xs"><thead><tr>{[tr('Annulus', 'فضای حلقوی'), 'Top MD (m)', 'Bottom MD (m)', 'Inner OD (m)', 'Outer ID (m)', 'Capacity (m²)', 'Volume (m³)'].map((x) => <th key={x}>{x}</th>)}</tr></thead><tbody>{segments.map((x, i) => <tr key={`${x.annulus_id}-${i}`}><td><bdi>{x.annulus_id}</bdi></td>{[x.from_depth_si, x.to_depth_si, x.inner_od_si, x.outer_bore_si, x.capacity_si, x.volume_si].map((n, j) => <td key={j}>{fmt(n)}</td>)}</tr>)}</tbody></table></div>
        <p dir="ltr">{tr('Total distinct annular volume', 'حجم کل فضاهای حلقوی مستقل')}: {fmt(Number(outputs.total_annular_volume_si))} m³ · {tr('Innermost flow volume', 'حجم جریان داخلی‌ترین رشته')}: {fmt(Number(outputs.innermost_flow_volume_si))} m³ · {tr('Wall displacement', 'جابجایی دیواره')}: {fmt(Number(outputs.total_wall_displacement_si))} m³</p>
        {Array.isArray(outputs.cement_stages) && outputs.cement_stages.length > 0 && <><p>{tr('Declared cement stage volumes', 'حجم مراحل سیمان اظهاری')}</p><ul>{(outputs.cement_stages as Array<Record<string, unknown>>).map((stage) => <li key={String(stage.stage_id)}><bdi>{String(stage.stage_id)} · {String(stage.annulus_id)} · {String(stage.from_depth_si)}–{String(stage.to_depth_si)} m · {tr('geometry', 'هندسه')} {fmt(Number(stage.geometry_volume_si))} m³ · {tr('excess', 'اضافه')} {fmt(Number(stage.excess_fraction) * 100)}% · {tr('slurry', 'دوغاب')} {fmt(Number(stage.required_slurry_volume_si))} m³ · {String(stage.basis)}</bdi></li>)}</ul></>}
        {[run.assumptions, run.limitations, run.warnings].map((items, i) => <ul key={i}>{items.map((item) => <li key={item}>{item}</li>)}</ul>)}
      </section>}
    </div>}
  </Card>
}
