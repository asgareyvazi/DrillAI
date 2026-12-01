import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { drillingApi } from '../../api/endpoints'
import { I18nProvider } from '../../i18n'
import CirculationWorkspace, { requiredNumber } from './CirculationWorkspace'

vi.mock('../../api/endpoints', () => ({ drillingApi: { listWellbores: vi.fn(), listSections: vi.fn(), wellEngineRuns: vi.fn(), runEngine: vi.fn(), listArchitectures: vi.fn(), architectureRevisions: vi.fn(), createArchitecture: vi.fn(), reviseArchitecture: vi.fn(), calculateArchitecture: vi.fn() } }))
vi.mock('../../hooks/useActionGate', () => ({ useActionGate: () => ({ state: 'ready', suggestDisabled: false, reason: '' }) }))
const api = vi.mocked(drillingApi)
function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={client}><I18nProvider><MemoryRouter initialEntries={['/wells/w1/circulation']}><Routes><Route path="/wells/:wellId/circulation" element={<CirculationWorkspace />} /></Routes></MemoryRouter></I18nProvider></QueryClientProvider>)
}
function change(label: string, value: string) { fireEvent.change(screen.getByLabelText(label), { target: { value } }) }
function geometry() {
  change('Top MD 1 (m)', '0'); change('Bottom MD 1 (m)', '1000'); change('OD / bore 1 (m)', '.216')
  fireEvent.click(screen.getByRole('button', { name: 'Add section' }))
  change('Kind 2', 'drillpipe'); change('Top MD 2 (m)', '0'); change('Bottom MD 2 (m)', '1000')
  change('OD / bore 2 (m)', '.1'); change('ID 2 (m)', '.08'); change('Current bit MD (m)', '1000')
}

