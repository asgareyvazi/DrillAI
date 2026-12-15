// Synthetic isolated CI only: bootstrap an empty DB, then exercise the real browser UI.
import { chromium, request, expect } from '@playwright/test'

const origin = 'http://127.0.0.1:15173'
const email = 'synthetic-admin@example.test'
const password = 'Only-Synthetic-Test-Passphrase-2026!'
const setup = await request.newContext({ baseURL: origin })
try {
  const response = await setup.post('/api/v1/auth/bootstrap', { data: {
    org_slug: 'synthetic-local', org_name: 'Synthetic local organization',
    email, password, display_name: 'Synthetic Admin', role_keys: ['admin', 'well_manager', 'engineer'],
  } })
  if (response.status() !== 201) throw new Error(`Synthetic bootstrap failed: HTTP ${response.status()}`)
  const second = await setup.post('/api/v1/auth/bootstrap', { data: {
    org_slug: 'second', org_name: 'Second', email, password, display_name: 'Second', role_keys: ['admin'],
  } })
  if (second.status() !== 409) throw new Error(`Second bootstrap was not refused: HTTP ${second.status()}`)
} finally { await setup.dispose() }

const browser = await chromium.launch({ headless: true })
try {
  const page = await browser.newPage()
  await page.goto(`${origin}/login`)
  await page.getByTestId('login-email-input').fill(email)
  await page.getByTestId('login-password-input').fill(password)
  await page.getByTestId('login-submit-button').click()
  await expect(page.getByTestId('shell-auth-principal')).toContainText('Synthetic Admin', { timeout: 30000 })
  await expect(page.getByTestId('shell-role-switch')).toHaveCount(0)
  const cookies = await page.context().cookies()
  if (!cookies.some((cookie) => cookie.name === 'drillai_session' && cookie.httpOnly)) throw new Error('HttpOnly session cookie missing')
  await page.getByTestId('project-create-name').fill('Synthetic First Project')
  await page.getByTestId('project-create-submit').click()
  await expect(page.getByTestId('project-create-form')).toHaveCount(0)
  await page.getByTestId('wells-new').click()
  const form = page.getByTestId('well-create-form')
  await form.locator('input[name="name"]').fill('Synthetic First Well')
  await form.locator('select').first().selectOption({ label: 'Synthetic First Project' })
  await form.getByTestId('well-create-submit').click()
  await expect(page.getByText('Synthetic First Well').first()).toBeVisible({ timeout: 30000 })
  await page.reload()
  await expect(page.getByText('Synthetic First Well').first()).toBeVisible({ timeout: 30000 })
  console.log('WINDOWS_AUTH_FIRST_WELL_OK: synthetic login, project, well, and reload through real API')
} finally { await browser.close() }
