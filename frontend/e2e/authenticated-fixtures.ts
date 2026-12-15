/** Authenticated test principals and same-stack fixtures for production-bundle journeys. */
import { expect, test as sharedTest, waitForLoaded, type Page } from './fixtures'
import type { APIRequestContext } from '@playwright/test'

// This fixture runs against the separately seeded authentication-enabled stack in both development
// and production bundle mode. The browser is a supervisor; cleanup decisions use a distinct
// manager principal. The synthetic users, never dev-role headers, establish the test identities.
const sessions = new WeakMap<APIRequestContext, {
  supervisor: APIRequestContext; supervisorCsrf: string; managerCsrf: string
}>()

async function login(request: APIRequestContext, email: string): Promise<string> {
  const response = await request.post('/api/v1/auth/login', {
    data: { email, password: 'DrillAI-Dev-Only-Pass!2026' },
  })
  expect(response.ok(), `synthetic login returned ${response.status()}`).toBeTruthy()
  const data = await response.json() as { csrf_token: string }
  expect(data.csrf_token).toBeTruthy()
  return data.csrf_token
}

export const test = sharedTest.extend<{ workflowId: string; failingWorkflowId: string }>({
  wellId: async ({ context, request }, use) => {
    const supervisorCsrf = await login(context.request, 'supervisor@demo.drillai.local')
    const managerCsrf = await login(request, 'manager@demo.drillai.local')
    expect((await context.cookies()).find((cookie) => cookie.name === 'drillai_session')?.httpOnly).toBe(true)
    for (const [principal, role] of [[context.request, 'drilling_supervisor'], [request, 'well_manager']] as const) {
      const identity = await principal.get('/api/v1/platform/identity')
      expect(identity.ok()).toBeTruthy()
      const data = await identity.json() as { auth_enabled: boolean; role_keys: string[] }
      expect(data.auth_enabled).toBe(true)
      expect(data.role_keys).toContain(role)
    }
    sessions.set(request, { supervisor: context.request, supervisorCsrf, managerCsrf })
    const response = await context.request.get('/api/v1/wells')
    expect(response.ok()).toBeTruthy()
    const data = await response.json() as { items: Array<{ id: string; name: string }> }
    const well = data.items.find((item) => item.name.startsWith('SYNTH-DEMO-01'))
    expect(well, 'auth stack must contain its own synthetic well').toBeTruthy()
    await use(well!.id)
    sessions.delete(request)
  },
  workflowId: async ({ wellId, context }, use) => {
    void wellId // ensure login and the separate auth stack have been initialized
    const response = await context.request.get('/api/v1/workflows')
    expect(response.ok()).toBeTruthy()
    const data = await response.json() as { items: Array<{ id: string; name: string }> }
    const workflow = data.items.find((item) => item.name === 'Daily Drilling Intelligence')
    expect(workflow, 'auth stack must contain its own synthetic workflow').toBeTruthy()
    await use(workflow!.id)
  },
  failingWorkflowId: async ({ wellId, context }, use) => {
    void wellId
    const response = await context.request.get('/api/v1/workflows')
    expect(response.ok()).toBeTruthy()
    const data = await response.json() as { items: Array<{ id: string; name: string }> }
    const workflow = data.items.find((item) => item.name === 'Failing node (demo)')
    expect(workflow, 'auth stack must contain the synthetic failing workflow').toBeTruthy()
    await use(workflow!.id)
  },
})

function session(request: APIRequestContext) {
  const active = sessions.get(request)
  if (!active) throw new Error('authenticated fixture not initialized')
  return active
}

export async function apiGet<T>(request: APIRequestContext, path: string, role: 'supervisor' | 'wellManager' = 'supervisor'): Promise<T> {
  const active = session(request)
  const principal = role === 'wellManager' ? request : active.supervisor
  const response = await principal.get(`/api/v1${path}`)
  expect(response.ok(), `GET ${path} returned ${response.status()}`).toBeTruthy()
  return await response.json() as T
}

export async function apiPost<T>(request: APIRequestContext, path: string, body: unknown, role: 'supervisor' | 'wellManager'): Promise<T> {
  const active = session(request)
  const principal = role === 'wellManager' ? request : active.supervisor
  const csrf = role === 'wellManager' ? active.managerCsrf : active.supervisorCsrf
  const response = await principal.post(`/api/v1${path}`, { headers: { 'X-CSRF-Token': csrf }, data: body })
  expect(response.ok(), `POST ${path} returned ${response.status()}`).toBeTruthy()
  return await response.json() as T
}

export async function startRunFromStudio(page: Page, workflowId: string, wellId: string): Promise<string> {
  await page.goto(`/workflows?workflow=${workflowId}`)
  await waitForLoaded(page)
  await expect(page.getByTestId('shell-auth-principal')).toContainText('Demo Drilling Supervisor')
  await expect(page.getByTestId('shell-role-switch')).toHaveCount(0)
  await page.getByLabel('Run context').selectOption(wellId)
  await page.getByRole('button', { name: 'Start run' }).click()
  await expect(page).toHaveURL(/\/runs\?run=/)
  const runId = new URL(page.url()).searchParams.get('run')
  expect(runId).toBeTruthy()
  return runId!
}

export async function clearPendingApproval(request: APIRequestContext, runId: string, note: string): Promise<void> {
  const state = await apiGet<{ run: { status: string }; pending_approval?: { id: string } | null }>(
    request, `/runs/${runId}`, 'supervisor',
  )
  if (state.run.status !== 'waiting_approval' || !state.pending_approval) return
  await apiPost(request, `/approvals/${state.pending_approval.id}/decide`,
    { decision: 'approved', note, resume: true }, 'wellManager')
}

