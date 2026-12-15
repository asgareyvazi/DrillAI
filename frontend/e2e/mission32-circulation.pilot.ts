/** Synthetic bounded-screen browser pilot, not a field or full Mission 32 acceptance test. */
import { cp150Fixtures } from './cp150-fixtures'
import { expect, selectRole, test } from './fixtures'

test('persists exact circulation sources, result and stale history in one well', async ({ page, request }) => {
  const [well, other] = cp150Fixtures().wells
  const auth = { 'X-Dev-Roles': 'engineer' }
  const component = (component_id: string, string_id: string, kind: string, od_si: number, id_si?: number) => ({
    component_id, string_id, kind, name: component_id, from_depth_si: 0, to_depth_si: 100, od_si,
    ...(id_si === undefined ? {} : { id_si }), diameter_basis: 'nominal', status: 'planned', source_reference: 'Synthetic declared geometry',
  })
  const architecture = await request.post(`/api/v1/wells/${well.well_id}/well-architectures`, { headers: auth, data: {
    title: 'Synthetic circulation geometry', wellbore_id: well.wellbore_id, physical_inputs: { geometry_complete_declared: true,
      components: [component('h', 'hole', 'hole', 0.3), component('p', 'pipe', 'drillpipe', 0.1, 0.08)] }, section_links: [],
  } })
  expect(architecture.status(), await architecture.text()).toBe(201)
  const arch = await architecture.json() as { artifact: { id: string } }
  const survey = await request.post(`/api/v1/wells/${well.well_id}/surveys`, { headers: auth, data: {
    wellbore_id: well.wellbore_id, name: 'Synthetic vertical survey', kind: 'plan', expected_current_version: 0,
    reason: 'Synthetic path', datum: 'rkb', stations: [0, 100].map(md => ({ md_value: md, md_unit: 'm', inclination_value: 0,
      azimuth_value: 0, azimuth_reference: 'true', azimuth_reference_id: 'synthetic', source: 'plan' })) } })
  expect(survey.status(), await survey.text()).toBe(201)
  const trajectory = await survey.json() as { trajectory: { id: string } }
  await page.goto('/wells'); await selectRole(page, 'engineer')
  await page.goto(`/wells/${well.well_id}/circulation`); await page.getByRole('combobox', { name: 'Wellbore', exact: true }).selectOption(well.wellbore_id)
  for (const [label, value] of Object.entries({ 'Sample record title': 'Synthetic fluid', 'Sample identity': 'sample-1', 'Fluid name': 'Synthetic',
    'Sample timestamp (ISO with timezone)': '2026-01-01T00:00:00Z', 'Sampling location': 'Bench', 'Density (kg/m³)': '1000',
    'Sample temperature (K)': '293.15', 'Measurement instrument': 'Synthetic device', 'Calibration basis': 'Declared SI',
    'Basis for Newtonian model': 'Synthetic linear data', 'Declared source reference': 'Synthetic source', 'Source revision': '1',
    'Shear rate (1/s) 1': '10', 'Shear stress (Pa) 1': '1', 'Shear rate (1/s) 2': '1000', 'Shear stress (Pa) 2': '100' })) {
    await page.getByLabel(label, { exact: true }).fill(value)
  }
  const fluidWait = page.waitForResponse(r => r.request().method() === 'POST' && r.url().endsWith('/circulation-sources'))
  await page.getByRole('button', { name: 'Save fluid sample', exact: true }).click()
  const fluidResponse = await fluidWait; expect(fluidResponse.status(), await fluidResponse.text()).toBe(201)
  const fluid = await fluidResponse.json() as { artifact: { id: string }; version: { id: string } }
  await page.getByLabel('Physical architecture revision').selectOption(arch.artifact.id)
  await page.getByLabel('Circulating string').selectOption('pipe')
  for (const [label, value] of Object.entries({ 'Exact return annulus ID': 'pipe::hole', 'Assembly title': 'Synthetic assembly',
    'Continuity declaration and basis': 'Synthetic path connected', 'Uniform bore declaration and basis': 'Synthetic straight bore',
    'Concentric geometry declaration and basis': 'Synthetic centered' })) await page.getByLabel(label, { exact: true }).fill(value)
  const assemblyWait = page.waitForResponse(r => r.request().method() === 'POST' && r.url().endsWith('/circulation-sources'))
  await page.getByRole('button', { name: 'Save assembly revision', exact: true }).click()
  const assemblyResponse = await assemblyWait; expect(assemblyResponse.status(), await assemblyResponse.text()).toBe(201)
  const assembly = await assemblyResponse.json() as { artifact: { id: string }; version: { id: string } }
  await page.getByLabel('Fluid sample revision').selectOption(fluid.artifact.id)
  await page.getByLabel('Tubular assembly revision').selectOption(assembly.artifact.id)
  await page.getByLabel('Trajectory revision').selectOption(trajectory.trajectory.id)
  for (const [label, value] of Object.entries({ 'Scenario title': 'Synthetic circulation scenario', 'Bit MD (m)': '100',
    'Flow rate (m³/s)': '0.0001', 'Declared total nozzle flow area (m²)': '0.0004', 'Declared discharge coefficient': '0.95',
    'Declared surface loss (Pa)': '0', 'Flow and nozzle input basis': 'Synthetic inputs' })) await page.getByLabel(label, { exact: true }).fill(value)
  const scenarioWait = page.waitForResponse(r => r.request().method() === 'POST' && r.url().endsWith('/circulation-scenarios'))
  await page.getByRole('button', { name: 'Calculate and save scenario' }).click()
  const scenarioResponse = await scenarioWait; expect(scenarioResponse.status(), await scenarioResponse.text()).toBe(201)
  const scenario = await scenarioResponse.json() as { calculation: { engine_run_id: string }; version: { id: string } }
  const panel = page.getByRole('region', { name: 'Saved circulation scenarios' })
  await expect(panel).toContainText(scenario.calculation.engine_run_id)
  await expect(panel.getByRole('table', { name: 'Pressure and ECD profile' })).toHaveCount(1)
  await page.reload(); await page.getByRole('combobox', { name: 'Wellbore', exact: true }).selectOption(well.wellbore_id)
  await expect(panel).toContainText(scenario.calculation.engine_run_id)
  await expect(panel).toContainText('Source revisions current')
  await page.getByLabel('Edit existing fluid revision').selectOption(fluid.artifact.id)
  await page.getByLabel('Density (kg/m³)', { exact: true }).fill('1100')
  await page.getByLabel('Fluid revision reason').fill('New synthetic measurement')
  const reviseWait = page.waitForResponse(r => r.request().method() === 'POST' && r.url().endsWith(`/circulation-sources/${fluid.artifact.id}/revisions`))
  await page.getByRole('button', { name: 'Save new fluid revision' }).click()
  const revised = await reviseWait; expect(revised.status(), await revised.text()).toBe(201)
  await expect(panel).toContainText('Stale or unverified: fluid')
  await expect(panel).toContainText(scenario.calculation.engine_run_id)
  await page.goto(`/wells/${other.well_id}/circulation`)
  await page.getByRole('combobox', { name: 'Wellbore', exact: true }).selectOption(other.wellbore_id)
  await expect(page.getByRole('region', { name: 'Saved circulation scenarios' })).not.toContainText(scenario.calculation.engine_run_id)
})
