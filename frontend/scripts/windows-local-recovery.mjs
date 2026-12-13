// Two independent browser sessions, before and after restoring an isolated synthetic workspace.
import { chromium, expect } from '@playwright/test'

const mode = process.argv[2]
if (!['create', 'verify'].includes(mode)) throw new Error('expected create or verify')
const browser = await chromium.launch({ headless: true, ...(process.env.DRILLAI_CHROMIUM_PATH ? { executablePath: process.env.DRILLAI_CHROMIUM_PATH, args: ['--no-sandbox', '--disable-dev-shm-usage'] } : {}) })
try {
  const page = await browser.newPage()
  await page.goto('http://127.0.0.1:5173/login')
  await page.getByTestId('login-email-input').fill('local-test@example.test')
  await page.getByTestId('login-password-input').fill('Only-Synthetic-Passphrase-2026!')
  await page.getByTestId('login-submit-button').click()
  await expect(page.getByTestId('shell-auth-principal')).toContainText('Synthetic Admin', { timeout: 30000 })
  await expect(page.getByTestId('shell-role-switch')).toHaveCount(0)
  const cookies = await page.context().cookies()
  if (!cookies.some((item) => item.name === 'drillai_session' && item.httpOnly)) throw new Error('HttpOnly session missing')
  if (mode === 'create') {
    await page.getByTestId('project-create-name').fill('Synthetic Recovery Project')
    await page.getByTestId('project-create-submit').click()
    await expect(page.getByTestId('project-create-form')).toHaveCount(0)
    await page.getByTestId('wells-new').click()
    const form = page.getByTestId('well-create-form')
    await form.locator('input[name="name"]').fill('Synthetic Recovery Well')
    await form.locator('select').first().selectOption({ label: 'Synthetic Recovery Project' })
    await form.getByTestId('well-create-submit').click()
  }
  await expect(page.getByText('Synthetic Recovery Well').first()).toBeVisible({ timeout: 30000 })
  console.log(`LOCAL_RECOVERY_BROWSER_OK mode=${mode}`)
} finally { await browser.close() }
