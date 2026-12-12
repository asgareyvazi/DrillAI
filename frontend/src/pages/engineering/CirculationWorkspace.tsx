/** Structured entry for the existing capacity and laminar hydraulics engines.
 * A persisted engine run is not an approved design revision or a field validation.
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useParams } from 'react-router-dom'
import { drillingApi } from '../../api/endpoints'
import { Button, Card, ErrorState, Field, Loading } from '../../components/common'
import { UnitAwareResult } from '../../components/engineering/UnitAwareResult'
import MultiAnnulusWorkspace from './MultiAnnulusWorkspace'
import IntegratedCirculationWorkspace from './IntegratedCirculationWorkspace'
import { PageHeader } from '../../components/layout/AppShell'
import { useActionGate } from '../../hooks/useActionGate'
import { useI18n } from '../../i18n'

type Row = { kind: string; name: string; top: string; bottom: string; od: string; id: string; mass: string; sourceSection?: string; sourceKind?: 'hole' | 'casing' }
type Declaration = { top: string; bottom: string; by: string; at: string; basis: string }
const blankDeclaration = (): Declaration => ({ top: '', bottom: '', by: '', at: '', basis: '' })
const blank = (): Row => ({ kind: 'hole', name: '', top: '', bottom: '', od: '', id: '', mass: '' })
const kinds = ['hole', 'open_hole', 'casing', 'liner', 'riser', 'drillpipe', 'hwdp', 'drillcollar', 'tubing', 'bha']
const cls = 'w-full rounded border border-graphite-300 bg-white p-1 text-sm dark:border-graphite-700 dark:bg-graphite-900'

export function requiredNumber(value: string): number {
  if (!value.trim() || !Number.isFinite(Number(value))) throw new Error('Missing or invalid numeric input / مقدار عددی نامعتبر یا مفقود')
  return Number(value)
}

function ArchitecturePreview({ rows, tr }: { rows: Row[]; tr: (en: string, fa: string) => string }) {
  const parsed = rows.map((row, index) => ({ ...row, index, start: Number(row.top), end: Number(row.bottom), diameter: Number(row.od) }))
  const valid = parsed.filter((row) => row.top.trim() && row.bottom.trim() && row.od.trim() && Number.isFinite(row.start) && Number.isFinite(row.end) && Number.isFinite(row.diameter) && row.start >= 0 && row.end > row.start && row.diameter > 0)
  if (!valid.length) return null
  const depth = Math.max(...valid.map((row) => row.end))
  const width = Math.max(...valid.map((row) => row.diameter))
  const outer = new Set(['hole', 'open_hole', 'casing', 'liner', 'riser'])
  return <Card title={tr('Declared architecture preview', 'پیش‌نمایش ساختار اظهاری')} subtitle={tr('Illustrative nominal geometry, not a validated well schematic. Depth is MD; vertical and horizontal scales differ.', 'هندسه اسمی نمایشی است، نه نقشه تأییدشده چاه. عمق MD است و مقیاس قائم و افقی متفاوت‌اند.')}>
    {valid.length !== rows.length && <p role="note">{tr('Incomplete or invalid rows are omitted from this preview; the engine validates the entire model.', 'ردیف‌های ناقص یا نامعتبر در پیش‌نمایش حذف شده‌اند؛ موتور کل مدل را اعتبارسنجی می‌کند.')}</p>}
    <div className="flex flex-wrap gap-4"><svg viewBox="0 0 240 430" role="img" aria-label={tr('Declared well architecture by measured depth', 'ساختار اظهاری چاه بر پایه عمق اندازه‌گیری‌شده')} className="h-96 w-56 border">
      <line x1="120" y1="10" x2="120" y2="410" stroke="currentColor" strokeDasharray="3 3" />
      {[...valid].sort((a, b) => b.diameter - a.diameter).map((row) => {
        const w = 190 * row.diameter / width
        return <rect key={row.index} x={120 - w / 2} y={10 + 400 * row.start / depth} width={w} height={400 * (row.end - row.start) / depth} fill={outer.has(row.kind) ? '#2563eb' : '#d97706'} fillOpacity="0.3" stroke={outer.has(row.kind) ? '#1d4ed8' : '#b45309'}><title>{`${row.name || row.kind}: ${row.start}–${row.end} m, OD ${row.diameter} m`}</title></rect>
      })}
      <text x="4" y="13" fontSize="9">0 m</text><text x="4" y="425" fontSize="9">{depth} m MD</text>
    </svg><ol className="list-decimal ps-5 text-xs">{valid.map((row) => <li key={row.index}><bdi>{row.name || row.kind}: {row.start}–{row.end} m · OD {row.diameter} m{row.id ? ` · ID ${row.id} m` : ''}</bdi></li>)}</ol></div>
  </Card>
}

function CapacityIntervals({ outputs, tr }: { outputs: Record<string, unknown>; tr: (en: string, fa: string) => string }) {
  const intervals = outputs.intervals
  if (!Array.isArray(intervals) || !intervals.length) return null
  const fmt = (value: unknown) => typeof value === 'number' && Number.isFinite(value) ? value.toPrecision(6) : '—'
  return <div className="overflow-x-auto"><table className="w-full text-start text-xs" aria-label={tr('Capacity by depth interval', 'ظرفیت بر اساس بازه عمق')}>
    <thead><tr>{[tr('Interval', 'بازه'), tr('Flow path', 'مسیر جریان'), tr('Top MD (m)', 'عمق بالایی MD (m)'), tr('Bottom MD (m)', 'عمق پایینی MD (m)'), tr('String volume (m³)', 'حجم داخلی رشته (m³)'), tr('Annulus volume (m³)', 'حجم فضای حلقوی (m³)')].map((heading) => <th className="p-1 text-start" key={heading}>{heading}</th>)}</tr></thead>
    <tbody>{intervals.map((value: unknown, i: number) => {
      if (!value || typeof value !== 'object') return null
      const item = value as Record<string, unknown>
      return <tr key={i} className="border-t"><td className="p-1">{String(item.name ?? '')}</td><td className="p-1"><bdi>{String(item.kind ?? '')}</bdi></td>{['from_depth_si', 'to_depth_si', 'string_volume_si', 'annulus_volume_si'].map((key) => <td className="p-1" key={key}><bdi>{fmt(item[key])}</bdi></td>)}</tr>
    })}</tbody>
  </table></div>
}

/** Show exact payload changes without silently converting missing values into zero. */
function revisionChanges(before: unknown, after: unknown, path = ''): Array<{ path: string; before: string; after: string }> {
  if (JSON.stringify(before) === JSON.stringify(after)) return []
  const left = before !== null && typeof before === 'object' ? before as Record<string, unknown> : null
  const right = after !== null && typeof after === 'object' ? after as Record<string, unknown> : null
  if (left && right && Array.isArray(before) === Array.isArray(after)) {
    return [...new Set([...Object.keys(left), ...Object.keys(right)])].sort().flatMap((key) => revisionChanges(left[key], right[key], path ? `${path}.${key}` : key))
  }
  const render = (value: unknown) => value === undefined ? '∅' : JSON.stringify(value)
  return [{ path, before: render(before), after: render(after) }]
}

