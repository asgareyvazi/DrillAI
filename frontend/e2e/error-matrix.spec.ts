/**
 * Checkpoint 4 — the failures a healthy server *can* produce, in a real browser.
 *
 * These journeys are the product's own error paths, driven the way an operator reaches them: a deep
 * link to a run that does not exist, an identity that may not take an action the interface still
 * offers, a genuinely invalid upload, a decision somebody else already took, and a network that goes
 * away under a working page.
 *
 * Nothing here is intercepted. The 404, the 403, the 422 and the 409 are the real answers of the real
 * server; the only thing a journey controls is what the operator does and, for the last one, whether
 * the browser has a network at all.
 *
 * Every assertion is about what the screen *says*, because that is where a wrong error model does its
 * damage: "the backend is unreachable" over a 404 is a lie that sends an operator to check a service
 * that is running perfectly well.
 */

import { expect, expectNoFailures, waitForLoaded } from './fixtures'
import { apiGet, apiPost, clearPendingApproval, startRunFromStudio, test } from './authenticated-fixtures'
import type { Page } from '@playwright/test'

type ApprovalEnvelope = {
  approval: { id: string; status: string; decided_by: string | null }
  run?: { id: string; status: string }
}

const errorState = (page: Page) => page.getByTestId('error-state')

async function signInAs(page: Page, role: 'viewer' | 'manager', runId: string): Promise<void> {
  await page.goto(`/login?next=${encodeURIComponent(`/runs?run=${runId}`)}`)
  await page.getByTestId('shell-logout-button').click()
  await expect(page.getByTestId('shell-unauthenticated')).toBeVisible()
  await page.getByTestId('login-email-input').fill(`${role}@demo.drillai.local`)
  await page.getByTestId('login-password-input').fill('DrillAI-Dev-Only-Pass!2026')
  await page.getByTestId('login-submit-button').click()
  await expect(page.getByTestId('shell-auth-principal')).toContainText(role === 'viewer' ? 'Demo Viewer' : 'Demo Well Manager')
  await expect(page.getByTestId('shell-role-switch')).toHaveCount(0)
  await expect(page).toHaveURL(new RegExp(`/runs\\?run=${runId}`))
}

