import { useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { drillingApi, type CirculationSourceRecord } from '../../api/endpoints'
import { Button, Card, ErrorState, Field } from '../../components/common'
import { useI18n } from '../../i18n'

const cls = 'w-full rounded border border-graphite-300 bg-white px-2 py-1.5 text-sm dark:border-graphite-700 dark:bg-graphite-950'
const obj = (x: unknown): Record<string, unknown> => x && typeof x === 'object' && !Array.isArray(x) ? x as Record<string, unknown> : {}
const rows = (x: unknown): Record<string, unknown>[] => Array.isArray(x) ? x.map(obj) : []
const num = (s: string): number => { if (!s.trim() || !Number.isFinite(Number(s))) throw new Error('All required numeric inputs must be explicit and finite.'); return Number(s) }
const display = (n: unknown) => typeof n === 'number' ? n.toPrecision(6) : '—'

type SampleDraft = { title: string; sample: string; name: string; at: string; location: string; density: string; temperature: string; instrument: string; calibration: string; modelBasis: string; source: string; revision: string; readings: { rate: string; stress: string }[]; reason: string }
const blankSample = (): SampleDraft => ({ title: '', sample: '', name: '', at: '', location: '', density: '', temperature: '', instrument: '', calibration: '', modelBasis: '', source: '', revision: '', readings: [{ rate: '', stress: '' }, { rate: '', stress: '' }], reason: '' })

export default function IntegratedCirculationWorkspace({ wellId, wellbore }: { wellId: string; wellbore: string }) {
  const { locale } = useI18n(); const tr = (en: string, fa: string) => locale === 'fa' ? fa : en
  const qc = useQueryClient()
  const architectures = useQuery({ queryKey: ['well-architectures', wellId, wellbore], queryFn: ({ signal }) => drillingApi.listArchitectures(wellId, wellbore, signal) })
  const sources = useQuery({ queryKey: ['circulation-sources', wellId, wellbore], queryFn: ({ signal }) => drillingApi.listCirculationSources(wellId, wellbore, signal) })
  const surveys = useQuery({ queryKey: ['circulation-surveys', wellId], queryFn: ({ signal }) => drillingApi.listSurveys(wellId, signal) })
  const [sample, setSample] = useState<SampleDraft>(blankSample)
  const [editingFluid, setEditingFluid] = useState('')
  const [architectureId, setArchitectureId] = useState('')
  const [pipe, setPipe] = useState(''); const [annulus, setAnnulus] = useState('')
  const [assemblyTitle, setAssemblyTitle] = useState(''); const [continuity, setContinuity] = useState(''); const [bores, setBores] = useState(''); const [concentric, setConcentric] = useState('')
  const [fluidId, setFluidId] = useState(''); const [assemblyId, setAssemblyId] = useState(''); const [surveyId, setSurveyId] = useState('')
  const [title, setTitle] = useState(''); const [bit, setBit] = useState(''); const [flow, setFlow] = useState(''); const [tfa, setTfa] = useState(''); const [cd, setCd] = useState(''); const [surface, setSurface] = useState(''); const [basis, setBasis] = useState('')
  const [error, setError] = useState('')
  const items = sources.data?.items ?? []; const fluids = items.filter(x => x.artifact.kind === 'fluid_sample'); const assemblies = items.filter(x => x.artifact.kind === 'tubular_assembly'); const scenarios = items.filter(x => x.artifact.kind === 'circulation_scenario')
  const architecture = architectures.data?.items.find(x => x.artifact.id === architectureId && x.version.payload.physical_inputs)
  const components = rows(architecture?.version.payload.physical_inputs?.components)
  const strings = [...new Set(components.filter(x => ['drillpipe', 'hwdp', 'drillcollar'].includes(String(x.kind))).map(x => String(x.string_id)))]
  const selectedComponents = useMemo(() => components.filter(x => x.string_id === pipe).sort((a, b) => Number(a.from_depth_si) - Number(b.from_depth_si)), [architecture, pipe]) // eslint-disable-line react-hooks/exhaustive-deps
  const fluid = fluids.find(x => x.artifact.id === fluidId); const assembly = assemblies.find(x => x.artifact.id === assemblyId)
  const refresh = () => qc.invalidateQueries({ queryKey: ['circulation-sources', wellId, wellbore] })
  const saveFluid = useMutation({ mutationFn: () => {
    if (!/(Z|[+-]\d{2}:\d{2})$/i.test(sample.at)) throw new Error('A sample timestamp with explicit timezone is required')
    const payload = { sample_id: sample.sample, fluid_name: sample.name, sampled_at: new Date(sample.at).toISOString(), sampling_location: sample.location, density_si: num(sample.density), temperature_k: num(sample.temperature), instrument: sample.instrument, calibration_basis: sample.calibration, newtonian_model_basis: sample.modelBasis, source_reference: sample.source, source_revision: sample.revision, readings: sample.readings.map(r => ({ shear_rate_per_s: num(r.rate), shear_stress_pa: num(r.stress) })) }
    if (editingFluid) { const current = fluids.find(x => x.artifact.id === editingFluid); if (!current) throw new Error('Source revision unavailable'); return drillingApi.reviseCirculationSource(editingFluid, { expected_current_version: current.version.version, change_reason: sample.reason, fluid: payload }) }
    return drillingApi.createCirculationSource(wellId, { title: sample.title, wellbore_id: wellbore, kind: 'fluid_sample', fluid: payload })
  }, onSuccess: result => { setFluidId(result.artifact.id); setEditingFluid(''); setSample(blankSample()); setError(''); void refresh() }, onError: e => setError(e instanceof Error ? e.message : String(e)) })
  const saveAssembly = useMutation({ mutationFn: () => {
    if (!architecture) throw new Error('Select a current physical architecture')
    return drillingApi.createCirculationSource(wellId, { title: assemblyTitle, wellbore_id: wellbore, kind: 'tubular_assembly', assembly: { architecture_id: architecture.artifact.id, architecture_revision_id: architecture.version.id, pipe_string_id: pipe, ordered_component_ids: selectedComponents.map(x => x.component_id), return_annulus_id: annulus, continuity_basis: continuity, uniform_bores_basis: bores, concentric_basis: concentric } })
  }, onSuccess: result => { setAssemblyId(result.artifact.id); setError(''); void refresh() }, onError: e => setError(e instanceof Error ? e.message : String(e)) })
  const calculate = useMutation({ mutationFn: () => {
    if (!fluid || !assembly || !surveyId) throw new Error('Select exact current fluid, assembly and survey revisions')
    return drillingApi.createCirculationScenario(wellId, { title, wellbore_id: wellbore, assembly_id: assembly.artifact.id, assembly_revision_id: assembly.version.id, fluid_id: fluid.artifact.id, fluid_revision_id: fluid.version.id, trajectory_id: surveyId, bit_md_si: num(bit), flow_rate_si: num(flow), total_flow_area_si: num(tfa), discharge_coefficient: num(cd), surface_loss_si: num(surface), input_basis: basis })
  }, onSuccess: () => { setError(''); void refresh() }, onError: e => setError(e instanceof Error ? e.message : String(e)) })
  function editSample(item: CirculationSourceRecord) {
    const f = obj(item.version.payload.fluid)
    setEditingFluid(item.artifact.id); setSample({ title: item.artifact.title, sample: String(f.sample_id ?? ''), name: String(f.fluid_name ?? ''), at: String(f.sampled_at ?? ''), location: String(f.sampling_location ?? ''), density: String(f.density_si ?? ''), temperature: String(f.temperature_k ?? ''), instrument: String(f.instrument ?? ''), calibration: String(f.calibration_basis ?? ''), modelBasis: String(f.newtonian_model_basis ?? ''), source: String(f.source_reference ?? ''), revision: String(f.source_revision ?? ''), readings: rows(f.readings).map(r => ({ rate: String(r.shear_rate_per_s), stress: String(r.shear_stress_pa) })), reason: '' })
  }
  const field = (label: string, value: string, set: (s: string) => void) => <Field label={label}><input className={cls} value={value} onChange={e => set(e.target.value)} /></Field>
  return <Card title={tr('Integrated circulation screening', 'غربالگری یکپارچه گردش')} subtitle={tr('Exact persisted inputs; a limited laminar Newtonian model, not an approved operating envelope.', 'ورودی‌های دقیق ذخیره‌شده؛ مدل محدود نیوتنی آرام، نه محدوده عملیاتی تأییدشده.')}>
    <p role="note" className="text-xs">{tr('Only one explicitly connected concentric return annulus and uniform straight bores are supported. Turbulence, non-Newtonian fluid, motors, tool joints, eccentricity and downhole temperature correction are not modeled.', 'فقط یک فضای برگشتی متحدالمرکز با اتصال صریح و لوله یکنواخت پشتیبانی می‌شود. تلاطم، سیال غیرنیوتنی، موتور، اتصال، خروج از مرکز و تصحیح دمای چاه مدل نشده‌اند.')}</p>
    {(sources.error || architectures.error || surveys.error) && <ErrorState error={sources.error ?? architectures.error ?? surveys.error} />}{error && <p role="alert">{error}</p>}
    <fieldset className="my-3 space-y-2 rounded border p-3"><legend>{tr('1. Fluid sample and measured rheology', '۱. نمونه سیال و رئولوژی اندازه‌گیری‌شده')}</legend>
      <Field label={tr('Edit existing fluid revision', 'ویرایش نسخه سیال')}><select className={cls} value={editingFluid} onChange={e => { const item = fluids.find(x => x.artifact.id === e.target.value); if (item) editSample(item); else { setEditingFluid(''); setSample(blankSample()) } }}><option value="">{tr('New sample', 'نمونه جدید')}</option>{fluids.map(x => <option key={x.artifact.id} value={x.artifact.id}>{x.artifact.title} · v{x.version.version}</option>)}</select></Field>
      <div className="grid gap-2 md:grid-cols-3">{([['title', 'Sample record title', 'عنوان رکورد نمونه'], ['sample', 'Sample identity', 'شناسه نمونه'], ['name', 'Fluid name', 'نام سیال'], ['at', 'Sample timestamp (ISO with timezone)', 'زمان نمونه (ISO با منطقه زمانی)'], ['location', 'Sampling location', 'مکان نمونه‌گیری'], ['density', 'Density (kg/m³)', 'چگالی (kg/m³)'], ['temperature', 'Sample temperature (K)', 'دمای نمونه (K)'], ['instrument', 'Measurement instrument', 'ابزار اندازه‌گیری'], ['calibration', 'Calibration basis', 'مبنای کالیبراسیون'], ['modelBasis', 'Basis for Newtonian model', 'مبنای مدل نیوتنی'], ['source', 'Declared source reference', 'مرجع منبع اظهاری'], ['revision', 'Source revision', 'نسخه منبع']] as const).map(([key, en, fa]) => <div key={key}>{field(tr(en, fa), sample[key], value => setSample({ ...sample, [key]: value }))}</div>)}</div>
      {sample.readings.map((reading, index) => <div className="grid gap-2 md:grid-cols-2" key={index}>{field(`${tr('Shear rate (1/s)', 'نرخ برش (1/s)')} ${index + 1}`, reading.rate, value => setSample({ ...sample, readings: sample.readings.map((r, i) => i === index ? { ...r, rate: value } : r) }))}{field(`${tr('Shear stress (Pa)', 'تنش برشی (Pa)')} ${index + 1}`, reading.stress, value => setSample({ ...sample, readings: sample.readings.map((r, i) => i === index ? { ...r, stress: value } : r) }))}</div>)}
      <Button onClick={() => setSample({ ...sample, readings: [...sample.readings, { rate: '', stress: '' }] })}>{tr('Add reading', 'افزودن قرائت')}</Button>
      {editingFluid && field(tr('Fluid revision reason', 'دلیل نسخه سیال'), sample.reason, value => setSample({ ...sample, reason: value }))}
      <Button onClick={() => saveFluid.mutate()} disabled={saveFluid.isPending}>{editingFluid ? tr('Save new fluid revision', 'ذخیره نسخه جدید سیال') : tr('Save fluid sample', 'ذخیره نمونه سیال')}</Button>
      {fluid && <p dir="ltr">{tr('Selected fit', 'برازش انتخابی')}: μ {display(obj(fluid.version.payload.fit).viscosity_si)} Pa·s · RMSE {display(obj(fluid.version.payload.fit).rmse_pa)} Pa · {fluid.version.id}</p>}
    </fieldset>
    <fieldset className="my-3 space-y-2 rounded border p-3"><legend>{tr('2. Ordered assembly and return path', '۲. مجموعه مرتب و مسیر برگشت')}</legend>
      <Field label={tr('Physical architecture revision', 'نسخه ساختار فیزیکی')}><select className={cls} value={architectureId} onChange={e => { setArchitectureId(e.target.value); setPipe(''); setAnnulus('') }}><option value="">{tr('Select', 'انتخاب')}</option>{architectures.data?.items.filter(x => x.version.payload.physical_inputs).map(x => <option key={x.artifact.id} value={x.artifact.id} disabled={x.changed_sources.length > 0}>{x.artifact.title} · v{x.version.version} · {x.version.id}</option>)}</select></Field>
      <Field label={tr('Circulating string', 'رشته گردش')}><select className={cls} value={pipe} onChange={e => setPipe(e.target.value)}><option value="">{tr('Select', 'انتخاب')}</option>{strings.map(x => <option key={x}>{x}</option>)}</select></Field>
      <ul className="text-xs">{selectedComponents.map(x => <li key={String(x.component_id)} dir="auto">{String(x.component_id)} · {String(x.kind)} · {String(x.from_depth_si)}–{String(x.to_depth_si)} m MD · OD {String(x.od_si)} · ID {String(x.id_si)} · {String(x.source_reference ?? tr('source not declared', 'منبع اعلام نشده'))}</li>)}</ul>
      {field(tr('Exact return annulus ID', 'شناسه دقیق فضای برگشت'), annulus, setAnnulus)}{field(tr('Assembly title', 'عنوان مجموعه'), assemblyTitle, setAssemblyTitle)}{field(tr('Continuity declaration and basis', 'اظهار اتصال و مبنا'), continuity, setContinuity)}{field(tr('Uniform bore declaration and basis', 'اظهار سوراخ یکنواخت و مبنا'), bores, setBores)}{field(tr('Concentric geometry declaration and basis', 'اظهار هندسه متحدالمرکز و مبنا'), concentric, setConcentric)}
      <Button disabled={!architecture || !selectedComponents.length || saveAssembly.isPending} onClick={() => saveAssembly.mutate()}>{tr('Save assembly revision', 'ذخیره نسخه مجموعه')}</Button>
    </fieldset>
    <fieldset className="my-3 space-y-2 rounded border p-3"><legend>{tr('3. Exact sources and scenario', '۳. منابع دقیق و سناریو')}</legend>
      <Field label={tr('Fluid sample revision', 'نسخه نمونه سیال')}><select className={cls} value={fluidId} onChange={e => setFluidId(e.target.value)}><option value="">{tr('Select', 'انتخاب')}</option>{fluids.map(x => <option key={x.artifact.id} value={x.artifact.id}>{x.artifact.title} · v{x.version.version} · {x.version.id}</option>)}</select></Field>
      <Field label={tr('Tubular assembly revision', 'نسخه مجموعه لوله')}><select className={cls} value={assemblyId} onChange={e => setAssemblyId(e.target.value)}><option value="">{tr('Select', 'انتخاب')}</option>{assemblies.map(x => <option key={x.artifact.id} value={x.artifact.id}>{x.artifact.title} · v{x.version.version} · {x.version.id}</option>)}</select></Field>
      <Field label={tr('Trajectory revision', 'نسخه مسیر چاه')}><select className={cls} value={surveyId} onChange={e => setSurveyId(e.target.value)}><option value="">{tr('Select', 'انتخاب')}</option>{surveys.data?.items.filter(x => x.wellbore_id === wellbore && x.is_current && x.engine_run_id && x.datum !== 'unknown').map(x => <option key={x.id} value={x.id}>{x.name} · v{x.version} · {x.datum} · {x.id}</option>)}</select></Field>
      <div className="grid gap-2 md:grid-cols-3">{field(tr('Scenario title', 'عنوان سناریو'), title, setTitle)}{field(tr('Bit MD (m)', 'عمق مته MD (m)'), bit, setBit)}{field(tr('Flow rate (m³/s)', 'دبی (m³/s)'), flow, setFlow)}{field(tr('Declared total nozzle flow area (m²)', 'سطح کل نازل اظهاری (m²)'), tfa, setTfa)}{field(tr('Declared discharge coefficient', 'ضریب تخلیه اظهاری'), cd, setCd)}{field(tr('Declared surface loss (Pa)', 'افت سطحی اظهاری (Pa)'), surface, setSurface)}{field(tr('Flow and nozzle input basis', 'مبنای ورودی دبی و نازل'), basis, setBasis)}</div>
      <Button disabled={calculate.isPending || !fluid || !assembly || !surveyId} onClick={() => calculate.mutate()}>{tr('Calculate and save scenario', 'محاسبه و ذخیره سناریو')}</Button>
    </fieldset>
    <section aria-label={tr('Saved circulation scenarios', 'سناریوهای گردش ذخیره‌شده')}><h3>{tr('4. Saved scenarios and source status', '۴. سناریوهای ذخیره‌شده و وضعیت منابع')}</h3>{scenarios.length === 0 && <p>{tr('No saved scenarios.', 'سناریوی ذخیره‌شده‌ای وجود ندارد.')}</p>}
      {scenarios.map(item => <Scenario key={item.version.id} item={item} tr={tr} />)}
    </section>
  </Card>
}

function Scenario({ item, tr }: { item: CirculationSourceRecord; tr: (en: string, fa: string) => string }) {
  const run = item.runs?.[0]; const output = obj(run?.outputs); const profile = rows(output.pressure_profile); const intervals = rows(output.intervals)
  return <div className="my-2 space-y-2 rounded border p-3 text-xs"><h4>{item.artifact.title} · {item.version.id}</h4><p role={item.changed_sources?.length ? 'alert' : 'status'}>{item.changed_sources?.length ? `${tr('Stale or unverified', 'قدیمی یا تأییدنشده')}: ${item.changed_sources.join(', ')}` : tr('Source revisions current; this is not approval.', 'نسخه‌های منابع جاری‌اند؛ این تأیید نیست.')}</p>
    {run && <><p dir="ltr">{run.id} · {run.engine_key} v{run.engine_version} · input {run.inputs_hash} · output {run.outputs_hash}</p><p dir="ltr">{tr('Pipe', 'لوله')}: {display(output.pipe_loss_si)} Pa · {tr('Annulus', 'حلقوی')}: {display(output.annular_loss_si)} Pa · {tr('Bit', 'مته')}: {display(output.bit_loss_si)} Pa · {tr('Surface', 'سطح')}: {display(output.surface_loss_si)} Pa · {tr('Total', 'کل')}: {display(output.circulation_pressure_si)} Pa</p>
      <div className="overflow-x-auto"><table aria-label={tr('Pressure and ECD profile', 'پروفایل فشار و ECD')} className="w-full text-start"><thead><tr>{[tr('MD m', 'عمق MD (m)'), tr('TVD m', 'عمق TVD (m)'), tr('Hydrostatic Pa', 'فشار هیدروستاتیک (Pa)'), tr('Annular friction Pa', 'افت اصطکاک حلقوی (Pa)'), tr('Annular pressure Pa', 'فشار حلقوی (Pa)'), 'ECD kg/m³'].map(x => <th key={x}>{x}</th>)}</tr></thead><tbody>{profile.map((p, i) => <tr key={i}>{['md_si', 'tvd_si', 'hydrostatic_si', 'annular_friction_si', 'annular_pressure_si', 'ecd_si'].map(k => <td key={k} dir="ltr">{display(p[k])}</td>)}</tr>)}</tbody></table></div>
      <div className="overflow-x-auto"><table aria-label={tr('Circulation intervals', 'بازه‌های گردش')} className="w-full text-start"><thead><tr>{[tr('MD m', 'عمق MD (m)'), tr('Component', 'جزء'), tr('Annulus', 'فضای حلقوی'), tr('Pipe m/s', 'سرعت لوله (m/s)'), tr('Annulus m/s', 'سرعت حلقوی (m/s)'), tr('Pipe Re', 'رینولدز لوله'), tr('Annulus Re screen', 'غربالگری رینولدز حلقوی'), tr('Pipe loss Pa', 'افت لوله (Pa)'), tr('Annulus loss Pa', 'افت حلقوی (Pa)')].map(x => <th key={x}>{x}</th>)}</tr></thead><tbody>{intervals.map((p, i) => <tr key={i}><td dir="ltr">{display(p.from_md_si)}–{display(p.to_md_si)}</td><td>{String(p.pipe_component_id)}</td><td>{String(p.annulus_id)}</td>{['pipe_velocity_si', 'annular_velocity_si', 'pipe_reynolds', 'annular_reynolds_screen', 'pipe_loss_si', 'annular_loss_si'].map(k => <td key={k} dir="ltr">{display(p[k])}</td>)}</tr>)}</tbody></table></div>
      <p dir="ltr">{JSON.stringify(item.version.payload.fluid)} · {JSON.stringify(item.version.payload.assembly)} · {JSON.stringify(item.version.payload.architecture)} · {JSON.stringify(item.version.payload.trajectory)}</p><ul>{[...run.assumptions, ...run.limitations, ...run.warnings].map(x => <li key={x}>{x}</li>)}</ul></>}
  </div>
}
