/** Create a project without fabricating optional project metadata. */
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { drillingApi } from '../../api/endpoints'
import type { Project } from '../../api/types'
import { Button, ErrorState } from '../../components/common'
import { useActionGate } from '../../hooks/useActionGate'
import { useI18n } from '../../i18n'

export function ProjectCreateForm({ onCreated }: { onCreated?: (project: Project) => void }) {
  const { t } = useI18n()
  const client = useQueryClient()
  const gate = useActionGate('project.create')
  const [name, setName] = useState('')
  const [key, setKey] = useState(() => `ui-project-create-${crypto.randomUUID()}`)
  const create = useMutation({
    mutationFn: () => drillingApi.createProject({ name: name.trim() }, key),
    onSuccess: (project) => {
      void client.invalidateQueries({ queryKey: ['projects'] })
      setName('')
      setKey(`ui-project-create-${crypto.randomUUID()}`)
      onCreated?.(project)
    },
  })
  const allowed = Boolean(name.trim()) && !create.isPending && !gate.suggestDisabled
  return (
    <form data-testid="project-create-form" onSubmit={(event) => { event.preventDefault(); if (allowed) create.mutate() }} className="space-y-3">
      <p className="text-sm text-graphite-600 dark:text-graphite-300">{t('master.firstProjectHint')}</p>
      <label htmlFor="project-create-name" className="block text-sm">{t('master.projectName')}</label>
      <input id="project-create-name" data-testid="project-create-name" value={name} maxLength={200} disabled={create.isPending}
        onChange={(event) => { setName(event.target.value); setKey(`ui-project-create-${crypto.randomUUID()}`) }}
        className="w-full rounded border border-graphite-300 bg-white px-2 py-1.5 text-sm dark:border-graphite-700 dark:bg-graphite-900" />
      {create.error && <ErrorState error={create.error} />}
      <div className="flex items-center gap-2">
        <Button type="submit" variant="primary" disabled={!allowed} title={gate.reason || undefined} data-testid="project-create-submit">
          {create.isPending ? t('master.creating') : t('master.createProject')}
        </Button>
        {gate.suggestDisabled && gate.reason && <span className="text-xs">{gate.reason}</span>}
      </div>
    </form>
  )
}