test.describe('the error matrix: what the interface says when a request fails', () => {
  test('a deep link to a run that does not exist is "not found", not an outage', async ({
    page, wellId,
    request,
    consoleErrors,
    failedResponses,
  }) => {
    void wellId // activate the same-stack authenticated session
    const missing = 'run_e2e_does_not_exist'
    const answer = await request.get(`/api/v1/runs/${missing}`, {})
    expect(answer.status(), 'the server must really answer 404 for this journey to mean anything').toBe(404)

    await page.goto(`/runs?run=${missing}`)

    const state = errorState(page)
    await expect(state).toBeVisible()
    await expect(state).toHaveAttribute('data-error-kind', 'not_found')
    await expect(state).toHaveAttribute('data-http-status', '404')
    await expect(state).toContainText(/not found/i)
    await expect(state).not.toContainText(/unreachable/i)
    await expect(state).not.toContainText(/timed out/i)
    // Retrying cannot conjure a run that does not exist, so no retry is offered.
    await expect(state.getByRole('button', { name: /retry/i })).toHaveCount(0)
    // The list the run would have belonged to is still usable: one missing run is not a broken page.
    await expect(page.getByRole('table').or(page.getByText(/no workflow runs yet/i)).first()).toBeVisible()

    // And the way out is the one the page already offers: clearing the selection returns to the list.
    await page.getByRole('button', { name: /clear selection/i }).click()
    await expect(errorState(page)).toHaveCount(0)
    await expect(page.getByText(/select a run to inspect it/i)).toBeVisible()
    expect(page.url()).not.toContain('run=')
    expectNoFailures(consoleErrors, failedResponses, {
      allowed: [
        {
          kind: 'http',
          method: 'GET',
          pathname: '/api/v1/runs/run_e2e_does_not_exist',
          query: '',
          status: 404,
          maxMatches: 2,
          reason:
            'the journey deep-links an absent run and asserts both bounded page reads are real HTTP 404 responses',
        },
      ],
    })
  })

  test('an identity that may not decide an approval is told so, with the resource still on screen', async ({
    page, wellId, workflowId,
    request,
    consoleErrors,
    failedResponses,
  }) => {
    // A run parked at its gate, started the way an operator starts one.
    const runId = await startRunFromStudio(page, workflowId, wellId)
    const envelope = await apiGet<{ run: { status: string } }>(request, `/runs/${runId}`, 'supervisor')
    expect(envelope.run.status).toBe('waiting_approval')

    // The viewer may read everything and decide nothing: an identity that is understood and still
    // not permitted, which must read differently from "not signed in".
    await signInAs(page, 'viewer', runId)

    const decide = page.getByTestId('approval-approve')
    await expect(decide).toBeVisible()
    await decide.click()

    const state = errorState(page)
    await expect(state).toBeVisible()
    await expect(state).toHaveAttribute('data-error-kind', 'forbidden')
    await expect(state).toHaveAttribute('data-http-status', '403')
    await expect(state).toContainText(/permission/i)
    await expect(state).not.toContainText(/unreachable/i)
    await expect(state).not.toContainText(/not signed in/i)
    // No blind retry: the identity will not acquire the permission by asking again, and there is
    // nothing to re-read either — the refusal was about the identity, not about a stale screen.
    await expect(state.getByRole('button', { name: /retry/i })).toHaveCount(0)
    await expect(state.getByTestId('error-reconcile')).toHaveCount(0)
    // The approval is still on screen with its run — the context survived the refusal.
    await expect(page.getByTestId('approval-approve')).toBeVisible()
    await expect(page.getByText(runId, { exact: false }).first()).toBeVisible()

    await clearPendingApproval(request, runId, 'Cleanup after the permission journey.')
    expectNoFailures(consoleErrors, failedResponses, {
      allowed: [
        {
          kind: 'http', method: 'GET', pathname: '/api/v1/platform/identity', query: '', status: 401,
          maxMatches: 2, reason: 'shell identity refresh after real logout before interactive login',
        },
        {
          kind: 'http', method: 'GET', pathname: '/api/v1/health/ready', query: '', status: 401,
          maxMatches: 2, reason: 'shell readiness refresh after real logout before interactive login',
        },
        {
          kind: 'http',
          method: 'POST',
          pathname: '/api/v1/approvals/:approvalId/decide',
          query: '',
          status: 403,
          maxMatches: 1,
          reason:
            'the journey presses decide as an identity the server does not allow to decide',
        },
      ],
    })
  })

  test('an upload the server rejects says what was wrong with it, not that the backend is down', async ({
    page, wellId,
    consoleErrors,
    failedResponses,
  }) => {
    await page.goto(`/wells/${wellId}/documents`)
    await expect(page.getByRole('heading', { level: 1 }).first()).toBeVisible()
    // The cookie was installed by the fixture; wait for the real identity response to populate the
    // browser client's CSRF token before submitting. A heading alone can render before that response.
    await expect(page.getByTestId('shell-auth-principal')).toContainText('Demo Drilling Supervisor')

    // A genuinely invalid payload through the interface's own form: an empty file. The server answers
    // 422 with the reason ("the uploaded file is empty"), and that reason is what the screen shows.
    await page.setInputFiles('input[type="file"]', {
      name: 'empty-ddr.txt',
      mimeType: 'text/plain',
      buffer: Buffer.from(''),
    })

    const state = errorState(page)
    await expect(state).toBeVisible()
    await expect(state).toHaveAttribute('data-error-kind', 'validation')
    await expect(state).toHaveAttribute('data-http-status', '422')
    await expect(state).toContainText(/empty/i)
    await expect(state).not.toContainText(/unreachable/i)
    // A rejected payload is about the payload: the same file will be rejected again.
    await expect(state.getByRole('button', { name: /retry/i })).toHaveCount(0)
    expectNoFailures(consoleErrors, failedResponses, {
      allowed: [
        {
          kind: 'http',
          method: 'POST',
          pathname: '/api/v1/documents',
          query: '',
          status: 422,
          maxMatches: 1,
          reason:
            'the journey uploads an empty file, which the server must reject',
        },
      ],
    })
  })

  test('a mixed file batch reports each upload, duplicate and rejected empty file independently', async ({
    page, wellId, consoleErrors, failedResponses,
  }) => {
    await page.goto(`/wells/${wellId}/documents`)
    await expect(page.getByTestId('shell-auth-principal')).toContainText('Demo Drilling Supervisor')
    const replies: import('@playwright/test').Response[] = []
    page.on('response', (response) => {
      if (response.request().method() === 'POST' && new URL(response.url()).pathname === '/api/v1/documents') replies.push(response)
    })
    const contents = Buffer.from('Synthetic batch document for software testing only.\n')
    await page.getByTestId('document-upload-file').setInputFiles([
      { name: 'batch-first.txt', mimeType: 'text/plain', buffer: contents },
      { name: 'batch-copy.txt', mimeType: 'text/plain', buffer: contents },
      { name: 'batch-empty.txt', mimeType: 'text/plain', buffer: Buffer.from('') },
    ])
    await expect(page.getByTestId('document-upload-batch')).toContainText('Processed 3 of 3 files')
    const items = page.getByTestId('document-upload-item')
    await expect(items).toHaveCount(3)
    await expect(items.nth(0)).toContainText('Uploaded')
    await expect(items.nth(1)).toContainText('Identical content was already ingested')
    await expect(items.nth(2).getByTestId('error-state')).toHaveAttribute('data-http-status', '422')
    await expect(items.nth(2)).toContainText(/empty/i)
    await expect(page.getByTestId('document-upload-file')).toBeDisabled()
    expect(replies.map((reply) => reply.status())).toEqual([201, 201, 422])
    const first = await replies[0]!.json() as { document: { id: string; well_id: string } }
    const duplicate = await replies[1]!.json() as { document: { id: string }; job: { status: string } }
    expect(first.document.well_id).toBe(wellId)
    expect(duplicate.document.id).toBe(first.document.id)
    expect(duplicate.job.status).toBe('skipped_duplicate')
    await page.getByRole('button', { name: 'Clear completed batch' }).click()
    await expect(page.getByTestId('document-upload-file')).toBeEnabled()
    expectNoFailures(consoleErrors, failedResponses, {
      allowed: [{
        kind: 'http', method: 'POST', pathname: '/api/v1/documents', query: '', status: 422,
        maxMatches: 1, reason: 'the batch contains one empty file and asserts its validation refusal',
      }],
    })
  })

  test('a dry-run report stays associated with its document when another document is selected', async ({
    page, wellId, consoleErrors, failedResponses,
  }) => {
    await page.goto(`/wells/${wellId}/documents`)
    await expect(page.getByTestId('shell-auth-principal')).toContainText('Demo Drilling Supervisor')
    await page.getByTestId('document-upload-file').setInputFiles([
      { name: 'context-first.txt', mimeType: 'text/plain', buffer: Buffer.from('First synthetic processing context.\n') },
      { name: 'context-second.txt', mimeType: 'text/plain', buffer: Buffer.from('Second synthetic processing context.\n') },
    ])
    await expect(page.getByTestId('document-upload-batch')).toContainText('Processed 2 of 2 files')
    const items = page.getByTestId('document-upload-item')
    await items.nth(0).getByRole('button', { name: 'Open document' }).click()
    const responsePromise = page.waitForResponse((response) => response.request().method() === 'POST'
      && /\/api\/v1\/documents\/[^/]+\/process$/.test(new URL(response.url()).pathname))
    await page.getByRole('button', { name: 'Dry run' }).click()
    const response = await responsePromise
    expect(response.status()).toBe(200)
    const result = await response.json() as { processing: { document_id: string; well_id: string; dry_run: boolean } }
    expect(result.processing.well_id).toBe(wellId)
    expect(result.processing.dry_run).toBe(true)
    expect(new URL(response.url()).pathname).toBe(`/api/v1/documents/${result.processing.document_id}/process`)
    const panel = page.getByRole('tabpanel')
    await expect(panel.getByText('dry run', { exact: true })).toBeVisible()
    await expect(panel).toContainText('Preview only: no changes were saved.')
    await expect(panel.getByText('Operations proposed', { exact: true })).toBeVisible()
    await expect(panel).not.toContainText('Every extracted record was admitted to the well record.')
    await expect(panel).not.toContainText('records reported promoted')
    await items.nth(1).getByRole('button', { name: 'Open document' }).click()
    await expect(panel).toContainText('Run a dry run or a real promotion to see the plan.')
    await expect(panel.getByText('dry run', { exact: true })).toHaveCount(0)
    await items.nth(0).getByRole('button', { name: 'Open document' }).click()
    await expect(panel.getByText('dry run', { exact: true })).toBeVisible()
    expectNoFailures(consoleErrors, failedResponses)
  })

  test('a real engineer creates a scoped synthetic survey with explicit frames and no invented times', async ({
    page, context, request, wellId, consoleErrors, failedResponses,
  }) => {
    const tag = Date.now().toString(36)
    const project = await apiPost<{ id: string }>(request, '/projects', { name: `Synthetic survey auth ${tag}` }, 'wellManager')
    const well = await apiPost<{ id: string }>(request, '/wells', {
      project_id: project.id, name: `SYNTH-SURVEY-AUTH-${tag}`, well_type: 'development_producer',
    }, 'supervisor')
    const bore = await apiPost<{ id: string }>(request, `/wells/${well.id}/wellbores`, {
      name: 'Main bore', purpose: 'original',
    }, 'supervisor')
    const login = await context.request.post('/api/v1/auth/login', {
      data: { email: 'engineer@demo.drillai.local', password: 'DrillAI-Dev-Only-Pass!2026' },
    })
    expect(login.status()).toBe(200)
    const loginData = await login.json() as { csrf_token: string }
    expect(loginData.csrf_token).toBeTruthy()
    expect((await context.cookies()).find((cookie) => cookie.name === 'drillai_session')?.httpOnly).toBe(true)
    const identityResponse = await context.request.get('/api/v1/platform/identity')
    expect(identityResponse.status()).toBe(200)
    expect(await identityResponse.json()).toMatchObject({ auth_enabled: true, role_keys: expect.arrayContaining(['engineer']) })

    const surveyName = `Synthetic frame survey ${tag}`
    const frame = `SYNTHETIC-GRID-${tag}`
    await page.goto(`/wells/${well.id}/surveys`)
    await expect(page.getByTestId('shell-auth-principal')).toContainText('Demo Drilling Engineer')
    await expect(page.getByTestId('shell-role-switch')).toHaveCount(0)
    await page.getByLabel('Select a wellbore').selectOption(bore.id)
    await page.getByRole('button', { name: 'New manual trajectory' }).click()
    await page.getByLabel('Series name').fill(surveyName)
    await page.getByLabel('Trajectory kind').selectOption('actual')
    await page.getByLabel('Vertical datum').selectOption('rkb')
    await page.getByLabel('Reason for this revision').fill('Synthetic input for authenticated browser testing; not field acceptance.')
    for (const [index, md, inclination, azimuth] of [[1, '0', '0', '0'], [2, '500', '5', '2']] as const) {
      await page.getByLabel(`Measured depth ${index}`).fill(md)
      await page.getByLabel(`Inclination ${index}`).fill(inclination)
      await page.getByLabel(`Input azimuth ${index}`).fill(azimuth)
      await page.getByLabel('Azimuth reference').nth(index - 1).selectOption('grid')
      await page.getByLabel('Exact frame identity').nth(index - 1).fill(frame)
    }
    const savedResponse = page.waitForResponse((response) => response.request().method() === 'POST'
      && new URL(response.url()).pathname === `/api/v1/wells/${well.id}/surveys`)
    await page.getByRole('button', { name: 'Calculate and save revision' }).click()
    expect((await savedResponse).status()).toBe(201)
    await expect(page.getByText(/Trajectory revision saved/)).toBeVisible()

    type Survey = { id: string; name: string; wellbore_id: string; kind: string; datum: string;
      station_count: number; calculation_state: string; engineering_acceptance: string; source_document_id: string | null }
    const list = await apiGet<{ items: Survey[] }>(request, `/wells/${well.id}/surveys`)
    const survey = list.items.find((item) => item.name === surveyName)
    expect(survey).toMatchObject({ wellbore_id: bore.id, kind: 'actual', datum: 'rkb', station_count: 2,
      calculation_state: 'formula_derived', engineering_acceptance: 'not_established', source_document_id: null })
    if (!survey) throw new Error('Authenticated synthetic survey was not persisted')
    type Station = { md_si: number; inclination_deg: number; input_azimuth_deg: number;
      input_azimuth_reference: string; input_azimuth_reference_id: string; measured_at: string | null }
    const detail = await apiGet<{ trajectory: { engine_key: string; inputs_hash: string; outputs_hash: string }; stations: Station[] }>(
      request, `/wells/${well.id}/surveys/${survey.id}`,
    )
    expect(detail.trajectory.engine_key).toBe('trajectory.minimum_curvature')
    expect(detail.trajectory.inputs_hash).toMatch(/^[a-f0-9]{64}$/)
    expect(detail.trajectory.outputs_hash).toMatch(/^[a-f0-9]{64}$/)
    expect(detail.stations.map(({ md_si, inclination_deg, input_azimuth_deg }) => [md_si, inclination_deg, input_azimuth_deg]))
      .toEqual([[0, 0, 0], [500, 5, 2]])
    expect(detail.stations.every((station) => station.input_azimuth_reference === 'grid'
      && station.input_azimuth_reference_id === frame && station.measured_at === null)).toBe(true)
    const wrongWell = await request.get(`/api/v1/wells/${wellId}/surveys/${survey.id}`)
    expect(wrongWell.status(), 'a survey must not be read through a different well').toBe(404)
    expectNoFailures(consoleErrors, failedResponses)
  })

  test('a real engineer imports a source-backed DDR and a different real supervisor approves it', async ({
    page, context, request, wellId, consoleErrors, failedResponses,
  }) => {
    void wellId // initialize the authenticated fixture and its separate supervisor/manager sessions
    const tag = Date.now().toString(36)
    const project = await apiPost<{ id: string }>(request, '/projects', { name: `Synthetic DDR auth ${tag}` }, 'wellManager')
    const well = await apiPost<{ id: string }>(request, '/wells', {
      project_id: project.id, name: `SYNTH-DDR-AUTH-${tag}`, well_type: 'development_producer',
    }, 'supervisor')
    const bore = await apiPost<{ id: string }>(request, `/wells/${well.id}/wellbores`, {
      name: 'Main bore', purpose: 'original',
    }, 'supervisor')
    const login = await context.request.post('/api/v1/auth/login', {
      data: { email: 'engineer@demo.drillai.local', password: 'DrillAI-Dev-Only-Pass!2026' },
    })
    expect(login.status()).toBe(200)
    const engineer = await login.json() as { csrf_token: string }
    expect(engineer.csrf_token).toBeTruthy()
    expect((await context.cookies()).find((cookie) => cookie.name === 'drillai_session')?.httpOnly).toBe(true)
    const identityResponse = await context.request.get('/api/v1/platform/identity')
    const identity = await identityResponse.json() as { auth_enabled: boolean; role_keys: string[] }
    expect(identityResponse.status()).toBe(200)
    expect(identity.auth_enabled).toBe(true)
    expect(identity.role_keys).toContain('engineer')

    const summary = `Synthetic source-backed shift ${tag}.`
    const csv = [
      'Report No: 42', 'Date: 2026-11-02', `Well: SYNTH-DDR-AUTH-${tag}`,
      'summary,operation,duration (h),depth md (m),mud weight (ppg)',
      `${summary},Drilling ahead,8,2450,12.5`, '',
    ].join('\n')
    await page.goto(`/wells/${well.id}/documents`)
    await expect(page.getByTestId('shell-auth-principal')).toContainText('Demo Drilling Engineer')
    await expect(page.getByTestId('shell-role-switch')).toHaveCount(0)
    await expect(page.getByTestId('document-upload-wellbore')).toContainText('Main bore')
    await page.getByTestId('document-upload-wellbore').selectOption(bore.id)
    const uploadResponse = page.waitForResponse((response) => response.request().method() === 'POST'
      && new URL(response.url()).pathname === '/api/v1/documents')
    await page.getByTestId('document-upload-file').setInputFiles({
      name: `synthetic-auth-ddr-${tag}.csv`, mimeType: 'text/csv', buffer: Buffer.from(csv, 'utf8'),
    })
    const uploaded = await uploadResponse
    expect(uploaded.status()).toBe(201)
    const upload = await uploaded.json() as { document: { id: string; well_id: string; wellbore_id: string } }
    expect(upload.document).toMatchObject({ well_id: well.id, wellbore_id: bore.id })
    await expect(page.getByText(/Uploaded /)).toBeVisible()
    type RecordRow = { id: string; record_type: string; validation_state: string; payload: Record<string, unknown>; region_id: string | null; page_number: number | null }
    const detail = await apiGet<{ records: RecordRow[] }>(request, `/documents/${upload.document.id}`)
    const source = detail.records.find((record) => record.record_type === 'operation_row' && record.payload.summary === summary)
    const header = detail.records.find((record) => record.record_type === 'report_header'
      && record.payload.report_date === '2026-11-02' && record.payload.report_number === '42')
    expect(source).toBeTruthy()
    expect(header).toBeTruthy()
    expect(source!.validation_state).toBe('extracted')
    expect(source!.region_id).toBeTruthy()
    expect(source!.page_number).not.toBeNull()

    await page.goto(`/wells/${well.id}/daily-reports`)
    await page.getByTestId('daily-report-import-open').click()
    await page.getByTestId('daily-report-import-document').selectOption(upload.document.id)
    await page.getByTestId('daily-report-import-identity-record').selectOption(header!.id)
    await page.getByTestId('daily-report-import-identity-source-report-date').selectOption('payload.report_date')
    await page.getByTestId('daily-report-import-identity-source-report-number').selectOption('payload.report_number')
    await page.getByTestId('daily-report-import-record').selectOption(source!.id)
    await page.getByTestId('daily-report-import-summary-source').selectOption('payload.summary')
    await page.getByTestId('daily-report-import-wellbore').selectOption(bore.id)
    await expect(page.getByTestId('daily-report-import-date')).toHaveValue('2026-11-02')
    await page.getByTestId('daily-report-import-timezone').fill('Europe/Amsterdam')
    await page.getByTestId('daily-report-import-shift').selectOption('day')
    await expect(page.getByTestId('daily-report-import-number')).toHaveValue('42')
    await page.getByTestId('daily-report-import-add-activity').click()
    await page.locator('#import-activity-0-kind').selectOption('operation')
    await page.locator('#import-activity-0-title').fill('Drilling ahead')
    await page.locator('#import-activity-0-duration').fill('8')
    await page.locator('#import-activity-0-duration-unit').selectOption('h')
    await page.locator('#import-activity-0-duration-basis').selectOption('reported')
    await page.locator('#import-activity-0-source').selectOption(source!.id)
    await page.getByTestId('daily-report-classification-preview-0').click()
    await page.getByTestId('daily-report-apply-operation-classification-0').click()
    await expect(page.locator('#import-activity-0-operation')).toHaveValue('drilling')
    await page.getByTestId('daily-report-import-add-measurement').click()
    await page.getByTestId('daily-report-import-measurement-0-parameter').selectOption('mud_weight')
    await page.getByTestId('daily-report-import-measurement-0-value').fill('12.5')
    await page.getByTestId('daily-report-import-measurement-0-unit').selectOption('ppg')
    await page.getByTestId('daily-report-import-measurement-0-source').selectOption(source!.id)
    await page.getByTestId('daily-report-import-submit').click()
    await expect(page.getByTestId('daily-report-import-form')).toHaveCount(0)
    const reports = await apiGet<{ items: Array<{ id: string; report_number: string }> }>(request, `/wells/${well.id}/daily-reports?limit=20`)
    const report = reports.items.find((item) => item.report_number === '42')
    expect(report).toBeTruthy()
    const path = `/wells/${well.id}/daily-reports/${report!.id}`
    type Revision = { status: string; edit_version: number; source_document_id: string; source_kind: string; summary: string;
      submitted_by: string | null; decided_by: string | null;
      activities: Array<Record<string, unknown>>; measurements: Array<Record<string, unknown>>;
      reconciliation: Array<{ resolution_state: string; source_document_id: string; source_record_id: string; source_region_id: string; source_page_number: number }> }
    const imported = await apiGet<{ latest_revision: Revision }>(request, path)
    expect(imported.latest_revision).toMatchObject({ source_kind: 'import', source_document_id: upload.document.id, summary })
    expect(imported.latest_revision.activities[0]).toMatchObject({ source_document_id: upload.document.id, source_record_id: source!.id, source_region_id: source!.region_id, source_page_number: source!.page_number })
    expect(imported.latest_revision.measurements[0]).toMatchObject({ source_document_id: upload.document.id, source_record_id: source!.id, source_region_id: source!.region_id, source_page_number: source!.page_number })
    expect(imported.latest_revision.reconciliation).toHaveLength(5)
    expect(imported.latest_revision.reconciliation.every((item) => item.resolution_state === 'proposed' && item.source_document_id === upload.document.id)).toBe(true)
    const headerProposals = imported.latest_revision.reconciliation.filter((item) => item.source_record_id === header!.id)
    const rowProposals = imported.latest_revision.reconciliation.filter((item) => item.source_record_id === source!.id)
    expect(headerProposals).toHaveLength(2)
    expect(rowProposals).toHaveLength(3)
    expect(headerProposals.every((item) => item.source_region_id === header!.region_id && item.source_page_number === header!.page_number)).toBe(true)
    expect(rowProposals.every((item) => item.source_region_id === source!.region_id && item.source_page_number === source!.page_number)).toBe(true)
    const decisions = page.getByTestId('daily-report-reconciliation').locator('select')
    await expect(decisions).toHaveCount(5)
    for (const decision of await decisions.all()) await decision.selectOption('accepted')
    await page.getByTestId('daily-report-reconciliation-reason').fill('Compared each synthetic proposal with the source CSV.')
    await page.getByTestId('daily-report-reconciliation-submit').click()
    await expect(page.getByText('Every source proposal has a recorded disposition.')).toBeVisible()
    await page.getByTestId('daily-report-submit').click()
    await page.getByTestId('daily-report-action-reason').fill('Submit synthetic report for independent review.')
    await page.getByTestId('daily-report-action-confirm').click()
    await expect(page.getByTestId('daily-report-approve')).toBeDisabled()
    const submitted = await apiGet<{ latest_revision: Revision }>(request, path)
    expect(submitted.latest_revision.status).toBe('submitted')
    expect(submitted.latest_revision.submitted_by).toBeTruthy()
    expect(submitted.latest_revision.reconciliation.every((item) => item.resolution_state === 'accepted')).toBe(true)
    const refused = await context.request.post(`/api/v1${path}/revisions/1/approve`, {
      headers: { 'X-CSRF-Token': engineer.csrf_token },
      data: { expected_edit_version: submitted.latest_revision.edit_version, reason: 'Self-approval must be refused.' },
    })
    expect(refused.status()).toBe(403)
    const refusal = await refused.json() as { error: { code: string; message: string } }
    expect(refusal.error.code).toBe('security.permission_denied')
    // This principal lacks approval permission, so this refusal alone does not prove the separate
    // submitter/reviewer rule for someone who otherwise has approval authority.
    expect(refusal.error.message).toContain('daily_report.approve')

    await page.goto('/login')
    await page.getByTestId('shell-logout-button').click()
    await expect(page.getByTestId('shell-unauthenticated')).toBeVisible()
    await page.getByTestId('shell-login-link').click()
    await page.getByTestId('login-email-input').fill('supervisor@demo.drillai.local')
    await page.getByTestId('login-password-input').fill('DrillAI-Dev-Only-Pass!2026')
    await page.getByTestId('login-submit-button').click()
    await expect(page.getByTestId('shell-auth-principal')).toContainText('Demo Drilling Supervisor')
    await page.goto(`/wells/${well.id}/daily-reports?report=${report!.id}`)
    await expect(page.getByTestId('daily-report-approve')).toBeEnabled()
    await page.getByTestId('daily-report-approve').click()
    await page.getByTestId('daily-report-action-reason').fill('Independent review checked the source and accepted proposals.')
    await page.getByTestId('daily-report-action-confirm').click()
    await expect(page.getByTestId('daily-report-detail')).toContainText('Approved')
    const approved = await apiGet<{ latest_revision: Revision }>(request, path)
    expect(approved.latest_revision.status).toBe('approved')
    expect(approved.latest_revision.decided_by).toBeTruthy()
    expect(approved.latest_revision.decided_by).not.toBe(approved.latest_revision.submitted_by)
    expect(approved.latest_revision.source_document_id).toBe(upload.document.id)
    expectNoFailures(consoleErrors, failedResponses, {
      allowed: [
        { kind: 'http', method: 'GET', pathname: '/api/v1/platform/identity', query: '', status: 401, maxMatches: 2, reason: 'identity refresh after engineer logout before supervisor login' },
        { kind: 'http', method: 'GET', pathname: '/api/v1/health/ready', query: '', status: 401, maxMatches: 2, reason: 'readiness refresh after engineer logout before supervisor login' },
      ],
    })
  })

  test('a decision taken in another tab reads as a conflict and reconciles to the record', async ({
    page, wellId, workflowId,
    context,
    request,
    consoleErrors,
    failedResponses,
  }) => {
    const runId = await startRunFromStudio(page, workflowId, wellId)
    const envelope = await apiGet<{ run: { status: string }; pending_approval?: { id: string } | null }>(
      request,
      `/runs/${runId}`,
      'supervisor',
    )
    expect(envelope.run.status).toBe('waiting_approval')
    const approvalId = envelope.pending_approval?.id
    if (!approvalId) throw new Error('the waiting-approval run must expose its pending approval id')

    // Two tabs of the same manager session see the same approval. The second tab has to stay on
    // the snapshot it read *before* the decision — a stale screen is the state under test — so the one
    // thing that would reconcile it within a frame is cut: its live stream. This is `routeWebSocket`,
    // the same mechanism the checkpoint-3 journeys use to state exactly when a transport failed; the
    // server is not stood in for, and no HTTP response is mocked.
    await signInAs(page, 'manager', runId)
    const other = await context.newPage()
    await other.routeWebSocket(/\/runs\/[^/]+\/events\/stream/, (socket) => {
      socket.onMessage(() => {})
    })
    await other.goto(`/runs?run=${runId}`)
    await expect(other.getByTestId('approval-approve')).toBeVisible()

    // The first tab decides it, and the decision is confirmed against the server rather than
    // against a redraw of the first screen. This used to wait for that redraw, which a slow run made
    // long enough for the second screen's five-second inbox refresh to drop the button first — the
    // journey passed only while it won that race.
    await page.getByTestId('approval-approve').click()
    await expect
      .poll(
        async () =>
          (await apiGet<ApprovalEnvelope>(request, `/approvals/${approvalId}`, 'wellManager')).approval
            .status,
        { timeout: 20_000, message: 'the server must hold the first decision before the second is sent' },
      )
      .toBe('approved')

    // The second tab is now stale, and its decision is refused by the server.
    await other.getByTestId('approval-approve').click()
    const state = errorState(other)
    await expect(state).toBeVisible()
    await expect(state).toHaveAttribute('data-error-kind', 'conflict')
    await expect(state).toHaveAttribute('data-http-status', '409')
    await expect(state).toContainText(/already|conflict|state/i)
    await expect(state).not.toContainText(/unreachable/i)

    // A conflict is not fixed by sending the decision again, so there is no retry — but the screen is
    // out of date, and the one useful action is to read the record that actually exists. It is the
    // operator who asks for that; the page does not silently rewrite itself underneath them.
    await expect(state.getByRole('button', { name: /retry/i })).toHaveCount(0)
    const reconcile = state.getByTestId('error-reconcile')
    await expect(reconcile).toBeVisible()
    await reconcile.click()

    await expect(other.getByTestId('approval-record')).toBeVisible({ timeout: 20_000 })
    await expect(other.getByText(/approved/i).first()).toBeVisible()
    await expect(other.getByTestId('approval-approve')).toHaveCount(0)
    // The first tab settled on the decision too, which is asserted here rather than
    // before the second tab acted: it is evidence about this screen, not a gate on that click.
    await expect(page.getByTestId('approval-approve')).toHaveCount(0, { timeout: 20_000 })

    // The decision that stands is the first one, and nothing the second tab sent changed it.
    const decided = await apiGet<ApprovalEnvelope>(request, `/approvals/${approvalId}`, 'wellManager')
    expect(decided.approval.status).toBe('approved')

    await other.close()
    expectNoFailures(consoleErrors, failedResponses, {
      allowed: [
        {
          kind: 'http', method: 'GET', pathname: '/api/v1/platform/identity', query: '', status: 401,
          maxMatches: 2, reason: 'shell identity refresh after real logout before interactive login',
        },
        {
          kind: 'http', method: 'GET', pathname: '/api/v1/health/ready', query: '', status: 401,
          maxMatches: 2, reason: 'shell readiness refresh after real logout before interactive login',
        },
        {
          kind: 'http',
          method: 'POST',
          pathname: '/api/v1/approvals/:approvalId/decide',
          query: '',
          status: 409,
          maxMatches: 1,
          reason:
            'the second tab submits a stale approval decision and asserts the server rejects it as a conflict',
        },
      ],
    })
  })

  test('a network that goes away is a connection problem, and it recovers when the network returns', async ({
    page, wellId,
    context,
    consoleErrors,
    failedResponses,
  }) => {
    void wellId // activate the same-stack authenticated session
    // Both screens are visited while the network is up, so the failure under test is a data read and
    // not a module the browser could not fetch.
    await page.goto('/runs')
    await waitForLoaded(page)
    await page.goto('/wells')
    await waitForLoaded(page)

    // With no network at all, a read has no HTTP status and no response body. The interface must not
    // invent either: the request never reached anything.
    await context.setOffline(true)
    await page.getByRole('link', { name: 'Runs' }).click()

    const state = errorState(page)
    await expect(state).toBeVisible({ timeout: 30_000 })
    await expect(state).toHaveAttribute('data-error-kind', 'network')
    await expect(state).toContainText(/unreachable|connection/i)
    // The retry is the point of this state: a connection can come back.
    await expect(state.getByRole('button', { name: /retry/i })).toBeVisible()
    // It is not reported as anything the server said.
    await expect(state).not.toContainText(/not found/i)
    await expect(state).not.toContainText(/timed out/i)

    await context.setOffline(false)
    await state.getByRole('button', { name: /retry/i }).click()
    await expect(errorState(page)).toHaveCount(0, { timeout: 30_000 })
    await expect(page.getByRole('table').or(page.getByText(/no workflow runs yet/i)).first()).toBeVisible()
    expectNoFailures(consoleErrors, failedResponses, {
      allowed: [
        {
          kind: 'network',
          method: 'GET',
          pathname: '/api/v1/runs',
          query: '?limit=100',
          errorText: 'net::ERR_INTERNET_DISCONNECTED',
          maxMatches: 4,
          reason:
            'the journey takes the browser offline while loading runs, then verifies the connection error and recovery',
        },
        {
          kind: 'network',
          method: 'GET',
          pathname: '/api/v1/approvals',
          query: '?status=pending',
          errorText: 'net::ERR_INTERNET_DISCONNECTED',
          maxMatches: 4,
          reason:
            'the offline runs screen also loads its pending-approval count and recovers after reconnecting',
        },
      ],
    })
  })
})
