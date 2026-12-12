import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, expect, it, vi } from 'vitest'
import { drillingApi } from '../../api/endpoints'
import { I18nProvider } from '../../i18n'
import EquipmentCatalogue from './EquipmentCatalogue'

vi.mock('../../api/endpoints', () => ({ drillingApi: { createCirculationSource: vi.fn(), reviseCirculationSource: vi.fn(), circulationSourceHistory: vi.fn() } }))
const api = vi.mocked(drillingApi)
const change = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } })
function view(items: Parameters<typeof EquipmentCatalogue>[0]['items'] = []) {
  const refresh = vi.fn()
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><I18nProvider><EquipmentCatalogue wellId="well" wellbore="bore" items={items} refresh={refresh} /></I18nProvider></QueryClientProvider>)
  return refresh
}
beforeEach(() => { vi.clearAllMocks(); window.localStorage.removeItem('drillai.locale') })
it('requires explicit numeric dimensions and saves only user-declared equipment', async () => {
  api.createCirculationSource.mockResolvedValue({} as never)
  const refresh = view()
  fireEvent.click(screen.getByRole('button', { name: 'Save catalogue item' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('required numeric')
  expect(api.createCirculationSource).not.toHaveBeenCalled()
  change('Catalogue title', 'Pipe'); change('Product identifier', 'P1'); change('Catalogue OD (m)', '0.1'); change('Catalogue envelope ID (m; required for tubulars)', '0.08')
  change('Equipment declared source reference', 'synthetic'); change('Equipment declared source revision', '1')
  fireEvent.click(screen.getByRole('button', { name: 'Add profile segment' }))
  change('Segment ID 1', 'body'); change('Start position (m) 1', '0'); change('End position (m) 1', '10'); change('Declared diameter (m) 1', '0.08'); change('Segment basis 1', 'declared'); change('Declared source locator 1', 'page 2')
  fireEvent.click(screen.getByRole('button', { name: 'Save catalogue item' }))
  await waitFor(() => expect(api.createCirculationSource).toHaveBeenCalledWith('well', expect.objectContaining({ kind: 'equipment_item', wellbore_id: 'bore', equipment: expect.objectContaining({ od_si: 0.1, id_si: 0.08, source_reference: 'synthetic', provenance: 'user_declared_unverified', declared_profile: [{ segment_id: 'body', side: 'internal', start_si: 0, end_si: 10, diameter_si: 0.08, basis: 'declared', source_locator: 'page 2' }] }) })))
  expect(refresh).toHaveBeenCalled()
})
it('revises the selected record with optimistic version and displays persisted history', async () => {
  api.circulationSourceHistory.mockResolvedValue({ items: [{ version: { id: 'rev1', version: 1, state: 'draft', content_hash: 'hash1' } }] } as never)
  api.reviseCirculationSource.mockResolvedValue({} as never)
  view([{ artifact: { id: 'item1', title: 'Pipe' }, version: { version: 1, payload: { equipment: { category: 'drillpipe', product_identifier: 'P1', od_si: 0.1, id_si: 0.08, source_reference: 'synthetic', source_revision: '1' } } } }] as never)
  change('Catalogue item to revise', 'item1')
  expect(await screen.findByText(/rev1.*hash1/)).toBeInTheDocument()
  change('Equipment declared source revision', '2'); change('Catalogue revision reason', 'correct source')
  fireEvent.click(screen.getByRole('button', { name: 'Save catalogue revision' }))
  await waitFor(() => expect(api.reviseCirculationSource).toHaveBeenCalledWith('item1', expect.objectContaining({ expected_current_version: 1, change_reason: 'correct source', equipment: expect.objectContaining({ source_revision: '2', provenance: 'user_declared_unverified' }) })))
})
