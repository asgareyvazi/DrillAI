// CI quickstart probe: a real Chromium browser, the local frontend and its real API proxy.
import { chromium } from '@playwright/test'

const browser = await chromium.launch({ headless: true })
try {
  const page = await browser.newPage()
  await page.goto('http://127.0.0.1:15173/wells', { waitUntil: 'domcontentloaded' })
  await page.getByTestId('locale-switch').waitFor({ state: 'visible', timeout: 30000 })
  const response = await page.evaluate(async () => {
    const result = await fetch('/api/v1/health/ready', { headers: { 'X-Dev-Roles': 'viewer' } })
    return { status: result.status, body: await result.json() }
  })
  if (response.status !== 200 || response.body.status !== 'ok' || response.body.checks.database.status !== 'ok') {
    throw new Error(`Proxied readiness failed: HTTP ${response.status}; status=${response.body.status}; database=${response.body.checks?.database?.status}`)
  }
  console.log('WINDOWS_QUICKSTART_BROWSER_OK: real Chromium rendered the shell and reached the migrated database through the Vite proxy')
} finally {
  await browser.close()
}
