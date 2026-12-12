/** Synthetic declared-geometry pilot; not complete Mission 34 A–E or engineering qualification. */
import { cp150Fixtures } from './cp150-fixtures'
import { expect, selectRole, test } from './fixtures'

test('authors scoped product, instances, BHA and declared flow graph with stale readback', async ({ page, request }) => {
  const [well, other] = cp150Fixtures().wells
  const component = (id: string, string: string, kind: string, top: number, bottom: number, od: number, inner?: number) => ({ component_id: id, string_id: string, kind, name: id, status: 'planned', from_depth_si: top, to_depth_si: bottom, od_si: od, ...(inner === undefined ? {} : { id_si: inner }), diameter_basis: 'nominal' })
  const sectionResponse = await request.post(`/api/v1/wellbores/${well.wellbore_id}/sections`, { headers: { 'X-Dev-Roles': 'well_manager' }, data: { sequence: 1, name: 'Synthetic hole', planned_top_md_si: 0, planned_bottom_md_si: 30, hole_diameter_si: .3 } })
  expect(sectionResponse.status(), await sectionResponse.text()).toBe(201)
  const section = await sectionResponse.json() as { id: string }
  const response = await request.post(`/api/v1/wells/${well.well_id}/well-architectures`, { headers: { 'X-Dev-Roles': 'engineer' }, data: { title: 'M34 synthetic geometry', wellbore_id: well.wellbore_id, physical_inputs: { geometry_complete_declared: true, components: [component('h', 'hole', 'hole', 0, 30, .3), component('p', 'pipe', 'drillpipe', 0, 20, .1, .08), component('bit', 'pipe', 'bha', 20, 30, .1, .08)] }, section_links: [{ element_index: 0, section_id: section.id, kind: "hole" }] } })
  expect(response.status(), await response.text()).toBe(201)
  const arch = await response.json() as { artifact: { id: string }, version: { id: string } }
  await page.goto('/wells'); await selectRole(page, 'engineer'); await page.goto(`/wells/${well.well_id}/circulation`)
  await page.getByRole('combobox', { name: 'Wellbore', exact: true }).selectOption(well.wellbore_id)
  const catalogue = page.getByRole('group', { name: 'User-declared equipment catalogue' })
  async function product(title: string, category: string) {
    await catalogue.getByLabel('Catalogue title').fill(title); await catalogue.getByLabel('Equipment category').selectOption(category)
    await catalogue.getByLabel('Product identifier').fill(title); await catalogue.getByLabel('Catalogue OD (m)').fill('.1'); await catalogue.getByLabel('Catalogue envelope ID (m; required for tubulars)').fill('.08')
    await catalogue.getByLabel('Equipment declared source reference').fill('Synthetic user declaration'); await catalogue.getByLabel('Equipment declared source revision').fill('1')
    await catalogue.getByRole('button', { name: 'Add profile segment' }).click()
    for (const [label, value] of Object.entries({ 'Segment ID 1': 'bore', 'Start position (m) 1': '0', 'End position (m) 1': '1', 'Declared diameter (m) 1': '.07', 'Segment basis 1': 'Synthetic declaration', 'Declared source locator 1': 'Synthetic page 1' })) await catalogue.getByLabel(label, { exact: true }).fill(value)
    const wait = page.waitForResponse(r => r.request().method() === 'POST' && r.url().endsWith('/circulation-sources'))
    await catalogue.getByRole('button', { name: 'Save catalogue item' }).click(); const r = await wait; expect(r.status(), await r.text()).toBe(201)
    const saved = await r.json() as { artifact: { id: string }, version: { payload: { equipment: { declared_profile: Array<{ segment_id: string }> } } } }
    expect(saved.version.payload.equipment.declared_profile[0]?.segment_id).toBe('bore')
    return saved
  }
  const p = await product('M34 pipe', 'drillpipe'); const b = await product('M34 bit', 'bit')
  const designer = page.getByRole('region', { name: 'Declared equipment instances and BHA designer' })
  async function instance(title: string, id: string, productId: string, top: string, bottom: string, length: string) {
    await expect(designer.getByLabel('Product revision').locator(`option[value="${productId}"]`)).toHaveCount(1)
    for (const [label, value] of Object.entries({ 'Instance title': title, 'Component identity': id, 'Top MD (m)': top, 'Bottom MD (m)': bottom, 'Placed length (m)': length, 'Placement basis': 'Synthetic plan' })) await designer.getByLabel(label, { exact: true }).fill(value)
    await designer.getByLabel('Product revision').selectOption(productId)
    const wait = page.waitForResponse(r => r.request().method() === 'POST' && r.url().endsWith('/circulation-sources'))
    await designer.getByRole('button', { name: 'Save instance', exact: true }).click(); const r = await wait; expect(r.status(), await r.text()).toBe(201)
    return await r.json() as { artifact: { id: string } }
  }
  const pi = await instance('M34 pipe instance', 'p', p.artifact.id, '0', '20', '20')
  const bi = await instance('M34 bit instance', 'bit', b.artifact.id, '20', '30', '10')
  await designer.getByLabel('BHA title').fill('M34 planned BHA'); await designer.getByLabel('Assembly basis').fill('Synthetic plan')
  for (const id of [pi.artifact.id, bi.artifact.id]) { await expect(designer.getByLabel('Add component instance').locator(`option[value="${id}"]`)).toHaveCount(1); await designer.getByLabel('Add component instance').selectOption(id); await designer.getByRole('button', { name: 'Add to BHA' }).click() }
  const waitBha = page.waitForResponse(r => r.request().method() === 'POST' && r.url().endsWith('/circulation-sources'))
  await designer.getByRole('button', { name: 'Save BHA', exact: true }).click(); const bhaResponse = await waitBha; expect(bhaResponse.status(), await bhaResponse.text()).toBe(201)
  const bha = await bhaResponse.json() as { artifact: { id: string } }
  await expect(designer).toContainText('connection compatibility unknown')
  const graph = page.getByRole('region', { name: 'Declared flow topology editor' })
  await graph.getByLabel('Topology title').fill('M34 declared graph'); await graph.getByLabel('Physical architecture').selectOption(arch.artifact.id)
  await expect(graph.getByLabel('Exact BHA revision').locator(`option[value="${bha.artifact.id}"]`)).toHaveCount(1)
  await graph.getByLabel('Exact BHA revision').selectOption(bha.artifact.id); await graph.getByLabel('Topology basis').fill('Synthetic declaration')
  for (const [id, kind, md] of [['pump', 'pump_discharge', '0'], ['p20', 'junction', '20'], ['bit', 'bit_plenum', '30'], ['exit', 'tool_port', '30'], ['a20', 'junction', '20'], ['return', 'return', '0']] as const) {
    await graph.getByLabel('Node ID').fill(id); await graph.getByLabel('Node kind').selectOption(kind); await graph.getByLabel('Node MD (m)').fill(md); await graph.getByLabel('Node basis').fill('declared'); await graph.getByRole('button', { name: 'Add node' }).click()
  }
  for (const [id, from, to, kind, geometry, area] of [['e1', 'pump', 'p20', 'internal', 'p', ''], ['e2', 'p20', 'bit', 'tool_passage', 'bit', '.0005'], ['e3', 'bit', 'exit', 'nozzle', 'bit', '.0003'], ['e4', 'exit', 'a20', 'annulus', 'pipe::hole', ''], ['e5', 'a20', 'return', 'annulus', 'pipe::hole', '']] as const) {
    await graph.getByLabel('Edge ID').fill(id); await graph.getByLabel('From node').selectOption(from); await graph.getByLabel('To node').selectOption(to); await graph.getByLabel('Passage kind').selectOption(kind); await graph.getByLabel('Component or annulus ID').fill(geometry); if (area) await graph.getByLabel('Declared area (m²)').fill(area); await graph.getByLabel('Passage basis').fill('declared'); await graph.getByRole('button', { name: 'Add passage' }).click()
  }
  await expect(graph.getByRole('img', { name: 'Declared directed flow graph' })).toBeVisible()
  const graphWait = page.waitForResponse(r => r.request().method() === 'POST' && r.url().endsWith('/circulation-sources'))
  await graph.getByRole('button', { name: 'Validate and save topology' }).click(); const savedGraph = await graphWait; expect(savedGraph.status(), await savedGraph.text()).toBe(201)
  const savedGraphData = await savedGraph.json() as { artifact: { id: string } }
  const calculation = await request.post(`/api/v1/well-architectures/${arch.artifact.id}/revisions/${arch.version.id}/calculate`, { headers: { 'X-Dev-Roles': 'engineer' } })
  expect(calculation.status(), await calculation.text()).toBe(201)
  const run = await calculation.json() as { engine_run_id: string }
  const createdProgram = await request.post(`/api/v1/wells/${well.well_id}/engineering-products/generate-well-design-draft`, { headers: { 'X-Dev-Roles': 'engineer' }, data: { title: 'M35 synthetic Program', wellbore_id: well.wellbore_id, architecture_id: arch.artifact.id, architecture_run_id: run.engine_run_id } })
  expect(createdProgram.status(), await createdProgram.text()).toBe(201)
  const program = await createdProgram.json() as { artifact: { id: string } }
  await page.goto(`/wells/${well.well_id}/engineering-products`)
  await page.getByTestId('engineering-product-list').getByRole('button', { name: /M35 synthetic Program/ }).click()
  await page.getByLabel('Current topology for this architecture').selectOption(savedGraphData.artifact.id)
  await page.getByLabel('Reason for new Program revision').fill('Bind synthetic declared graph')
  const boundWait = page.waitForResponse(r => r.request().method() === 'POST' && r.url().endsWith(`/engineering-products/${program.artifact.id}/versions`))
  await page.getByRole('button', { name: 'Bind in new revision' }).click()
  const bound = await boundWait; expect(bound.status(), await bound.text()).toBe(201)
  await expect(page.getByRole('status').filter({ hasText: 'Topology source chain is current' })).toBeVisible()
  await page.goto(`/wells/${well.well_id}/circulation`)
  await page.reload(); await page.getByRole('combobox', { name: 'Wellbore', exact: true }).selectOption(well.wellbore_id); await expect(graph).toContainText('M34 declared graph')
  await catalogue.getByLabel('Catalogue item to revise').selectOption(b.artifact.id); await catalogue.getByLabel('Equipment declared source revision').fill('2'); await catalogue.getByLabel('Catalogue revision reason').fill('New synthetic source')
  const revise = page.waitForResponse(r => r.request().method() === 'POST' && r.url().endsWith(`/circulation-sources/${b.artifact.id}/revisions`))
  await catalogue.getByRole('button', { name: 'Save catalogue revision' }).click(); const revised = await revise; expect(revised.status(), await revised.text()).toBe(201)
  await expect(graph).toContainText('bha/product:bit'); await expect(designer).toContainText('product:bit')
  await page.goto(`/wells/${well.well_id}/engineering-products`)
  await page.getByTestId('engineering-product-list').getByRole('button', { name: /M35 synthetic Program/ }).click()
  await expect(page.getByRole('status').filter({ hasText: 'Topology source chain is stale' })).toBeVisible()

  await page.goto(`/wells/${other.well_id}/circulation`); await page.getByRole('combobox', { name: 'Wellbore', exact: true }).selectOption(other.wellbore_id)
  await expect(page.getByRole('region', { name: 'Declared flow topology editor' })).not.toContainText('M34 declared graph')
})
