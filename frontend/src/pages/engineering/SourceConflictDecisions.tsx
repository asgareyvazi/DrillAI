/** Explicit, revisioned reconciliation of one persisted section conflict at a time. */
import { useState } from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import { drillingApi } from '../../api/endpoints'
import type { EngineeringProductVersion, WellSection } from '../../api/types'
import { Button, Card, ErrorState, Field } from '../../components/common'
import { useI18n } from '../../i18n'

type Decision = 'observation' | 'master' | 'replacement' | 'unresolved'
type Conflict = { sectionId: string; name: string; field: string; value: Record<string, unknown> }
const fields: Record<string, keyof WellSection> = { hole_diameter: 'hole_diameter_si', planned_md_from: 'planned_top_md_si', planned_md_to: 'planned_bottom_md_si', mud_density_min: 'mud_weight_min_si', mud_density_max: 'mud_weight_max_si' }
const record = (x: unknown): Record<string, unknown> => x && typeof x === 'object' && !Array.isArray(x) ? x as Record<string, unknown> : {}
const array = (x: unknown): Record<string, unknown>[] => Array.isArray(x) ? x.map(record) : []
const control = 'w-full rounded border border-graphite-300 bg-white px-2 py-1.5 text-sm dark:border-graphite-700 dark:bg-graphite-950'

