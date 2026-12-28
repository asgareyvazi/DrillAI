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
import { apiGet, clearPendingApproval, startRunFromStudio, test } from './authenticated-fixtures'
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
    await items.nth(1).getByRole('button', { name: 'Open document' }).click()
    await expect(panel).toContainText('Run a dry run or a real promotion to see the plan.')
    await expect(panel.getByText('dry run', { exact: true })).toHaveCount(0)
    await items.nth(0).getByRole('button', { name: 'Open document' }).click()
    await expect(panel.getByText('dry run', { exact: true })).toBeVisible()
    expectNoFailures(consoleErrors, failedResponses)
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
