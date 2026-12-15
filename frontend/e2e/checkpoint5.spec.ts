/**
 * Checkpoint 5, certified together: identity, context, direction and accessibility in one pass.
 *
 * The four batches each proved their own area. This spec is the integrated evidence the checkpoint
 * asks for: the areas are exercised *against each other*, in the real browser, against the real
 * backend, because that is where they interact and where a gap between them would show. A refusal
 * explained only in English, a deep link that survives a reload only in one locale, a keyboard journey
 * that stops working once the page is right-to-left — none of those would be caught by a per-area spec,
 * and all three would be shipped.
 *
 * The Persian run/deep-link and cross-well accessibility journeys now live in
 * context-deeplinks.spec.ts on the authenticated stack. This file retains the development-only
 * in-place role-switch journey and the separate circulation engineering journey.
 */

import {
  apiGet,
  expect,
  expectNoFailures,
  fixtures,
  ROLES,
  selectRole,
  test,
  waitForLoaded,
} from './fixtures'

/**
 * The engine the engineering workspace runs, and the action level the server assigns to running it.
 *
 * The key is the registry's own key for the operational-readiness engine; the inputs are the engine's
 * inputs — a fixed `as_of` and a scope — written out so the same request the button sends can be made
 * directly and compared with what the screen says. They are the engine's inputs, not expected outputs:
 * nothing here asserts a computed value.
 */
const ENGINE_KEY = 'readiness.assessment'

const ENGINE_INPUTS = {
  as_of: '2026-01-01',
  scope: 'spud',
  requirements: [
    {
      item_id: 'RIG-01',
      name: 'Drilling rig',
      category: 'equipment',
      quantity_required: 1,
      quantity_available: 1,
      status: 'available',
      criticality: 'critical',
      required_by: '2026-01-01',
      lead_time_days: 0,
    },
  ],
}

test.describe('checkpoint 5, integrated', () => {
  test('a refusal is explained in the server’s own numbers, in the second locale, and changes in place', async ({
    page,
    request,
    wellId,
  }) => {
    await page.goto(`/wells/${wellId}/engineering`)
    await waitForLoaded(page)
    const navigations: string[] = []
    page.on('framenavigated', (frame) => {
      if (frame === page.mainFrame()) navigations.push(frame.url())
    })

    // The second locale first, so the refusal is read by someone whose interface is Persian.
    await page.getByTestId('locale-switch').selectOption('fa')
    await expect(page.locator('html')).toHaveAttribute('dir', 'rtl')
    await selectRole(page, 'viewer')
    await waitForLoaded(page)

    await page.getByRole('button', { name: /ارزیابی آمادگی|Operational readiness assessment/i }).click()
    const runButton = page.getByTestId('engine-run')
    await expect(runButton).toHaveAttribute('data-gate-state', 'level-below')
    await expect(runButton).toBeDisabled()

    // The explanation is the server's, and the numbers in it are the server's numbers: the level codes
    // are not "translated", because a level is an identifier, not a word.
    const refused = await request.post(`/api/v1/registry/engines/${ENGINE_KEY}/run`, {
      headers: { 'X-Dev-Roles': ROLES.viewer },
      data: { inputs: ENGINE_INPUTS, well_id: wellId, persist: false },
    })
    expect(refused.status(), 'an L0 identity may not run an L2 action').toBe(403)
    const envelope = (await refused.json()) as {
      error: { details: { required_level?: string; ceiling?: string } }
    }
    const explanation = page.getByTestId('engine-run-gate')
    await expect(explanation).toContainText(String(envelope.error.details.required_level))
    await expect(explanation).toContainText(String(envelope.error.details.ceiling))

    // Identity changes in place: no reload, and the same control now reports a different state. The
    // screen is Persian throughout — an identity switch is not a locale change.
    const before = navigations.length
    await selectRole(page, 'supervisor')
    await expect(page.getByTestId('engine-run')).toHaveAttribute('data-gate-state', 'ready')
    await expect(page.locator('html')).toHaveAttribute('dir', 'rtl')
    expect(navigations.length, 'switching identity does not reload the page').toBe(before)

    // The UI did not grant the authority: it is the server that decides, and it agrees with the screen
    // for this identity too — the same request the button would send is authorised, not merely drawn
    // as authorised.
    const permitted = await request.post(`/api/v1/registry/engines/${ENGINE_KEY}/run`, {
      headers: { 'X-Dev-Roles': ROLES.supervisor },
      data: { inputs: ENGINE_INPUTS, well_id: wellId, persist: false },
    })
    expect(permitted.status(), 'the identity the screen reports as ready is authorised by the server').toBe(200)
  })


})

