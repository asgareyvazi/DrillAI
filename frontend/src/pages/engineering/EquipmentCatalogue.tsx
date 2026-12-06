import { useState } from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import { drillingApi, type CirculationSourceRecord } from '../../api/endpoints'
import { Button, Field } from '../../components/common'
import { useI18n } from '../../i18n'

const cls = 'w-full rounded border border-graphite-300 bg-white px-2 py-1.5 text-sm dark:border-graphite-700 dark:bg-graphite-950'
type Draft = { title: string; category: string; product: string; manufacturer: string; family: string; od: string; id: string; length: string; connection: string; grade: string; mass: string; source: string; revision: string; sha: string; date: string; reason: string }
const blank = (): Draft => ({ title: '', category: 'drillpipe', product: '', manufacturer: '', family: '', od: '', id: '', length: '', connection: '', grade: '', mass: '', source: '', revision: '', sha: '', date: '', reason: '' })
const object = (value: unknown): Record<string, unknown> => value && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : {}
const requiredNumber = (value: string): number => { if (!value.trim() || !Number.isFinite(Number(value))) throw new Error('A required numeric field is missing or invalid.'); return Number(value) }
const optionalNumber = (value: string) => value.trim() ? requiredNumber(value) : null
const text = (value: unknown) => value == null ? '' : String(value)

