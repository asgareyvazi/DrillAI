/**
 * The existing development-identity switch test is retained in the dedicated development-client project.
 * Production omits that development control; the other journeys use real authenticated sessions.
 * The other four event-stream journeys use real sessions in run-events-auth.spec.ts.
 */

import {
  apiGet,
  clearPendingApproval,
  expect,
  expectNoFailures,
  fixtures,
  selectRole,
  startRunFromStudio,
  test,
  type ApiRequest,
} from './fixtures'
import type { Page } from '@playwright/test'

type RunEventRow = { id: string; run_id: string; seq: number; type: string; message: string | null }

type RunEnvelope = {
  run: { id: string; status: string; pending_approval_id: string | null }
  events: RunEventRow[]
  pending_approval?: { id: string; title: string } | null
}

/** One connection the page opened, as the harness saw it. */
interface ObservedSocket {
  url: string
  /** Drop this connection the way a network would: the page sees the socket close unexpectedly. */
  drop: (code?: number) => Promise<void>
  closed: Promise<{ code: number | undefined; reason: string | undefined }>
}

/**
 * Watch every event-stream socket the page opens, without standing in for the server.
 *
 * `routeWebSocket` intercepts the connection, connects it to the real backend and forwards in both
 * directions automatically; the only thing this does is keep a handle, so a test can state exactly
 * when the transport failed.
 */
async function observeStreamSockets(page: Page): Promise<ObservedSocket[]> {
  const observed: ObservedSocket[] = []
  await page.routeWebSocket(/\/runs\/[^/]+\/events\/stream/, (ws) => {
    const server = ws.connectToServer()
    const closed = new Promise<{ code: number | undefined; reason: string | undefined }>((resolve) => {
      ws.onClose((code, reason) => {
        // Not forwarded by default once a handler is set: the page-side close must reach the server,
        // and the server-side close must reach the page, or this would be a mock rather than a relay.
        void server.close({ code, reason })
        resolve({ code, reason })
      })
      server.onClose(async (code, reason) => {
        await ws.close({ code, reason })
        resolve({ code, reason })
      })
    })
    observed.push({
      url: ws.url(),
      drop: async (code = 1001) => {
        await ws.close({ code, reason: 'e2e: the transport dropped' })
      },
      closed,
    })
  })
  return observed
}

function envelopeEvents(request: ApiRequest, runId: string, role: Parameters<typeof apiGet>[2]) {
  return apiGet<RunEnvelope>(request, `/runs/${runId}`, role)
}

test.describe('run monitor: live events over the real socket', { tag: '@dev-identity' }, () => {
  test('changing identity replaces the socket rather than reusing another principal’s stream', async ({
    page,
    request,
    consoleErrors, failedResponses,
    wellId,
  }) => {
    const sockets = await observeStreamSockets(page)
    const runId = await startRunFromStudio(page, fixtures().workflow_id, wellId)
    await expect(page.getByTestId('run-stream-status')).toHaveAttribute('data-stream-state', 'live')

    await selectRole(page, 'viewer')

    await expect
      .poll(() => sockets.length, { message: 'the new identity must open its own stream' })
      .toBeGreaterThan(1)
    const closed = await Promise.race([
      (sockets[0] as ObservedSocket).closed,
      new Promise<null>((resolve) => setTimeout(() => resolve(null), 5000)),
    ])
    expect(closed, 'the previous identity’s socket must be closed, not reused').not.toBeNull()

    // The run is still the run: a viewer may read it, and the page says so from REST.
    const shownRunId = new URL(page.url()).searchParams.get('run') ?? ''
    expect(shownRunId).toBe(runId)
    const envelope = await envelopeEvents(request, shownRunId, 'viewer')
    expect(envelope.run.status).toBe('waiting_approval')

    await clearPendingApproval(request, runId, 'Cleanup after the identity-switch journey.')
    expectNoFailures(consoleErrors, failedResponses)
  })


})
