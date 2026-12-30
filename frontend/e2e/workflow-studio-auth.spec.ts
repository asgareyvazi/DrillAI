/** Authenticated workflow lifecycle against the real supervisor session and API. */
import { expect, expectNoFailures } from './fixtures'
import { holdsPermission } from '../src/lib/permissions'
import { apiGet, apiPost, test } from './authenticated-fixtures'
import type { APIRequestContext } from '@playwright/test'

type WorkflowDetail = {
  workflow: { published_version_id: string | null }
  version: { id: string; version: number; published_at: string | null; validation: { is_valid: boolean } }
  graph: { nodes: Array<{ type: string; config?: Record<string, unknown> }>; edges: unknown[] }
}

async function detail(request: APIRequestContext, workflowId: string): Promise<WorkflowDetail> {
  return apiGet<WorkflowDetail>(request, `/workflows/${workflowId}`)
}

test.describe('authenticated workflow studio lifecycle', () => {
  test('add, configure, connect, validate, save and publish — the server decides each step', async ({
    page,
    request,
    wellId,
    consoleErrors,
    failedResponses,
  }) => {
    void wellId // initialize real supervisor and manager sessions on this stack
    const workflow = await apiPost<{ id: string }>(request, '/workflows', {
      key: `e2e.studio-lifecycle-${Date.now()}`,
      name: 'Synthetic lifecycle journey',
      description: 'Created by the authenticated workflow studio journey',
    }, 'supervisor')
    await page.goto(`/workflows?workflow=${workflow.id}`)
    await expect(page.getByText(/no saved version yet/i)).toBeVisible()
    // The authenticated fixture verified the real supervisor role; no dev-role switch is present.
    await expect(page.getByTestId('shell-auth-principal')).toContainText('Demo Drilling Supervisor')
    await expect(page.getByTestId('shell-role-switch')).toHaveCount(0)
    await expect(page.getByRole('button', { name: /^publish$/i })).toBeEnabled()

    // 1. Add two nodes from the registry-backed palette.
    await page.getByRole('button', { name: /load engineering context/i }).first().click()
    await expect(page.getByText('1 nodes · 0 edges', { exact: true })).toBeVisible()
    await page.getByRole('button', { name: /build report/i }).first().click()
    await expect(page.getByText('2 nodes · 0 edges', { exact: true })).toBeVisible()

    // The node that was just added is the selected one, and the inspector names its real type.
    await expect(page.getByLabel('Node type')).toHaveValue('output.report')
    // `output.report` has a required `title` with no default, and the schema says so.
    await expect(page.getByTestId('config-label-title')).toHaveText('Title')
    await expect(page.getByText(/required/).first()).toBeVisible()

    // 2. Connect them without a mouse drag: select the first node, connect it to the second.
    await page.locator('.react-flow__node', { hasText: 'Load engineering context' }).click()
    await expect(page.getByLabel('Node type')).toHaveValue('data.load_context')
    await page.getByLabel('Connect to').selectOption({ index: 1 })
    await expect(page.getByText('2 nodes · 1 edges', { exact: true })).toBeVisible()

    // 3. Validation finds the real defect: the report node has no title yet — and what is shown is the
    //    server's own report, with its severity, the offending node, and the code to look up.
    await page.getByRole('button', { name: /^validate$/i }).click()
    const issues = page.getByRole('listitem').filter({ hasText: 'invalid_node_config' })
    await expect(issues.first()).toBeVisible()
    await expect(issues.first()).toContainText('error')
    await expect(issues.first()).toContainText(/title/i)
    await expect(issues.first()).toContainText(/node output_report_\d+/)
    await expect(page.getByText('1 error(s)')).toBeVisible()

    // 4. An invalid graph can be saved as a draft — the server records it and refuses to publish it.
    await page.getByRole('button', { name: /save graph/i }).click()
    await expect(page.getByTestId('studio-message')).toContainText('Saved as v1')
    const draft = await detail(request, workflow.id)
    expect(draft.version.validation.is_valid).toBe(false)
    expect(draft.version.published_at).toBeNull()

    // The server refuses to publish a graph its own validation rejected, and the refusal is shown
    // rather than dressed up: the workflow is still unpublished afterwards.
    await page.getByRole('button', { name: /^publish$/i }).click()
    await expect(page.getByTestId('studio-message')).toContainText(/invalid|cannot publish/i)
    await expect(page.getByTestId('studio-message')).not.toContainText('Published v')
    const refused = await detail(request, workflow.id)
    expect(refused.version.published_at).toBeNull()
    expect(refused.workflow.published_version_id).toBeNull()
    // Publishing a draft the server rejects is a deliberate failure, and it is the only one this
    // journey provokes. The response says so on every platform; the browser's console line for it
    // does not, because Chromium words a failed request differently on different runners.
    const refusals = failedResponses.filter((response) => response.url.includes('/publish'))
    expect(refusals.length, 'the refused publish is the only expected failure').toBe(1)
    const refusedPublish = refusals[0]
    if (!refusedPublish) throw new Error('the expected refused publish response was not recorded')
    expect(refusedPublish.status).toBe(400)

    // 5. Fix it in the inspector. The field writes the same config the JSON view shows.
    await page.locator('.react-flow__node', { hasText: 'Build report' }).click()
    await page.getByLabel('Title', { exact: true }).fill('Daily drilling report')
    await page.getByLabel('Configuration (JSON)').blur()
    await expect(page.getByLabel('Configuration (JSON)')).toHaveValue(/Daily drilling report/)

    await page.getByRole('button', { name: /^validate$/i }).click()
    await expect(page.getByText('valid', { exact: true })).toBeVisible()

    // 6. Save v2 and publish it: the version that is published is the reviewed one.
    await page.getByRole('button', { name: /save graph/i }).click()
    await expect(page.getByTestId('studio-message')).toContainText('Saved as v2')
    await page.getByRole('button', { name: /^publish$/i }).click()
    await expect(page.getByTestId('studio-message')).toContainText('Published v2')

    const published = await detail(request, workflow.id)
    expect(published.version.version).toBe(2)
    expect(published.version.published_at).not.toBeNull()
    expect(published.workflow.published_version_id).toBe(published.version.id)
    expect(published.graph.nodes).toHaveLength(2)
    expect(published.graph.edges).toHaveLength(1)
    expect(
      published.graph.nodes.find((node) => node.type === 'output.report')?.config?.title,
    ).toBe('Daily drilling report')

    // 7. The published state is the server's, so it survives a reload.
    await page.reload()
    await expect(page.getByTestId('loaded-version')).toContainText('v2')
    await expect(page.getByTestId('published-version')).toContainText('v2')
    await expect(page.getByTestId('published-version')).toHaveAttribute('data-published-at', /.+/)
    await expect(page.getByText('saved', { exact: true })).toBeVisible()

    expectNoFailures(consoleErrors, failedResponses, {
      allowed: [
        {
          kind: 'http',
          method: 'POST',
          pathname: '/api/v1/workflows/:workflowId/publish',
          query: '?version=1',
          status: 400,
          maxMatches: 1,
          reason:
            'the journey publishes an invalid first draft and asserts the server refusal before correcting it',
        },
      ],
    })
  })

  test('publishing is offered only to an identity the server would accept it from', async ({
    page, context, request, wellId, consoleErrors, failedResponses,
  }) => {
    void wellId // establish authenticated supervisor and manager sessions on the auth stack
    const workflow = await apiPost<{ id: string }>(request, '/workflows', {
      key: `e2e.studio-permissions-${Date.now()}`,
      name: 'Synthetic workflow permissions journey',
      description: 'Created by the authenticated workflow permissions journey',
    }, 'supervisor')

    // Replace the browser cookie with a real engineer login before the first navigation. The API
    // refuses this user's publish even if a client were to bypass the disabled button.
    const login = await context.request.post('/api/v1/auth/login', {
      data: { email: 'engineer@demo.drillai.local', password: 'DrillAI-Dev-Only-Pass!2026' },
    })
    expect(login.ok()).toBeTruthy()
    const engineerSession = await login.json() as { csrf_token: string }
    expect(engineerSession.csrf_token).toBeTruthy()
    expect((await context.cookies()).find((cookie) => cookie.name === 'drillai_session')?.httpOnly).toBe(true)
    const engineerIdentityResponse = await context.request.get('/api/v1/platform/identity')
    expect(engineerIdentityResponse.ok()).toBeTruthy()
    const engineerIdentity = await engineerIdentityResponse.json() as { auth_enabled: boolean; role_keys: string[]; permissions: string[] }
    expect(engineerIdentity.auth_enabled).toBe(true)
    expect(engineerIdentity.role_keys).toContain('engineer')
    expect(holdsPermission(engineerIdentity.permissions, 'workflow.publish')).toBe(false)

    await page.goto(`/workflows?workflow=${workflow.id}`)
    await expect(page.getByTestId('shell-auth-principal')).toContainText('Demo Drilling Engineer')
    await expect(page.getByTestId('shell-role-switch')).toHaveCount(0)
    await expect(page.getByText(/no saved version yet/i)).toBeVisible()
    const publish = page.getByRole('button', { name: /^publish$/i })
    await expect(publish).toBeDisabled()
    await expect(publish).toHaveAttribute('data-publish-state', 'level-below')
    await expect(publish).toHaveAttribute('title', /L2.*L3/)
    const refused = await context.request.post(`/api/v1/workflows/${workflow.id}/publish`, {
      headers: { 'X-CSRF-Token': engineerSession.csrf_token },
    })
    expect(refused.status(), 'the server must refuse the publish for the real engineer').toBe(403)
    const refusal = await refused.json() as { error: { details: { ceiling: string; required_level: string } } }
    expect(refusal.error.details.ceiling).toBe('L2')
    expect(refusal.error.details.required_level).toBe('L3')

    // Change principal through the real logout/login flow, not production impersonation.
    await page.goto('/login')
    await page.getByTestId('shell-logout-button').click()
    await expect(page.getByTestId('shell-unauthenticated')).toBeVisible()
    await page.getByTestId('shell-login-link').click()
    await page.getByTestId('login-email-input').fill('supervisor@demo.drillai.local')
    await page.getByTestId('login-password-input').fill('DrillAI-Dev-Only-Pass!2026')
    await page.getByTestId('login-submit-button').click()
    await expect(page.getByTestId('shell-auth-principal')).toContainText('Demo Drilling Supervisor')
    const supervisorIdentityResponse = await context.request.get('/api/v1/platform/identity')
    expect(supervisorIdentityResponse.ok()).toBeTruthy()
    const supervisorIdentity = await supervisorIdentityResponse.json() as { auth_enabled: boolean; role_keys: string[]; permissions: string[] }
    expect(supervisorIdentity.auth_enabled).toBe(true)
    expect(supervisorIdentity.role_keys).toContain('drilling_supervisor')
    expect(holdsPermission(supervisorIdentity.permissions, 'workflow.publish')).toBe(true)

    await page.goto(`/workflows?workflow=${workflow.id}`)
    await expect(page.getByText(/no saved version yet/i)).toBeVisible()
    await expect(page.getByRole('button', { name: /^publish$/i })).toBeEnabled()
    await page.getByRole('button', { name: /load engineering context/i }).first().click()
    await page.getByRole('button', { name: /save graph/i }).click()
    await expect(page.getByTestId('studio-message')).toContainText(/Saved as v\d+/)
    await page.getByRole('button', { name: /^publish$/i }).click()
    await expect(page.getByTestId('studio-message')).toContainText(/Published v\d+/)
    const detailResponse = await context.request.get(`/api/v1/workflows/${workflow.id}`)
    expect(detailResponse.ok()).toBeTruthy()
    const published = await detailResponse.json() as WorkflowDetail
    expect(published.version.published_at).not.toBeNull()
    expect(published.workflow.published_version_id).toBe(published.version.id)
    expectNoFailures(consoleErrors, failedResponses, {
      allowed: [
        {
          kind: 'http', method: 'GET', pathname: '/api/v1/platform/identity', query: '', status: 401,
          maxMatches: 2, reason: 'shell identity refresh after engineer logout before supervisor login',
        },
        {
          kind: 'http', method: 'GET', pathname: '/api/v1/health/ready', query: '', status: 401,
          maxMatches: 2, reason: 'shell readiness refresh after engineer logout before supervisor login',
        },
      ],
    })
  })

})