export default function CirculationWorkspace() {
  const { wellId = '' } = useParams<{ wellId: string }>()
  const { locale } = useI18n()
  const tr = (en: string, fa: string) => locale === 'fa' ? fa : en
  const client = useQueryClient()
  const gate = useActionGate('engine.run')
  const wellbores = useQuery({ queryKey: ['wellbores', wellId], queryFn: ({ signal }) => drillingApi.listWellbores(wellId, signal) })
  const [wellbore, setWellbore] = useState('')
  const sections = useQuery({ queryKey: ['circulation-sections', wellbore], queryFn: ({ signal }) => drillingApi.listSections(wellbore, signal), enabled: Boolean(wellbore) })
  const [architectureId, setArchitectureId] = useState('')
  const [architectureTitle, setArchitectureTitle] = useState('')
  const [compareRevision, setCompareRevision] = useState('')
  const [changeReason, setChangeReason] = useState('')
  const architectures = useQuery({ queryKey: ['well-architectures', wellId, wellbore], queryFn: ({ signal }) => drillingApi.listArchitectures(wellId, wellbore, signal), enabled: Boolean(wellbore) })
  const activeArchitecture = architectures.data?.items.find((item) => item.artifact.id === architectureId)
  const revisions = useQuery({ queryKey: ['architecture-revisions', architectureId], queryFn: ({ signal }) => drillingApi.architectureRevisions(architectureId, signal), enabled: Boolean(architectureId) })
  const compared = revisions.data?.items.find((item) => item.version.id === compareRevision)
  const differences = compared && activeArchitecture ? revisionChanges(compared.version.payload, activeArchitecture.version.payload) : []
  const [mode, setMode] = useState<'capacity' | 'hydraulics'>('capacity')
  const [rows, setRows] = useState<Row[]>([blank()])
  const [declarations, setDeclarations] = useState<Declaration[]>([])
  const [values, setValues] = useState<Record<string, string>>({})
  const [error, setError] = useState('')
  const [selected, setSelected] = useState('')
  const key = mode === 'capacity' ? 'wellbore.capacity' : 'hydraulics.laminar'
  const history = useQuery({ queryKey: ['circulation-runs', wellId, key], queryFn: ({ signal }) => drillingApi.wellEngineRuns(wellId, { engine_key: key, limit: 50 }, signal) })
  const run = useMutation({
    mutationFn: (inputs: Record<string, unknown>) => drillingApi.runEngine(key, { well_id: wellId, wellbore_id: wellbore, inputs }),
    onSuccess: () => { void client.invalidateQueries({ queryKey: ['circulation-runs', wellId] }) },
  })
  const saveArchitecture = useMutation({
    mutationFn: (body: Record<string, unknown>) => activeArchitecture
      ? drillingApi.reviseArchitecture(activeArchitecture.artifact.id, { ...body, expected_current_version: activeArchitecture.artifact.current_version, change_reason: changeReason })
      : drillingApi.createArchitecture(wellId, { ...body, title: architectureTitle, wellbore_id: wellbore }),
    onSuccess: (item) => { calculateArchitecture.reset(); setArchitectureId(item.artifact.id); setChangeReason(''); setCompareRevision(''); void client.invalidateQueries({ queryKey: ['architecture-revisions', item.artifact.id] }); void client.invalidateQueries({ queryKey: ['well-architectures', wellId, wellbore] }) },
  })
  const calculateArchitecture = useMutation({
    mutationFn: () => drillingApi.calculateArchitecture(activeArchitecture!.artifact.id, activeArchitecture!.version.id),
    onSuccess: () => { void client.invalidateQueries({ queryKey: ['well-architectures', wellId, wellbore] }); void client.invalidateQueries({ queryKey: ['circulation-runs', wellId] }) },
  })
  function changed() { setError(''); setSelected(''); run.reset() }
  function field(name: string, en: string, fa: string, numeric = false) {
    return <Field label={tr(en, fa)}><input className={cls} type={numeric ? 'number' : 'text'} step={numeric ? 'any' : undefined} value={values[name] ?? ''} onChange={(e) => { changed(); setValues({ ...values, [name]: e.target.value }) }} /></Field>
  }
  function setRow(index: number, name: keyof Row, value: string) {
    changed(); setRows(rows.map((row, i) => i === index ? { ...row, [name]: value } : row))
  }
  function copyMasterSections() {
    if (!sections.data?.items.length) return
    const numberText = (value: number | null) => value === null ? '' : String(value)
    const copied: Row[] = []
    for (const section of sections.data.items) {
      copied.push({ kind: 'hole', name: `${section.name} (${section.id})`, top: numberText(section.planned_top_md_si), bottom: numberText(section.planned_bottom_md_si), od: numberText(section.hole_diameter_si), id: '', mass: '', sourceSection: section.id, sourceKind: 'hole' })
      if (section.casing_od_si !== null || section.casing_top_md_si !== null || section.casing_shoe_md_si !== null) {
        copied.push({ kind: section.kind === 'liner' ? 'liner' : 'casing', name: `${section.name} casing (${section.id})`, top: numberText(section.casing_top_md_si), bottom: numberText(section.casing_shoe_md_si), od: numberText(section.casing_od_si), id: '', mass: '', sourceSection: section.id, sourceKind: 'casing' })
      }
    }
    changed()
    setRows([...rows.filter((row) => [row.name, row.top, row.bottom, row.od, row.id, row.mass].some((value) => value !== '')), ...copied])
  }
  async function refreshLinkedRows() {
    const refreshed = await sections.refetch()
    if (refreshed.isError || !refreshed.data) { setError(tr('Could not refresh master sections.', 'به‌روزرسانی مقاطع اصلی ممکن نشد.')); return }
    const master = refreshed.data.items
    const missing = rows.filter((row) => row.sourceSection && !master.some((section) => section.id === row.sourceSection))
    if (missing.length) { setError(tr('A linked section is missing; resolve or unlink it explicitly.', 'یک مقطع پیوندی موجود نیست؛ آن را رفع یا صریحاً قطع پیوند کنید.')); return }
    const text = (value: number | null) => value === null ? '' : String(value)
    setRows(rows.map((row) => {
      const section = master.find((item) => item.id === row.sourceSection)
      if (!section || !row.sourceKind) return row
      return row.sourceKind === 'hole'
        ? { ...row, top: text(section.planned_top_md_si), bottom: text(section.planned_bottom_md_si), od: text(section.hole_diameter_si) }
        : { ...row, top: text(section.casing_top_md_si), bottom: text(section.casing_shoe_md_si), od: text(section.casing_od_si) }
    }))
    changed()
  }
  function submit(save = false) {
    try {
      if (!wellbore) throw new Error(tr('Select a wellbore.', 'یک شاخه چاه انتخاب کنید.'))
      const elements = rows.map((row) => ({ kind: row.kind, ...(row.name.trim() ? { name: row.name.trim() } : {}), from_depth_si: requiredNumber(row.top), to_depth_si: requiredNumber(row.bottom), od_si: requiredNumber(row.od), ...(row.id.trim() ? { id_si: requiredNumber(row.id) } : {}), ...(row.mass.trim() ? { linear_mass_si: requiredNumber(row.mass) } : {}) }))
      const num = (name: string) => requiredNumber(values[name] ?? '')
      const payload: Record<string, unknown> = { elements }
      if (mode === 'capacity') {
        payload.current_depth_si = num('depth')
        if (declarations.length) payload.open_bore_declarations = declarations.map((item) => {
          if (!item.by.trim() || !item.basis.trim() || !/(Z|[+-]\d{2}:\d{2})$/i.test(item.at.trim()) || !Number.isFinite(Date.parse(item.at))) {
            throw new Error(tr('Each declaration requires a name, basis and ISO timestamp with timezone.', 'هر اظهار به نام، مبنا و زمان ISO با منطقه زمانی نیاز دارد.'))
          }
          return { from_depth_si: requiredNumber(item.top), to_depth_si: requiredNumber(item.bottom), declared_by: item.by.trim(), declared_at: item.at.trim(), basis: item.basis.trim() }
        })
        if (values.flow?.trim()) payload.flow_rate_si = num('flow')
        if (values.capacityDensity?.trim()) payload.fluid_density_si = num('capacityDensity')
        if (values.pump?.trim() || values.spm?.trim() || values.count?.trim()) payload.pump = {
          output_per_stroke_si: num('pump'), ...(values.spm?.trim() ? { strokes_per_minute: num('spm') } : {}),
          count: num('count'),
        }
      } else {
        if (!['origin', 'datum', 'frame', 'survey', 'source'].every((name) => values[name]?.trim())) throw new Error(tr('All depth reference fields are required.', 'همه فیلدهای مرجع عمق الزامی است.'))
        Object.assign(payload, { bit_depth_si: num('depth'), bit_tvd_si: num('tvd'), flow_rate_si: num('flow'),
          mud_weight_si: num('density'), plastic_viscosity_si: num('pv'), yield_point_si: num('yp'),
          depth_reference: { md_origin: values.origin, tvd_origin: values.origin, vertical_datum: values.datum, coordinate_reference: values.frame, survey_reference: values.survey, source_reference: values.source, depth_positive: 'down' },
          ...(values.tfa?.trim() ? { tfa_si: num('tfa'), discharge_coefficient: num('discharge') } : {}),
          ...(values.surface?.trim() ? { surface_pressure_loss_si: num('surface') } : {}),
          ...(values.extra?.trim() ? { additional_downhole_pressure_loss_si: num('extra') } : {}) })
      }
      setError(''); setSelected('')
      if (save) {
        if (mode !== 'capacity') throw new Error(tr('Only capacity geometry can be saved as an architecture draft.', 'فقط هندسه ظرفیت به‌صورت پیش‌نویس ساختار ذخیره می‌شود.'))
        if (activeArchitecture && !changeReason.trim()) throw new Error(tr('A change reason is required.', 'دلیل تغییر الزامی است.'))
        if (!activeArchitecture && !architectureTitle.trim()) throw new Error(tr('A title is required.', 'عنوان الزامی است.'))
        const section_links = rows.flatMap((row, element_index) => row.sourceSection && row.sourceKind ? [{ element_index, section_id: row.sourceSection, kind: row.sourceKind }] : [])
        saveArchitecture.mutate({ capacity_inputs: payload, section_links })
      } else run.mutate(payload)
    } catch (e) { setError(e instanceof Error ? e.message : String(e)) }
  }
  const old = history.data?.items.find((item) => item.id === selected && item.wellbore_id === wellbore)
  const current = run.data
  const result = old ? { id: old.id, version: old.engine_version, outputs: old.outputs, units: old.units, warnings: old.warnings, assumptions: old.assumptions, limitations: old.limitations, violations: old.constraint_violations, inputsHash: old.inputs_hash, outputsHash: old.outputs_hash }
    : current ? { id: current.engine_run_id, version: current.engine.version, outputs: current.outputs, units: current.units, warnings: current.warnings, assumptions: current.assumptions, limitations: current.limitations, violations: current.constraint_violations, inputsHash: current.inputs_hash, outputsHash: current.outputs_hash } : null
  return <div className="space-y-4">
    <PageHeader title={tr('Capacity, circulation & laminar hydraulics', 'ظرفیت، گردش و هیدرولیک لایه‌ای')} description={tr('Structured calculation entry; saved runs are not approved design revisions.', 'ورود ساخت‌یافته محاسبه؛ اجراهای ذخیره‌شده نسخه طراحی تأییدشده نیستند.')} />
    <p className="text-sm text-warning" role="note">{tr('Nominal concentric geometry only; no washout or tool joints. Hydraulics uses laminar Bingham pipe flow and an annular slot approximation; turbulent results are not certified. Standpipe pressure requires nozzle data and declared additional downhole and surface losses at the specified flow; declarations are not verified. Depth references are caller declarations, not verified surveys. This is not a complete design, report or approval workflow.', 'فقط هندسه اسمی هم‌مرکز؛ بدون شستگی یا اتصالات. هیدرولیک از جریان لایه‌ای بینگهام و تقریب شکاف حلقوی استفاده می‌کند؛ نتایج آشفته معتبرسازی نشده‌اند. فشار لوله ایستاده به داده نازل و افت اضافی درون‌چاهی و سطحی اظهارشده در همین دبی نیاز دارد و تأیید نشده است. مراجع عمق اظهار کاربرند و برداشت تأییدشده نیستند. این صفحه گردش‌کار کامل طراحی، گزارش یا تأیید نیست.')}</p>
    <Card title={tr('Scope and model', 'محدوده و مدل')}>
      {wellbores.isPending && <Loading />}{wellbores.isError && <ErrorState error={wellbores.error} />}
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label={tr('Wellbore', 'شاخه چاه')}><select disabled={run.isPending} className={cls} value={wellbore} onChange={(e) => {
          const next = e.target.value
          if (wellbore && next !== wellbore && !window.confirm(tr('Changing wellbore clears the unsaved geometry and operating inputs. Continue?', 'تغییر شاخه چاه هندسه و ورودی‌های ذخیره‌نشده را پاک می‌کند. ادامه می‌دهید؟'))) return
          changed(); calculateArchitecture.reset(); saveArchitecture.reset(); setArchitectureId(''); setCompareRevision(''); setWellbore(next); setRows([blank()]); setDeclarations([]); setValues({})
        }}><option value="">{tr('Select a wellbore', 'انتخاب شاخه چاه')}</option>{wellbores.data?.items.map((item) => <option value={item.id} key={item.id}>{item.name}</option>)}</select></Field>
        <Field label={tr('Calculation', 'محاسبه')}><select disabled={run.isPending} className={cls} value={mode} onChange={(e) => { changed(); setMode(e.target.value as 'capacity' | 'hydraulics') }}><option value="capacity">{tr('Capacity & circulation', 'ظرفیت و گردش')}</option><option value="hydraulics">{tr('Laminar hydraulics & bit ECD', 'هیدرولیک لایه‌ای و ECD مته')}</option></select></Field>
      </div>
    </Card>
    {mode === 'capacity' && wellbore && <MultiAnnulusWorkspace key={wellbore} wellId={wellId} wellbore={wellbore} />}
    {mode === 'capacity' && wellbore && <IntegratedCirculationWorkspace key={`circulation-${wellbore}`} wellId={wellId} wellbore={wellbore} />}
    {mode === 'capacity' && <Card title={tr('Persistent architecture drafts', 'پیش‌نویس‌های پایدار ساختار چاه')} subtitle={tr('Drafts are not approved. Calculation uses the saved revision, not unsaved editor changes.', 'پیش‌نویس تأییدشده نیست. محاسبه از نسخه ذخیره‌شده استفاده می‌کند، نه تغییرات ذخیره‌نشده ویرایشگر.')}>
      {architectures.isError && <ErrorState error={architectures.error} />}
      <Field label={tr('Architecture', 'ساختار')}><select className={cls} value={architectureId} onChange={(e) => {
        const id = e.target.value
        if (!window.confirm(tr('Load the selected revision and replace unsaved editor inputs?', 'نسخه انتخابی بارگذاری و ورودی‌های ذخیره‌نشده جایگزین شود؟'))) return
        calculateArchitecture.reset(); saveArchitecture.reset(); setCompareRevision(''); setArchitectureId(id)
        const record = architectures.data?.items.find((item) => item.artifact.id === id)
        if (!record) return
        const input = record.version.payload.capacity_inputs
        if (!input) return
        const elements = input.elements as Array<Record<string, unknown>>
        setRows(elements.map((element, index) => {
          const link = record.version.payload.section_links.find((item) => item.element_index === index)
          const text = (value: unknown) => value == null ? '' : String(value)
          return { kind: text(element.kind), name: text(element.name), top: text(element.from_depth_si), bottom: text(element.to_depth_si), od: text(element.od_si), id: text(element.id_si), mass: text(element.linear_mass_si), sourceSection: link?.section_id, sourceKind: link?.kind }
        }))
        const declarations = (input.open_bore_declarations ?? []) as Array<Record<string, unknown>>
        setDeclarations(declarations.map((d) => ({ top: String(d.from_depth_si), bottom: String(d.to_depth_si), by: String(d.declared_by), at: String(d.declared_at), basis: String(d.basis) })))
        const pump = input.pump as Record<string, unknown> | undefined
        const text = (value: unknown) => value == null ? '' : String(value)
        setValues({ depth: text(input.current_depth_si), flow: text(input.flow_rate_si), capacityDensity: text(input.fluid_density_si), pump: text(pump?.output_per_stroke_si), spm: text(pump?.strokes_per_minute), count: text(pump?.count) })
        changed()
      }}><option value="">{tr('New draft', 'پیش‌نویس جدید')}</option>{architectures.data?.items.filter((item) => item.version.payload.capacity_inputs).map((item) => <option key={item.artifact.id} value={item.artifact.id}>{item.artifact.title} · v{item.version.version}</option>)}</select></Field>
      {!activeArchitecture ? <Field label={tr('New draft title', 'عنوان پیش‌نویس جدید')}><input className={cls} value={architectureTitle} onChange={(e) => setArchitectureTitle(e.target.value)} /></Field> : <>
        <p dir="ltr">v{activeArchitecture.version.version} · {activeArchitecture.version.id} · SHA256 {activeArchitecture.version.content_hash}</p>
        {activeArchitecture.changed_sources.length > 0 && <div role="alert"><p>{tr('Linked master geometry changed or has legacy provenance. Refresh editor values and save a new revision before calculating.', 'هندسه داده اصلی تغییر کرده یا منشأ قدیمی است. پیش از محاسبه مقادیر ویرایشگر را به‌روز و نسخه جدید ذخیره کنید.')}</p><ul>{activeArchitecture.changed_sources.map((source) => <li key={`${source.section_id}-${source.element_index}`}><bdi>{source.section_id} · {source.kind} · {source.reason}</bdi>{source.fields.map((field) => <span key={field.field} dir="ltr"> {field.field}: {String(field.before)} → {String(field.after)}</span>)}</li>)}</ul></div>}
        <Button onClick={() => { if (window.confirm(tr('Replace linked geometry with current master values? Other editor values are retained.', 'هندسه پیوندی با مقادیر فعلی داده اصلی جایگزین شود؟ سایر ورودی‌ها حفظ می‌شوند.'))) void refreshLinkedRows() }} disabled={sections.isError || sections.isPending}>{tr('Refresh linked geometry', 'به‌روزرسانی هندسه پیوندی')}</Button>
        {revisions.isError && <ErrorState error={revisions.error} />}
        <Field label={tr('Compare with historical revision', 'مقایسه با نسخه تاریخی')}><select className={cls} value={compareRevision} onChange={(e) => setCompareRevision(e.target.value)}><option value="">{tr('Select revision', 'انتخاب نسخه')}</option>{revisions.data?.items.filter((item) => item.version.id !== activeArchitecture.version.id).map((item) => <option key={item.version.id} value={item.version.id}>v{item.version.version} · {item.version.id}</option>)}</select></Field>
        {compared && <div><p dir="ltr">v{compared.version.version} · {compared.version.state} · {compared.version.content_hash}</p><p>{tr('Historical runs', 'اجراهای تاریخی')}: <bdi>{compared.runs.map((item) => item.id).join(', ') || '—'}</bdi></p><div className="overflow-x-auto"><table className="w-full text-start text-xs"><thead><tr><th>{tr('Field', 'فیلد')}</th><th>{tr('Historical', 'تاریخی')}</th><th>{tr('Current', 'فعلی')}</th></tr></thead><tbody>{differences.map((item) => <tr key={item.path} className="border-t"><td dir="ltr">{item.path}</td><td dir="ltr">{item.before}</td><td dir="ltr">{item.after}</td></tr>)}</tbody></table></div></div>}
        <Field label={tr('Reason for new revision', 'دلیل نسخه جدید')}><input className={cls} value={changeReason} onChange={(e) => setChangeReason(e.target.value)} /></Field>
        <Button onClick={() => calculateArchitecture.mutate()} disabled={calculateArchitecture.isPending || activeArchitecture.changed_sources.length > 0}>{tr('Calculate saved revision', 'محاسبه نسخه ذخیره‌شده')}</Button>
        <section role="region" aria-label={tr('Saved architecture revision runs', 'اجراهای نسخه ذخیره‌شده ساختار')}><p>{tr('Saved revision runs', 'اجراهای نسخه ذخیره‌شده')}: {activeArchitecture.runs.map((r) => r.id).join(', ') || '—'}</p></section>
      </>}
      <Button onClick={() => submit(true)} disabled={!wellbore || saveArchitecture.isPending || architectures.isError}>{activeArchitecture ? tr('Save new revision', 'ذخیره نسخه جدید') : tr('Save new draft', 'ذخیره پیش‌نویس جدید')}</Button>
      {saveArchitecture.isError && <ErrorState error={saveArchitecture.error} />}{calculateArchitecture.isError && <ErrorState error={calculateArchitecture.error} />}
      {calculateArchitecture.isSuccess && <div role="region" aria-label={tr('Saved architecture calculation result', 'نتیجه محاسبه ذخیره‌شده ساختار')} className="space-y-2"><p>{tr('Saved run', 'اجرای ذخیره‌شده')}: {calculateArchitecture.data.engine_run_id}</p><p dir="ltr">input SHA: {calculateArchitecture.data.inputs_hash}<br />output SHA: {calculateArchitecture.data.outputs_hash}</p><CapacityIntervals outputs={calculateArchitecture.data.outputs} tr={tr} /><UnitAwareResult value={calculateArchitecture.data.outputs} unitFields={calculateArchitecture.data.units.output_fields} />{[calculateArchitecture.data.warnings, calculateArchitecture.data.assumptions, calculateArchitecture.data.limitations].map((items, i) => <ul key={i}>{items.map((item) => <li key={item}>{item}</li>)}</ul>)}</div>}
    </Card>}
    <Card title={tr('Geometry sections (SI)', 'بخش‌های هندسه (SI)')} subtitle={tr('Every interval must be explicit. Missing inner geometry is not assumed empty.', 'هر بازه باید صریح باشد. هندسه داخلی ناموجود خالی فرض نمی‌شود.')}>
      <p className="mb-2 text-xs">{tr('Copy planned sections as editable inputs. Direct engine runs are manual snapshots, not live source links. For saved architecture drafts, linked planned geometry is checked for changes before calculation; other values are operator-entered. Check every interval and enter casing IDs explicitly.', 'مقاطع برنامه‌ای را به‌صورت ورودی قابل ویرایش کپی کنید. اجرای مستقیم موتور تصویر دستی است؛ در پیش‌نویس ساختار، هندسه برنامه‌ای پیوندی قبل از محاسبه از نظر تغییر بررسی می‌شود و سایر مقادیر ورود کاربر است. همه بازه‌ها و قطر داخلی جداری را بررسی کنید.')}</p>
      {sections.isError && <ErrorState error={sections.error} />}
      <Button onClick={copyMasterSections} disabled={!wellbore || sections.isPending || sections.isError || !sections.data?.items.length || run.isPending}>{tr('Append planned master sections', 'افزودن مقاطع برنامه‌ای داده اصلی')}</Button>
      <fieldset disabled={run.isPending} className="mt-3 space-y-3">
        {rows.map((row, i) => <div key={i} className="grid gap-2 rounded border p-2 sm:grid-cols-7">
          <Field label={`${tr('Kind', 'نوع')} ${i + 1}`}><select className={cls} value={row.kind} onChange={(e) => setRow(i, 'kind', e.target.value)}>{kinds.map((kind) => <option key={kind} value={kind}>{kind}</option>)}</select></Field>
          <Field label={`${tr('Name or source', 'نام یا منبع')} ${i + 1}`}><input className={cls} value={row.name} onChange={(e) => setRow(i, 'name', e.target.value)} /></Field>
          {row.sourceSection && <div className="text-xs">{tr('Linked master section', 'مقطع اصلی پیوندی')}: {row.sourceSection} <Button onClick={() => { changed(); setRows(rows.map((r, index) => index === i ? { ...r, sourceSection: undefined, sourceKind: undefined } : r)) }}>{tr('Unlink', 'قطع پیوند')}</Button></div>}
          {(['top', 'bottom', 'od', 'id'] as const).map((name) => <Field key={name} label={`${({ top: tr('Top MD', 'عمق بالایی'), bottom: tr('Bottom MD', 'عمق پایینی'), od: tr('OD / bore', 'قطر بیرونی / چاه'), id: tr('ID', 'قطر داخلی') })[name]} ${i + 1} (m)`}><input type="number" step="any" className={cls} value={row[name]} onChange={(e) => setRow(i, name, e.target.value)} /></Field>)}
          <Field label={`${tr('Linear mass', 'جرم طولی')} ${i + 1} (kg/m)`}><input type="number" step="any" className={cls} value={row.mass} onChange={(e) => setRow(i, 'mass', e.target.value)} /></Field>
          <Button onClick={() => { changed(); setRows(rows.filter((_, index) => index !== i)) }} disabled={rows.length === 1}>{tr('Remove', 'حذف')}</Button>
        </div>)}
        <Button onClick={() => { changed(); setRows([...rows, blank()]) }}>{tr('Add section', 'افزودن بخش')}</Button>
      </fieldset>
    </Card>
    <ArchitecturePreview rows={rows} tr={tr} />
    {mode === 'capacity' && <Card title={tr('Declared unoccupied intervals', 'بازه‌های اظهارشده بدون رشته')} subtitle={tr('Optional. A declaration is a user assertion, not authenticated evidence or an approved geometry revision. Do not declare unknown geometry as empty.', 'اختیاری. این اظهار ادعای کاربر است، نه مدرک احراز هویت‌شده یا نسخه هندسه تأییدشده. هندسه نامعلوم را خالی اظهار نکنید.')}>
      <fieldset disabled={run.isPending} className="space-y-3">
        {declarations.map((item, i) => <div key={i} className="grid gap-2 rounded border p-2 sm:grid-cols-3">
          {(['top', 'bottom', 'by', 'at', 'basis'] as const).map((name) => <Field key={name} label={`${({ top: tr('Declaration top MD (m)', 'عمق بالای اظهار (m)'), bottom: tr('Declaration bottom MD (m)', 'عمق پایین اظهار (m)'), by: tr('Declared by (unverified)', 'اظهارکننده (تأییدنشده)'), at: tr('Declared at ISO with timezone', 'زمان اظهار ISO با منطقه زمانی'), basis: tr('Evidence basis (unverified)', 'مبنای مدرک (تأییدنشده)') })[name]} ${i + 1}`}><input className={cls} type={name === 'top' || name === 'bottom' ? 'number' : 'text'} step={name === 'top' || name === 'bottom' ? 'any' : undefined} value={item[name]} onChange={(e) => { changed(); setDeclarations(declarations.map((row, index) => index === i ? { ...row, [name]: e.target.value } : row)) }} /></Field>)}
          <Button onClick={() => { changed(); setDeclarations(declarations.filter((_, index) => index !== i)) }}>{tr('Remove declaration', 'حذف اظهار')}</Button>
        </div>)}
        <Button onClick={() => { changed(); setDeclarations([...declarations, blankDeclaration()]) }}>{tr('Add unoccupied interval declaration', 'افزودن اظهار بازه بدون رشته')}</Button>
      </fieldset>
    </Card>}
    <Card title={tr('Operating inputs (SI)', 'ورودی‌های عملیاتی (SI)')}>
      <fieldset disabled={run.isPending} className="grid gap-3 sm:grid-cols-3">
        {field('depth', 'Current bit MD (m)', 'عمق اندازه‌گیری مته (m)', true)}{field('flow', 'Flow (m³/s)', 'دبی (m³/s)', true)}
        {mode === 'capacity' ? <>{field('capacityDensity', 'Uniform fluid density for string buoyancy (kg/m³; optional)', 'چگالی سیال یکنواخت برای شناوری رشته (kg/m³؛ اختیاری)', true)}{field('pump', 'Pump output (m³/stroke)', 'خروجی پمپ (m³/stroke)', true)}{field('spm', 'Strokes/minute per pump', 'ضربه در دقیقه هر پمپ', true)}{field('count', 'Active pump count (required with pump)', 'تعداد پمپ فعال (الزامی با پمپ)', true)}</> : <>
          {field('tvd', 'Bit TVD from same origin (m)', 'عمق قائم مته از همان مبدأ (m)', true)}{field('density', 'Density (kg/m³)', 'چگالی (kg/m³)', true)}{field('pv', 'Plastic viscosity (Pa·s)', 'گرانروی پلاستیک (Pa·s)', true)}{field('yp', 'Yield point (Pa)', 'نقطه تسلیم (Pa)', true)}{field('tfa', 'TFA (m²; optional)', 'سطح نازل (m²؛ اختیاری)', true)}{field('discharge', 'Discharge coefficient (required with TFA)', 'ضریب تخلیه (الزامی با TFA)', true)}{field('surface', 'Declared surface pressure loss at this flow (Pa; optional)', 'افت فشار سطحی اظهارشده در این دبی (Pa؛ اختیاری)', true)}{field('extra', 'Declared additional downhole loss at this flow (Pa; optional)', 'افت فشار اضافی درون‌چاهی اظهارشده در این دبی (Pa؛ اختیاری)', true)}
          {field('origin', 'Common MD/TVD origin ID', 'شناسه مبدأ مشترک MD/TVD')}{field('datum', 'Vertical datum', 'مبنای قائم')}{field('frame', 'Coordinate reference', 'مرجع مختصات')}{field('survey', 'Survey revision reference', 'مرجع نسخه برداشت')}{field('source', 'Source / provenance', 'منبع / منشأ')}
        </>}
      </fieldset>
      {mode === 'capacity' && <p className="mt-2 text-xs">{tr('Displacement uses nominal tubular wall geometry. Mass requires a declared linear mass for every inner component; buoyed weight additionally requires a uniform fluid density and assumes complete submergence. It is not hookload or a mechanical design.', 'جابجایی از هندسه اسمی دیواره لوله محاسبه می‌شود. جرم به جرم طولی اظهاری همه اجزای داخلی نیاز دارد؛ وزن شناور علاوه بر آن چگالی سیال یکنواخت و غوطه‌وری کامل را فرض می‌کند. این مقدار بار قلاب یا طراحی مکانیکی نیست.')}</p>}
      <div className="mt-3"><Button variant="primary" onClick={() => submit()} disabled={run.isPending || gate.suggestDisabled || !wellbore || wellbores.isError}>{tr('Calculate and save run', 'محاسبه و ذخیره اجرا')}</Button></div>
      {gate.state !== 'ready' && <p>{gate.reason}</p>}{error && <p role="alert">{error}</p>}{run.isError && <ErrorState error={run.error} />}{run.isPending && <Loading />}
    </Card>
    <Card title={tr('Saved calculation records', 'سوابق محاسبه ذخیره‌شده')} subtitle={tr('Selecting a record shows its saved result; it does not modify the editor.', 'انتخاب سابقه نتیجه ذخیره‌شده را نشان می‌دهد و ویرایشگر را تغییر نمی‌دهد.')}>
      {history.isError && <ErrorState error={history.error} />}
      <Field label={tr('Run history', 'تاریخچه اجرا')}><select className={cls} value={selected} onChange={(e) => { run.reset(); setSelected(e.target.value) }}><option value="">{tr('Select a run', 'انتخاب اجرا')}</option>{history.data?.items.filter((item) => item.wellbore_id === wellbore).map((item) => <option key={item.id} value={item.id}>{item.created_at} · {item.id} · v{item.engine_version}</option>)}</select></Field>
      {result && <section role="region" aria-label={tr('Saved run result', 'نتیجه اجرای ذخیره‌شده')} className="mt-3 space-y-2"><p dir="ltr">{result.id} · {key} v{result.version}</p><p dir="ltr">input SHA: {result.inputsHash}<br />output SHA: {result.outputsHash}</p>{mode === 'capacity' && <CapacityIntervals outputs={result.outputs} tr={tr} />}<UnitAwareResult value={result.outputs} unitFields={result.units.output_fields} />{[result.warnings, result.assumptions, result.limitations].map((items, i) => <ul key={i}>{items.map((item) => <li key={item}>{item}</li>)}</ul>)}{result.violations.length > 0 && <UnitAwareResult value={{ violations: result.violations }} unitFields={result.units.violation_fields ?? {}} />}</section>}
    </Card>
  </div>
}
