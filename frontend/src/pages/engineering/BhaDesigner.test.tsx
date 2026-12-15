import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { beforeEach, expect, it, vi } from 'vitest'
import { drillingApi } from '../../api/endpoints'
import { I18nProvider } from '../../i18n'
import BhaDesigner from './BhaDesigner'
import FlowTopologyEditor from './FlowTopologyEditor'

vi.mock('../../api/endpoints', () => ({ drillingApi: { createCirculationSource: vi.fn(), reviseCirculationSource: vi.fn(), circulationSourceHistory: vi.fn() } }))
const api = vi.mocked(drillingApi)
const change = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } })
const wrap = (view: React.ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><I18nProvider>{view}</I18nProvider></QueryClientProvider>)
const product = { artifact: { id: 'product', title: 'Declared pipe', kind: 'equipment_item' }, version: { id: 'product-v1', version: 1, payload: { equipment: {} } } }
const instance = (id: string, top: number) => ({ artifact: { id, title: `Instance ${id}`, kind: 'equipment_instance' }, version: { id: `${id}-v1`, version: 1, payload: { instance: { component_id: id, top_md_si: top, bottom_md_si: top + 10, state: 'planned' } } }, changed_sources: [] })
beforeEach(() => { vi.clearAllMocks(); window.localStorage.removeItem('drillai.locale'); api.createCirculationSource.mockResolvedValue({} as never) })
it('creates a well-specific component with an explicit product revision and placement', async () => {
  const refresh = vi.fn(); wrap(<BhaDesigner wellId="w" wellbore="b" items={[product] as never} refresh={refresh} />)
  change('Instance title', 'Pipe A'); change('Component identity', 'pipe-a'); change('Product revision', 'product'); change('Top MD (m)', '0'); change('Bottom MD (m)', '10'); change('Placed length (m)', '10'); change('Placement basis', 'declared plan')
  fireEvent.click(screen.getByRole('button', { name: 'Save instance' }))
  await waitFor(() => expect(api.createCirculationSource).toHaveBeenCalledWith('w', expect.objectContaining({ kind: 'equipment_instance', wellbore_id: 'b', instance: expect.objectContaining({ component_id: 'pipe-a', product: { artifact_id: 'product', revision_id: 'product-v1' }, top_md_si: 0, bottom_md_si: 10, installed_length_si: 10 }) })))
  expect(refresh).toHaveBeenCalled()
})
it('orders exact component revisions and submits a planned BHA', async () => {
  wrap(<BhaDesigner wellId="w" wellbore="b" items={[instance('a', 0), instance('b', 10)] as never} refresh={() => {}} />)
  change('BHA title', 'Plan'); change('Assembly basis', 'declared')
  change('Add component instance', 'b'); fireEvent.click(screen.getByRole('button', { name: 'Add to BHA' }))
  change('Add component instance', 'a'); fireEvent.click(screen.getByRole('button', { name: 'Add to BHA' }))
  const row = screen.getByText(/2\. Instance a/).closest('li')!; fireEvent.click(within(row).getByRole('button', { name: 'Move up' }))
  fireEvent.click(screen.getByRole('button', { name: 'Save BHA' }))
  await waitFor(() => expect(api.createCirculationSource).toHaveBeenCalledWith('w', expect.objectContaining({ kind: 'bha_assembly', bha: expect.objectContaining({ configuration: 'planned', components: [{ artifact_id: 'a', revision_id: 'a-v1' }, { artifact_id: 'b', revision_id: 'b-v1' }] }) })))
})
it('submits an explicitly authored directed graph without a pressure calculation', async () => {
  const bha = { artifact: { id: 'bha', title: 'BHA', kind: 'bha_assembly' }, version: { id: 'bha-v1', version: 1, payload: { component_snapshots: [] } }, changed_sources: [] }
  const arch = { artifact: { id: 'arch', title: 'Arch' }, version: { id: 'arch-v1', version: 1, payload: { physical_inputs: {} } }, changed_sources: [] }
  wrap(<FlowTopologyEditor wellId="w" wellbore="b" items={[bha] as never} architectures={[arch] as never} refresh={() => {}} />)
  change('Topology title', 'Flow'); change('Physical architecture', 'arch'); change('Exact BHA revision', 'bha'); change('Topology basis', 'declared')
  change('Node ID', 'pump'); change('Node kind', 'pump_discharge'); change('Node MD (m)', '0'); change('Node basis', 'declared'); fireEvent.click(screen.getByRole('button', { name: 'Add node' }))
  change('Node ID', 'return'); change('Node kind', 'return'); change('Node MD (m)', '0'); change('Node basis', 'declared'); fireEvent.click(screen.getByRole('button', { name: 'Add node' }))
  change('Edge ID', 'e'); change('From node', 'pump'); change('To node', 'return'); change('Passage kind', 'declared_connection'); change('Component or annulus ID', 'port'); change('Declared area (m²)', '.001'); change('Passage basis', 'declared'); fireEvent.click(screen.getByRole('button', { name: 'Add passage' }))
  expect(screen.getByRole('img', { name: 'Declared directed flow graph' })).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Validate and save topology' }))
  await waitFor(() => expect(api.createCirculationSource).toHaveBeenCalledWith('w', expect.objectContaining({ kind: 'flow_topology', topology: expect.objectContaining({ architecture: { artifact_id: 'arch', revision_id: 'arch-v1' }, bha: { artifact_id: 'bha', revision_id: 'bha-v1' }, edges: [expect.objectContaining({ kind: 'declared_connection', area_si: .001 })] }) })))
})