describe('structured circulation entry', () => {
  beforeEach(() => {
    window.localStorage.removeItem('drillai.locale')
    api.listArchitectures.mockResolvedValue({ items: [], total: 0 } as never)
    api.architectureRevisions.mockResolvedValue({ items: [], total: 0, limit: 200 } as never)
    api.listWellbores.mockResolvedValue({ items: [{ id: 'wb1', name: 'Main bore' }] } as never)
    api.listSections.mockResolvedValue({ items: [], total: 0 } as never)
    api.wellEngineRuns.mockResolvedValue({ items: [], total: 0 } as never)
    api.runEngine.mockResolvedValue({ engine_run_id: 'run1', engine: { key: 'wellbore.capacity', version: '1.4.0', validation_status: 'formula_derived' }, outputs: { total_volume_si: 1 }, units: { output_fields: {} }, warnings: [], assumptions: [], limitations: [], constraint_violations: [], inputs_hash: 'input', outputs_hash: 'output' } as never)
  })
  it('saves a capacity architecture draft with explicit master-section links', async () => {
    api.listSections.mockResolvedValue({ items: [{ id: 'sec1', name: 'Surface', kind: 'surface', planned_top_md_si: 0, planned_bottom_md_si: 1000, hole_diameter_si: .216, casing_od_si: null, casing_top_md_si: null, casing_shoe_md_si: null }], total: 1 } as never)
    api.createArchitecture.mockResolvedValue({ artifact: { id: 'a1' }, version: { id: 'v1' } } as never)
    renderPage(); await screen.findByRole('option', { name: 'Main bore' }); change('Wellbore', 'wb1')
    const append = await screen.findByRole('button', { name: 'Append planned master sections' })
    await waitFor(() => expect(append).toBeEnabled()); fireEvent.click(append)
    fireEvent.click(screen.getByRole('button', { name: 'Add section' }))
    change('Kind 2', 'drillpipe'); change('Top MD 2 (m)', '0'); change('Bottom MD 2 (m)', '1000'); change('OD / bore 2 (m)', '.1'); change('ID 2 (m)', '.08')
    change('Current bit MD (m)', '1000'); change('New draft title', 'Draft one')
    fireEvent.click(screen.getByRole('button', { name: 'Save new draft' }))
    await waitFor(() => expect(api.createArchitecture).toHaveBeenCalledWith('w1', expect.objectContaining({ title: 'Draft one', wellbore_id: 'wb1', section_links: [{ element_index: 0, section_id: 'sec1', kind: 'hole' }] })))
  })
  it('does not coerce a missing or non-finite number into a measurement', () => {
    expect(() => requiredNumber('')).toThrow(); expect(() => requiredNumber('Infinity')).toThrow(); expect(requiredNumber('0')).toBe(0)
  })
  it('submits explicitly entered geometry to the selected wellbore and clears stale output on edit', async () => {
    renderPage(); await screen.findByRole('option', { name: 'Main bore' }); change('Wellbore', 'wb1'); geometry()
    fireEvent.click(screen.getByRole('button', { name: 'Calculate and save run' }))
    await waitFor(() => expect(api.runEngine).toHaveBeenCalledWith('wellbore.capacity', { well_id: 'w1', wellbore_id: 'wb1', inputs: { current_depth_si: 1000, elements: [
      { kind: 'hole', from_depth_si: 0, to_depth_si: 1000, od_si: .216 },
      { kind: 'drillpipe', from_depth_si: 0, to_depth_si: 1000, od_si: .1, id_si: .08 },
    ] } }))
    expect(await screen.findByText(/input SHA: input/)).toBeInTheDocument()
    change('Current bit MD (m)', '800'); expect(screen.queryByText(/input SHA: input/)).not.toBeInTheDocument()
  })
  it('copies scoped planned section geometry without inventing casing ID, and submits declared string mass and fluid density', async () => {
    api.listSections.mockResolvedValue({ items: [{ id: 'sec1', name: 'Surface', kind: 'surface', planned_top_md_si: 0, planned_bottom_md_si: 1000, hole_diameter_si: .3, casing_od_si: .25, casing_top_md_si: 0, casing_shoe_md_si: 500 }], total: 1 } as never)
    renderPage(); await screen.findByRole('option', { name: 'Main bore' }); change('Wellbore', 'wb1')
    const append = await screen.findByRole('button', { name: 'Append planned master sections' })
    await waitFor(() => expect(append).toBeEnabled()); fireEvent.click(append)
    expect(api.listSections).toHaveBeenCalledWith('wb1', expect.anything())
    expect(screen.getByLabelText('ID 2 (m)')).toHaveValue(null)
    expect(screen.getByRole('img', { name: 'Declared well architecture by measured depth' })).toBeInTheDocument()
    expect(screen.getByText(/manual snapshots, not live source links/)).toBeInTheDocument()
    change('ID 2 (m)', '.22')
    fireEvent.click(screen.getByRole('button', { name: 'Add section' }))
    change('Kind 3', 'drillpipe'); change('Top MD 3 (m)', '0'); change('Bottom MD 3 (m)', '1000')
    change('OD / bore 3 (m)', '.1'); change('ID 3 (m)', '.08'); change('Linear mass 3 (kg/m)', '20')
    change('Current bit MD (m)', '1000'); change('Uniform fluid density for string buoyancy (kg/m³; optional)', '1200')
    fireEvent.click(screen.getByRole('button', { name: 'Calculate and save run' }))
    await waitFor(() => expect(api.runEngine).toHaveBeenCalledWith('wellbore.capacity', expect.objectContaining({ wellbore_id: 'wb1', inputs: expect.objectContaining({ fluid_density_si: 1200, elements: expect.arrayContaining([expect.objectContaining({ kind: 'casing', id_si: .22 }), expect.objectContaining({ kind: 'drillpipe', linear_mass_si: 20 })]) }) })))
  })
  it('submits explicit hydraulic inputs, reference and nozzle coefficient', async () => {
    renderPage(); await screen.findByRole('option', { name: 'Main bore' }); change('Wellbore', 'wb1'); geometry(); change('Calculation', 'hydraulics')
    change('Flow (m³/s)', '.01'); change('Bit TVD from same origin (m)', '900'); change('Density (kg/m³)', '1200')
    change('Plastic viscosity (Pa·s)', '.02'); change('Yield point (Pa)', '5'); change('TFA (m²; optional)', '.0003')
    change('Discharge coefficient (required with TFA)', '.95'); change('Common MD/TVD origin ID', 'floor-A')
    change('Vertical datum', 'MSL'); change('Coordinate reference', 'grid-A'); change('Survey revision reference', 'rev-1'); change('Source / provenance', 'operator declaration')
    fireEvent.click(screen.getByRole('button', { name: 'Calculate and save run' }))
    await waitFor(() => expect(api.runEngine).toHaveBeenCalledWith('hydraulics.laminar', expect.objectContaining({
      well_id: 'w1', wellbore_id: 'wb1', inputs: expect.objectContaining({ bit_depth_si: 1000, bit_tvd_si: 900,
        discharge_coefficient: .95, depth_reference: { md_origin: 'floor-A', tvd_origin: 'floor-A', vertical_datum: 'MSL', coordinate_reference: 'grid-A', survey_reference: 'rev-1', source_reference: 'operator declaration', depth_positive: 'down' } }),
    })))
  })
  it('submits scoped human assertions without presenting them as verified', async () => {
    renderPage(); await screen.findByRole('option', { name: 'Main bore' }); change('Wellbore', 'wb1')
    change('Top MD 1 (m)', '0'); change('Bottom MD 1 (m)', '1000'); change('OD / bore 1 (m)', '.216')
    change('Current bit MD (m)', '1000')
    fireEvent.click(screen.getByRole('button', { name: 'Add unoccupied interval declaration' }))
    expect(screen.getByText(/user assertion, not authenticated evidence/)).toBeInTheDocument()
    change('Declaration top MD (m) 1', '0'); change('Declaration bottom MD (m) 1', '1000')
    change('Declared by (unverified) 1', 'synthetic operator'); change('Declared at ISO with timezone 1', '2026-01-01T12:00:00Z')
    change('Evidence basis (unverified) 1', 'synthetic source')
    fireEvent.click(screen.getByRole('button', { name: 'Calculate and save run' }))
    await waitFor(() => expect(api.runEngine).toHaveBeenCalledWith('wellbore.capacity', expect.objectContaining({ inputs: expect.objectContaining({
      open_bore_declarations: [{ from_depth_si: 0, to_depth_si: 1000, declared_by: 'synthetic operator', declared_at: '2026-01-01T12:00:00Z', basis: 'synthetic source' }],
    }) })))
  })
  it('does not submit an unzoned declaration timestamp', async () => {
    renderPage(); await screen.findByRole('option', { name: 'Main bore' }); change('Wellbore', 'wb1')
    change('Top MD 1 (m)', '0'); change('Bottom MD 1 (m)', '100'); change('OD / bore 1 (m)', '.216'); change('Current bit MD (m)', '100')
    fireEvent.click(screen.getByRole('button', { name: 'Add unoccupied interval declaration' }))
    change('Declaration top MD (m) 1', '0'); change('Declaration bottom MD (m) 1', '100')
    change('Declared by (unverified) 1', 'operator'); change('Declared at ISO with timezone 1', '2026-01-01T12:00:00'); change('Evidence basis (unverified) 1', 'source')
    fireEvent.click(screen.getByRole('button', { name: 'Calculate and save run' }))
    expect(screen.getByRole('alert')).toHaveTextContent('ISO timestamp with timezone')
    expect(api.runEngine).not.toHaveBeenCalled()
  })
  it('does not submit hydraulics without a declared depth reference', async () => {
    renderPage(); await screen.findByRole('option', { name: 'Main bore' }); change('Wellbore', 'wb1'); geometry(); change('Calculation', 'hydraulics')
    fireEvent.click(screen.getByRole('button', { name: 'Calculate and save run' }))
    expect(screen.getByRole('alert')).toHaveTextContent('All depth reference fields are required.')
    expect(api.runEngine).not.toHaveBeenCalled()
  })
})
