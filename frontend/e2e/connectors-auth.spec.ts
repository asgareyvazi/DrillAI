/** Connector read-only enforcement with real authenticated principals. */
import { expect, expectNoFailures, waitForLoaded } from './fixtures'
import { test } from './authenticated-fixtures'

test('viewer cannot mutate connectors through the UI or the server', async ({
  page, context, wellId, consoleErrors, failedResponses,
}) => {
  // wellId initializes the real session fixture and comes from this authentication-enabled stack.
  const login = await context.request.post('/api/v1/auth/login', {
    data: { email: 'viewer@demo.drillai.local', password: 'DrillAI-Dev-Only-Pass!2026' },
  })
  expect(login.ok()).toBeTruthy()
  const session = await login.json() as { csrf_token: string }
  expect(session.csrf_token).toBeTruthy()
  expect((await context.cookies()).find((cookie) => cookie.name === 'drillai_session')?.httpOnly).toBe(true)
  const identity = await context.request.get('/api/v1/platform/identity')
  expect(identity.status()).toBe(200)
  const principal = await identity.json() as { auth_enabled: boolean; role_keys: string[] }
  expect(principal.auth_enabled).toBe(true)
  expect(principal.role_keys).toContain('viewer')

  await page.goto(`/connectors?wellId=${wellId}`)
  await waitForLoaded(page)
  await expect(page.getByTestId('shell-auth-principal')).toContainText('Demo Viewer')
  await expect(page.getByTestId('shell-role-switch')).toHaveCount(0)
  await expect(page.getByTestId('connectors-readonly-banner')).toBeVisible()
  await expect(page.getByTestId('connector-form-card')).toHaveCount(0)
  await expect(page.getByTestId('connector-lifecycle-controls')).toHaveCount(0)
  await expect(page.getByTestId('connector-test-btn')).toHaveCount(0)

  // This request uses the real cookie and CSRF token, not the dev-role header. A disabled UI is
  // not an authorization boundary: the server must reject the same mutation directly.
  const refusal = await context.request.post('/api/v1/connectors', {
    headers: { 'X-CSRF-Token': session.csrf_token },
    data: { key: 'viewer-forbidden', name: 'Forbidden', protocol_profile: 'synthetic.v1', well_id: wellId },
  })
  expect(refusal.status(), 'the real viewer must not create a connector').toBe(403)
  const body = await refusal.json() as { error: { code: string } }
  expect(body.error.code).toBe('security.permission_denied')

  // Restore the engineer via real logout and login, replacing the previous development switch.
  await page.goto('/login')
  await page.getByTestId('shell-logout-button').click()
  await expect(page.getByTestId('shell-unauthenticated')).toBeVisible()
  await page.getByTestId('shell-login-link').click()
  await page.getByTestId('login-email-input').fill('engineer@demo.drillai.local')
  await page.getByTestId('login-password-input').fill('DrillAI-Dev-Only-Pass!2026')
  await page.getByTestId('login-submit-button').click()
  await expect(page.getByTestId('shell-auth-principal')).toContainText('Demo Drilling Engineer')
  await page.goto(`/connectors?wellId=${wellId}`)
  await waitForLoaded(page)
  await expect(page.getByTestId('connector-form-card')).toBeVisible()
  await expect(page.getByTestId('connectors-readonly-banner')).toHaveCount(0)
  expectNoFailures(consoleErrors, failedResponses, {
    allowed: [
      {
        kind: 'http', method: 'GET', pathname: '/api/v1/platform/identity', query: '', status: 401,
        maxMatches: 2, reason: 'shell identity refresh after viewer logout before engineer login',
      },
      {
        kind: 'http', method: 'GET', pathname: '/api/v1/health/ready', query: '', status: 401,
        maxMatches: 2, reason: 'shell readiness refresh after viewer logout before engineer login',
      },
    ],
  })
})