test('structured circulation inputs persist capacity and laminar hydraulic runs', async ({ page, request, wellId, consoleErrors, failedResponses }) => {
  await page.goto(`/wells/${wellId}/circulation`)
  await waitForLoaded(page)
  await selectRole(page, 'engineer')
  await page.getByLabel('Wellbore').selectOption(fixtures().wellbore_id)
  await page.getByLabel('Top MD 1 (m)').fill('0')
  await page.getByLabel('Bottom MD 1 (m)').fill('1000')
  await page.getByLabel('OD / bore 1 (m)').fill('0.216')
  await page.getByRole('button', { name: 'Add section' }).click()
  await page.getByLabel('Kind 2').selectOption('drillpipe')
  await page.getByLabel('Top MD 2 (m)').fill('0')
  await page.getByLabel('Bottom MD 2 (m)').fill('1000')
  await page.getByLabel('OD / bore 2 (m)').fill('0.1')
  await page.getByLabel('ID 2 (m)').fill('0.08')
  await page.getByLabel('Current bit MD (m)').fill('1000')
  const calculate = page.getByRole('button', { name: 'Calculate and save run' })
  await expect(calculate).toBeEnabled()
  const capacityResponse = page.waitForResponse((response) => response.url().includes('/registry/engines/wellbore.capacity/run') && response.request().method() === 'POST')
  await calculate.click()
  const capacity = await capacityResponse
  expect(capacity.status()).toBe(200)
  const capacityBody = await capacity.json() as { engine_run_id: string; result: { annulus_volume_si: number }; inputs_hash: string }
  expect(capacityBody.result.annulus_volume_si).toBeCloseTo(Math.PI / 4 * (0.216 ** 2 - 0.1 ** 2) * 1000, 8)
  await expect(page.getByText(`input SHA: ${capacityBody.inputs_hash}`, { exact: false })).toBeVisible()

  await page.getByLabel('Calculation').selectOption('hydraulics')
  await page.getByLabel('Flow (m³/s)').fill('0.001')
  await page.getByLabel('Bit TVD from same origin (m)').fill('900')
  await page.getByLabel('Density (kg/m³)').fill('1200')
  await page.getByLabel('Plastic viscosity (Pa·s)').fill('0.03')
  await page.getByLabel('Yield point (Pa)').fill('0')
  await page.getByLabel('Common MD/TVD origin ID').fill('synthetic-rig-floor')
  await page.getByLabel('Vertical datum').fill('synthetic-datum')
  await page.getByLabel('Coordinate reference').fill('synthetic-grid')
  await page.getByLabel('Survey revision reference').fill('synthetic-survey-rev')
  await page.getByLabel('Source / provenance').fill('synthetic-browser-example')
  const hydraulicsResponse = page.waitForResponse((response) => response.url().includes('/registry/engines/hydraulics.laminar/run') && response.request().method() === 'POST')
  await calculate.click()
  const hydraulics = await hydraulicsResponse
  expect(hydraulics.status()).toBe(200)
  const hydraulicBody = await hydraulics.json() as { engine_run_id: string; inputs_hash: string; result: { bit_tvd_si: number; bit_pressure_drop_si: number | null; standpipe_pressure_expected_si: number | null } }
  expect(hydraulicBody.result.bit_tvd_si).toBe(900)
  expect(hydraulicBody.result.bit_pressure_drop_si).toBeNull()
  expect(hydraulicBody.result.standpipe_pressure_expected_si).toBeNull()
  await expect(page.getByText(`input SHA: ${hydraulicBody.inputs_hash}`, { exact: false })).toBeVisible()
  const saved = await apiGet<{ items: Array<{ id: string; engine_key: string; wellbore_id: string }> }>(request, `/wells/${wellId}/engine-runs?limit=50`, 'engineer')
  expect(saved.items).toEqual(expect.arrayContaining([
    expect.objectContaining({ id: capacityBody.engine_run_id, engine_key: 'wellbore.capacity', wellbore_id: fixtures().wellbore_id }),
    expect.objectContaining({ id: hydraulicBody.engine_run_id, engine_key: 'hydraulics.laminar', wellbore_id: fixtures().wellbore_id }),
  ]))
  await page.getByLabel('Calculation').selectOption('capacity')
  await page.getByRole('button', { name: 'Remove', exact: true }).last().click()
  await page.getByRole('button', { name: 'Add unoccupied interval declaration' }).click()
  await expect(page.getByText(/user assertion, not authenticated evidence/)).toBeVisible()
  await page.getByLabel('Declaration top MD (m) 1').fill('0')
  await page.getByLabel('Declaration bottom MD (m) 1').fill('1000')
  await page.getByLabel('Declared by (unverified) 1').fill('synthetic operator')
  await page.getByLabel('Declared at ISO with timezone 1').fill('2026-01-01T12:00:00Z')
  await page.getByLabel('Evidence basis (unverified) 1').fill('synthetic source')
  const declaredResponse = page.waitForResponse((response) => response.url().includes('/registry/engines/wellbore.capacity/run') && response.request().method() === 'POST')
  await calculate.click()
  const declared = await declaredResponse
  expect(declared.status()).toBe(200)
  const declaredBody = await declared.json() as { engine_run_id: string; result: { annulus_volume_si: number } }
  expect(declaredBody.result.annulus_volume_si).toBeCloseTo(Math.PI / 4 * 0.216 ** 2 * 1000, 8)
  const declaredSaved = await apiGet<{ items: Array<{ id: string; inputs: { open_bore_declarations: Array<{ declared_by: string; basis: string }> } }> }>(request, `/wells/${wellId}/engine-runs?limit=50`, 'engineer')
  expect(declaredSaved.items).toEqual(expect.arrayContaining([expect.objectContaining({ id: declaredBody.engine_run_id,
    inputs: expect.objectContaining({ open_bore_declarations: expect.arrayContaining([expect.objectContaining({ declared_by: 'synthetic operator', basis: 'synthetic source' })]) }) })]))
  expectNoFailures(consoleErrors, failedResponses)
})