export default function SourceConflictDecisions({ artifactId, wellboreId, version, current, onSaved }: { artifactId: string; wellboreId: string | null; version: EngineeringProductVersion; current: boolean; onSaved: (versionId: string) => Promise<void> }) {
  const { locale } = useI18n()
  const tr = (en: string, fa: string) => locale === 'fa' ? fa : en
  const conflicts: Conflict[] = array(version.payload.sections).flatMap(section => Object.keys(fields).flatMap(field => {
    const value = record(section[field])
    return value.state === 'conflicting' && section.section_id ? [{ sectionId: String(section.section_id), name: String(section.name), field, value }] : []
  }))
  const sections = useQuery({ queryKey: ['source-decision-sections', wellboreId], queryFn: ({ signal }) => drillingApi.listSections(wellboreId!, signal), enabled: Boolean(wellboreId && conflicts.length) })
  const [chosen, setChosen] = useState('')
  const [decision, setDecision] = useState<Decision>('unresolved')
  const [observationIndex, setObservationIndex] = useState('')
  const [replacement, setReplacement] = useState('')
  const [unit, setUnit] = useState('')
  const [reason, setReason] = useState('')
  const selected = conflicts.find(item => `${item.sectionId}:${item.field}` === chosen)
  const master = sections.data?.items.find(item => item.id === selected?.sectionId)
  const masterKey = selected ? fields[selected.field] : undefined
  const masterValue = master && masterKey ? master[masterKey] : null
  const masterNumber = typeof masterValue === 'number' ? masterValue : null
  const observations = array(selected?.value.observations)
  const mutation = useMutation({
    mutationFn: () => {
      if (!selected || !master || !reason.trim()) throw new Error(tr('Select a conflict and enter a reason.', 'تعارض را انتخاب و دلیل را وارد کنید.'))
      if (decision === 'observation' && observationIndex === '') throw new Error(tr('Select an observation.', 'یک مشاهده انتخاب کنید.'))
      if (decision === 'replacement' && (!replacement.trim() || !unit.trim() || !Number.isFinite(Number(replacement)))) throw new Error(tr('Enter a finite replacement and its unit.', 'مقدار محدود و واحد جایگزین را وارد کنید.'))
      return drillingApi.reconcileProgramSource(artifactId, { expected_current_version: version.version, section_id: selected.sectionId, field: selected.field, decision, reason: reason.trim(), expected_master_value_si: masterNumber, ...(decision === 'observation' ? { observation_index: Number(observationIndex) } : {}), ...(decision === 'replacement' ? { replacement_value: Number(replacement), replacement_unit: unit.trim() } : {}) })
    },
    onSuccess: async result => { setChosen(''); setReason(''); await onSaved(result.version.id) },
  })
  if (!conflicts.length) return null
  return <Card title={tr('Field-level source decisions', 'تصمیم‌گیری منابع در سطح فیلد')}>
    <p className="text-xs">{tr('Compare observations and current master data. A decision creates an unapproved revision; it does not refresh source snapshots or calculate engineering results.', 'مشاهدات و داده اصلی جاری را مقایسه کنید. تصمیم نسخه تأییدنشده ایجاد می‌کند و منابع یا محاسبات را بازآوری نمی‌کند.')}</p>
    {!current && <p role="alert">{tr('Historical revision: decisions are only available on the current revision.', 'نسخه تاریخی: تصمیم فقط برای نسخه جاری ممکن است.')}</p>}
    <Field label={tr('Conflicting field', 'فیلد متعارض')}><select className={control} value={chosen} onChange={e => { setChosen(e.target.value); setObservationIndex('') }}><option value="">{tr('Select', 'انتخاب')}</option>{conflicts.map(item => <option key={`${item.sectionId}:${item.field}`} value={`${item.sectionId}:${item.field}`}>{item.name} · {item.field} · {item.sectionId}</option>)}</select></Field>
    {selected && <div className="space-y-2 text-xs"><p>{tr('Conflict reason', 'دلیل تعارض')}: {String(selected.value.reason ?? '')}</p><ol>{observations.map((item, i) => <li key={i} dir="auto">#{i + 1}: {String(item.value)} {String(item.unit)} · SI {String(item.value_si)} {String(item.canonical_unit)} · {String(item.source_kind)} · {String(item.source_ref ?? tr('no reference', 'بدون مرجع'))}</li>)}</ol><p>{tr('Current master', 'داده اصلی جاری')}: {sections.isLoading ? tr('Loading', 'در حال بارگذاری') : master ? masterNumber === null ? tr('Unknown', 'نامشخص') : `${masterNumber} ${selected.field.startsWith('mud_') ? 'kg/m³' : 'm'} · ${master.id}` : tr('Unavailable', 'در دسترس نیست')}</p>
      <Field label={tr('Decision', 'تصمیم')}><select className={control} value={decision} onChange={e => setDecision(e.target.value as Decision)}><option value="unresolved">{tr('Keep unresolved', 'حل‌نشده بماند')}</option><option value="observation">{tr('Select an observation', 'انتخاب مشاهده')}</option><option value="master">{tr('Select current master', 'انتخاب داده اصلی')}</option><option value="replacement">{tr('Enter replacement', 'ورود جایگزین')}</option></select></Field>
      {decision === 'observation' && <Field label={tr('Observation', 'مشاهده')}><select className={control} value={observationIndex} onChange={e => setObservationIndex(e.target.value)}><option value="">{tr('Select', 'انتخاب')}</option>{observations.map((item, i) => <option key={i} value={i}>#{i + 1} · {String(item.value)} {String(item.unit)} · {String(item.source_kind)}</option>)}</select></Field>}
      {decision === 'replacement' && <><Field label={tr('Replacement value', 'مقدار جایگزین')}><input className={control} type="number" value={replacement} onChange={e => setReplacement(e.target.value)} /></Field><Field label={tr('Replacement unit', 'واحد جایگزین')}><input className={control} value={unit} onChange={e => setUnit(e.target.value)} /></Field></>}
      <Field label={tr('Reason for decision', 'دلیل تصمیم')}><textarea className={control} value={reason} onChange={e => setReason(e.target.value)} /></Field>
      {mutation.error && <ErrorState error={mutation.error} />}
      <Button disabled={!current || !master || !reason.trim() || mutation.isPending || (decision === 'master' && masterNumber === null)} onClick={() => mutation.mutate()}>{tr('Record decision as new revision', 'ثبت تصمیم در نسخه جدید')}</Button>
    </div>}
  </Card>
}