export default function EquipmentCatalogue({ wellId, wellbore, items, refresh }: { wellId: string; wellbore: string; items: CirculationSourceRecord[]; refresh: () => void }) {
  const { locale } = useI18n(); const tr = (en: string, fa: string) => locale === 'fa' ? fa : en
  const [selected, setSelected] = useState(''); const [draft, setDraft] = useState<Draft>(blank); const [error, setError] = useState('')
  const history = useQuery({ queryKey: ['circulation-source-history', selected], queryFn: ({ signal }) => drillingApi.circulationSourceHistory(selected, signal), enabled: Boolean(selected) })
  const mutation = useMutation({ mutationFn: () => {
    const equipment = { category: draft.category, product_identifier: draft.product, manufacturer: draft.manufacturer || null, product_family: draft.family || null,
      od_si: requiredNumber(draft.od), id_si: optionalNumber(draft.id), nominal_length_si: optionalNumber(draft.length), connection: draft.connection || null,
      grade: draft.grade || null, linear_mass_si: optionalNumber(draft.mass), source_reference: draft.source, source_revision: draft.revision,
      source_sha256: draft.sha || null, retrieval_date: draft.date || null, provenance: 'user_declared_unverified' }
    if (selected) { const current = items.find(item => item.artifact.id === selected); if (!current) throw new Error('The selected catalogue item is unavailable.'); return drillingApi.reviseCirculationSource(selected, { expected_current_version: current.version.version, change_reason: draft.reason, equipment }) }
    return drillingApi.createCirculationSource(wellId, { title: draft.title, wellbore_id: wellbore, kind: 'equipment_item', equipment })
  }, onSuccess: () => { setSelected(''); setDraft(blank()); setError(''); refresh() }, onError: e => setError(e instanceof Error ? e.message : String(e)) })
  function load(id: string) {
    const item = items.find(x => x.artifact.id === id); setSelected(id)
    if (!item) { setDraft(blank()); return }
    const x = object(item.version.payload.equipment)
    setDraft({ title: item.artifact.title, category: text(x.category), product: text(x.product_identifier), manufacturer: text(x.manufacturer), family: text(x.product_family), od: text(x.od_si), id: text(x.id_si), length: text(x.nominal_length_si), connection: text(x.connection), grade: text(x.grade), mass: text(x.linear_mass_si), source: text(x.source_reference), revision: text(x.source_revision), sha: text(x.source_sha256), date: text(x.retrieval_date), reason: '' })
  }
  const field = (key: keyof Draft, en: string, fa: string) => <Field label={tr(en, fa)}><input className={cls} value={draft[key]} onChange={e => setDraft({ ...draft, [key]: e.target.value })} /></Field>
  return <fieldset className="my-3 space-y-2 rounded border p-3"><legend>{tr('User-declared equipment catalogue', 'فهرست تجهیزات اظهاری کاربر')}</legend>
    <p className="text-xs">{tr('All records and source hashes are user-declared and unverified. OD and ID describe an envelope only; they do not define tool internals. Ratings, connection compatibility and tool restrictions are not calculated. A catalogue record does not establish vendor approval.', 'همه رکوردها و هش‌های منبع اظهاری و تأییدنشده‌اند. قطرها فقط پوش فیزیکی هستند و مسیر داخلی ابزار را تعریف نمی‌کنند. ظرفیت‌ها، سازگاری اتصال و محدودیت ابزار محاسبه نمی‌شوند. رکورد فهرست به معنی تأیید سازنده نیست.')}</p>
    <Field label={tr('Catalogue item to revise', 'رکورد فهرست برای ویرایش')}><select className={cls} value={selected} onChange={e => load(e.target.value)}><option value="">{tr('New catalogue item', 'رکورد جدید فهرست')}</option>{items.map(item => <option key={item.artifact.id} value={item.artifact.id}>{item.artifact.title} · v{item.version.version}</option>)}</select></Field>
    <div className="grid gap-2 md:grid-cols-3">
      {!selected && field('title', 'Catalogue title', 'عنوان فهرست')}
      <Field label={tr('Equipment category', 'دسته تجهیزات')}><select className={cls} value={draft.category} onChange={e => setDraft({ ...draft, category: e.target.value })}>{['drillpipe', 'hwdp', 'drillcollar', 'casing', 'liner', 'tieback', 'riser', 'tubing', 'bha', 'nonmagnetic_collar', 'tool_joint', 'stabilizer', 'sub', 'crossover', 'jar', 'reamer', 'hole_opener', 'mud_motor', 'rss', 'mwd', 'lwd', 'float_valve', 'bit', 'other'].map(k => <option key={k}>{k}</option>)}</select></Field>
      {field('product', 'Product identifier', 'شناسه محصول')}{field('manufacturer', 'Manufacturer (optional)', 'سازنده (اختیاری)')}{field('family', 'Product family (optional)', 'خانواده محصول (اختیاری)')}
      {field('od', 'Catalogue OD (m)', 'قطر خارجی فهرست (m)')}{field('id', 'Catalogue envelope ID (m; required for tubulars)', 'قطر داخلی پوش فهرست (m؛ الزامی برای لوله)' )}{field('length', 'Nominal item length (m; optional)', 'طول اسمی قلم (m؛ اختیاری)')}
      {field('connection', 'Connection (optional)', 'اتصال (اختیاری)')}{field('grade', 'Grade (optional)', 'گرید (اختیاری)')}{field('mass', 'Linear mass (kg/m; optional)', 'جرم خطی (kg/m؛ اختیاری)')}
      {field('source', 'Equipment declared source reference', 'مرجع منبع اظهاری تجهیزات')}{field('revision', 'Equipment declared source revision', 'نسخه منبع اظهاری تجهیزات')}{field('sha', 'Declared source SHA-256 (optional)', 'هش SHA-256 منبع اظهاری (اختیاری)')}{field('date', 'Source retrieval date YYYY-MM-DD (optional)', 'تاریخ دریافت منبع YYYY-MM-DD (اختیاری)')}
      {selected && field('reason', 'Catalogue revision reason', 'دلیل نسخه فهرست')}
    </div>
    {error && <p role="alert">{error}</p>}
    <Button disabled={mutation.isPending} onClick={() => mutation.mutate()}>{selected ? tr('Save catalogue revision', 'ذخیره نسخه فهرست') : tr('Save catalogue item', 'ذخیره رکورد فهرست')}</Button>
    {selected && history.data && <div><h4>{tr('Catalogue revision history', 'تاریخچه نسخه فهرست')}</h4><ul>{history.data.items.map(item => <li key={item.version.id} dir="ltr">v{item.version.version} · {item.version.id} · {item.version.state} · {item.version.content_hash}</li>)}</ul></div>}
  </fieldset>
}
