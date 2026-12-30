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
 * in-place role-switch journey; circulation now lives in circulation-auth.spec.ts.
 */

import {
  expect,
  expectNoFailures,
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

test.describe('checkpoint 5, integrated', { tag: '@dev-identity' }, () => {
  test('a refusal is explained in the server’s own numbers, in the second locale, and changes in place', async ({
    page,
    request,
    wellId,
    consoleErrors,
    failedResponses,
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
    expectNoFailures(consoleErrors, failedResponses)
  })


})
