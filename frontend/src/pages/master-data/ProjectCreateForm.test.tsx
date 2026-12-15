import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { I18nProvider } from '../../i18n'
import { drillingApi } from '../../api/endpoints'
import { useActionGate } from '../../hooks/useActionGate'
import { ProjectCreateForm } from './ProjectCreateForm'

vi.mock('../../api/endpoints', () => ({ drillingApi: { createProject: vi.fn() } }))
vi.mock('../../hooks/useActionGate', () => ({ useActionGate: vi.fn() }))

function renderForm(onCreated = vi.fn()) {
  const client = new QueryClient({ defaultOptions: { mutations: { retry: false } } })
  render(<QueryClientProvider client={client}><I18nProvider><ProjectCreateForm onCreated={onCreated} /></I18nProvider></QueryClientProvider>)
  return onCreated
}

beforeEach(() => {
  vi.clearAllMocks()
  vi.mocked(useActionGate).mockReturnValue({ state: 'ready', suggestDisabled: false, reason: '', ceiling: 'L4', level: 'L2' })
})

describe('first project', () => {
  it('creates only a named project, using the same idempotency key after a failed attempt', async () => {
    vi.mocked(drillingApi.createProject).mockRejectedValueOnce(new Error('offline')).mockResolvedValueOnce({ id: 'p1', name: 'Example' } as never)
    const done = renderForm()
    const submit = screen.getByTestId('project-create-submit')
    expect(submit).toBeDisabled()
    await userEvent.type(screen.getByTestId('project-create-name'), ' Example ')
    await userEvent.click(submit)
    await screen.findByTestId('error-state')
    await userEvent.click(submit)
    await waitFor(() => expect(done).toHaveBeenCalledWith(expect.objectContaining({ id: 'p1' })))
    expect(drillingApi.createProject).toHaveBeenCalledTimes(2)
    const [first, second] = vi.mocked(drillingApi.createProject).mock.calls
    if (!first || !second) throw new Error('Expected two create attempts')
    expect(first[0]).toEqual({ name: 'Example' })
    expect(first[1]).toBeTruthy()
    expect(first[1]).toBe(second[1])
  })
  it('fails closed when authorization cannot be determined', async () => {
    vi.mocked(useActionGate).mockReturnValue({ state: 'unknown', suggestDisabled: true, reason: 'Not available', ceiling: null, level: null })
    renderForm()
    await userEvent.type(screen.getByTestId('project-create-name'), 'Example')
    expect(screen.getByTestId('project-create-submit')).toBeDisabled()
    expect(screen.getByText('Not available')).toBeInTheDocument()
    expect(drillingApi.createProject).not.toHaveBeenCalled()
  })
})
