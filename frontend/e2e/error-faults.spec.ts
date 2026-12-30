/**
 * Checkpoint 4 — the failures a healthy server cannot produce on request, in a real browser.
 *
 * These journeys run against a second instance of the same API, configured with deterministic fault
 * injection (`DRILLAI_E2E_FAULTS`), and a second build of the same client with a short request
 * deadline. Nothing is intercepted in the browser: the page issues ordinary requests and the server
 * answers them badly, or does not answer them at all. What the journeys assert is what an operator
 * would read on the screen.
 *
 * The three failures here are the ones where a wrong classification is most expensive:
 *
 *   * a real deadline exceeded while the server is still working — must read as *timed out*, and the
 *     abandoned request must be abandoned at the connection, not merely ignored;
 *   * a response that arrives but is not the contract — must read as an unreadable response with a
 *     request id, never as an outage;
 *   * an unhandled server fault — must read as a server failure, name the request, and offer a retry.
 *
 * The last journey is the other direction: a request the *page* abandons on purpose. A cancellation
 * is not a failure, and the assertions are the absence of the things a failure would produce — an
 * error state, a console error, and a stale response replacing what the operator is now looking at.
 */

import {
  clearPendingApproval,
  expect,
  expectNoFailures,
  seededIds,
  startRunFromStudio,
  test,
} from './fixtures'
import type { APIRequestContext, Page } from '@playwright/test'

type FaultRule = { method: string; path: string; mode: string; delay_ms?: number }

const errorState = (page: Page) => page.getByTestId('error-state')
const production = process.env.DRILLAI_E2E_PRODUCTION === 'true'
const managerCsrf = new WeakMap<APIRequestContext, string>()

async function logIn(request: APIRequestContext, email: string): Promise<string> {
  const response = await request.post('/api/v1/auth/login', {
    data: { email, password: 'DrillAI-Dev-Only-Pass!2026' },
  })
  expect(response.ok(), `synthetic session login: ${response.status()}`).toBeTruthy()
  const session = await response.json() as { csrf_token: string }
  expect(session.csrf_token).toBeTruthy()
  return session.csrf_token
}

async function finishFaultRun(request: APIRequestContext, runId: string, note: string): Promise<void> {
  if (!production) return clearPendingApproval(request, runId, note)
  const csrf = managerCsrf.get(request)
  if (!csrf) throw new Error('the isolated fault stack has no manager session')
  const result = await request.get(`/api/v1/runs/${runId}`)
  expect(result.ok()).toBeTruthy()
  const envelope = await result.json() as { run: { status: string }; pending_approval?: { id: string } | null }
  if (envelope.run.status !== 'waiting_approval' || !envelope.pending_approval) return
  const decision = await request.post(`/api/v1/approvals/${envelope.pending_approval.id}/decide`, {
    headers: { 'X-CSRF-Token': csrf }, data: { decision: 'approved', note, resume: true },
  })
  expect(decision.ok(), `real manager approval: ${decision.status()}`).toBeTruthy()
}

async function startFaultRun(page: Page, workflowId: string, wellId: string): Promise<string> {
  if (!production) return startRunFromStudio(page, workflowId, wellId)
  await page.goto(`/workflows?workflow=${workflowId}`)
  await expect(page.getByTestId('shell-auth-principal')).toContainText('Demo Drilling Supervisor')
  await expect(page.getByTestId('shell-role-switch')).toHaveCount(0)
  await page.getByLabel('Run context').selectOption(wellId)
  await page.getByRole('button', { name: 'Start run' }).click()
  await expect(page).toHaveURL(/\/runs\?run=/)
  const runId = new URL(page.url()).searchParams.get('run')
  expect(runId).toBeTruthy()
  return runId as string
}

async function faultSeededIds(request: APIRequestContext): Promise<{ workflowId: string; wellId: string }> {
  if (!production) return seededIds(request)
  const workflows = await request.get('/api/v1/workflows')
  const wells = await request.get('/api/v1/wells')
  expect(workflows.ok()).toBeTruthy()
  expect(wells.ok()).toBeTruthy()
  const workflowRows = await workflows.json() as { items: Array<{ id: string; name: string }> }
  const wellRows = await wells.json() as { items: Array<{ id: string; name: string }> }
  const workflow = workflowRows.items.find((item) => item.name === 'Daily Drilling Intelligence')
  const well = wellRows.items.find((item) => item.name.startsWith('SYNTH-DEMO-01'))
  if (!workflow || !well) throw new Error('the fault stack must contain its synthetic workflow and well')
  return { workflowId: workflow.id, wellId: well.id }
}

async function arm(request: APIRequestContext, rule: FaultRule): Promise<void> {
  const response = await request.post('/api/v1/__faults/arm', { data: rule })
  expect(response.ok()).toBeTruthy()
  const payload = await response.json() as { armed: FaultRule[] }
  expect(payload.armed.some((entry) => entry.path === rule.path && entry.mode === rule.mode)).toBeTruthy()
}

async function disarm(request: APIRequestContext): Promise<void> {
  const response = await request.post('/api/v1/__faults/disarm', { data: {} })
  expect(response.ok()).toBeTruthy()
}

/**
 * Every request the page sent to a path, in order.
 *
 * This is a listener, not an interception: the page's requests are untouched, and the count is
 * evidence about the client's retry policy — bounded, or a storm.
 */
function countRequests(page: Page, path: string): { count: () => number } {
  let count = 0
  page.on('request', (sent) => {
    if (new URL(sent.url()).pathname === path) count += 1
  })
  return { count: () => count }
}

// Two journeys here start real runs, wait out a six-second hold and then wait again past the point
// the abandoned response would have arrived. That is longer than a normal interaction budget, and it
// is on purpose: the timing *is* the thing being checked.
test.describe.configure({ timeout: 180_000 })

test.describe('failures the server must be asked to produce', () => {
  test.beforeEach(async ({ context, request }) => {
    if (production) {
      await logIn(context.request, 'supervisor@demo.drillai.local')
      managerCsrf.set(request, await logIn(request, 'manager@demo.drillai.local'))
    }
  })
  test.afterEach(async ({ request }) => {
    await disarm(request)
  })

  test('stopping a batch leaves only the in-flight upload sent until the user resumes', async ({
    page, request, consoleErrors, failedResponses,
  }) => {
    const { wellId } = await faultSeededIds(request)
    const tag = Date.now().toString(36)
    const names = [`stop-first-${tag}.txt`, `stop-second-${tag}.txt`, `stop-third-${tag}.txt`]
    await page.goto(`/wells/${wellId}/documents`)
    if (production) {
      // The API login sets the HttpOnly cookie, but the page must also complete its own identity
      // read to obtain its CSRF synchronizer before sending a state-changing request.
      await expect(page.getByTestId('shell-auth-principal')).toContainText('Demo Drilling Supervisor')
      await expect(page.getByTestId('shell-role-switch')).toHaveCount(0)
    }
    await expect(page.getByTestId('document-upload-file')).toBeEnabled()
    // A bounded server-side hold allows an operator to stop the queue while the first POST is
    // genuinely in flight. It is shorter than the fault client's deadline and intercepts nothing.
    await arm(request, { method: 'POST', path: '/api/v1/documents', mode: 'slow', delay_ms: 1_500 })
    const sent: string[] = []
    page.on('request', (sentRequest) => {
      if (sentRequest.method() === 'POST' && new URL(sentRequest.url()).pathname === '/api/v1/documents') {
        sent.push(sentRequest.url())
      }
    })
    const firstResponse = page.waitForResponse((response) => response.request().method() === 'POST'
      && new URL(response.url()).pathname === '/api/v1/documents')
    await page.getByTestId('document-upload-file').setInputFiles(names.map((name) => ({
      name, mimeType: 'text/plain', buffer: Buffer.from(`Synthetic upload ${name}\n`),
    })))
    await page.getByRole('button', { name: 'Stop queued files' }).click()
    await expect(page.getByText('Not sent. The current upload, if any, may still finish.')).toHaveCount(2)
    const first = await firstResponse
    if (production) expect(first.request().headers()['x-csrf-token'], 'the browser must send its CSRF token').toBeTruthy()
    if (first.status() !== 201) {
      const payload: unknown = await first.json().catch(() => null)
      const code = typeof payload === 'object' && payload !== null && 'error' in payload
        && typeof payload.error === 'object' && payload.error !== null && 'code' in payload.error
        && typeof payload.error.code === 'string' && /^[a-z0-9_.-]{1,80}$/.test(payload.error.code)
        ? payload.error.code : 'unavailable'
      expect(first.status(), `first upload failed with safe error code ${code}`).toBe(201)
    }
    expect(first.status()).toBe(201)
    await expect(page.getByTestId('document-upload-batch')).toContainText('Processed 1 of 3 files')
    await expect(page.getByRole('button', { name: 'Discard unsent files and clear results' })).toBeVisible()
    expect(sent).toHaveLength(1)
    const before = await request.get(`/api/v1/documents?well_id=${wellId}`)
    expect(before.ok()).toBeTruthy()
    const beforeItems = await before.json() as { items: Array<{ title: string }> }
    expect(beforeItems.items.filter((item) => names.includes(item.title)).map((item) => item.title)).toEqual([names[0]])
    // The stopped queue must still protect against a browser reload, not just the in-flight upload.
    // Cancel the actual Chromium dialog and confirm the memory-only queue is still present.
    const dialogPromise = page.waitForEvent('dialog', { timeout: 15_000 })
    // Schedule the browser's own reload; awaiting page.reload after a dismissed beforeunload would
    // wait for a navigation that the user deliberately cancelled.
    await page.evaluate(() => { window.setTimeout(() => window.location.reload(), 0) })
    const dialog = await dialogPromise
    expect(dialog.type()).toBe('beforeunload')
    await dialog.dismiss()
    await expect(page.getByText('Not sent. The current upload, if any, may still finish.')).toHaveCount(2)
    await expect(page.getByText(/navigating within the app may leave without warning/)).toBeVisible()
    expect(sent).toHaveLength(1)
    await disarm(request)
    await page.getByRole('button', { name: 'Upload unsent files' }).click()
    await expect(page.getByTestId('document-upload-batch')).toContainText('Processed 3 of 3 files')
    expect(sent).toHaveLength(3)
    const after = await request.get(`/api/v1/documents?well_id=${wellId}`)
    expect(after.ok()).toBeTruthy()
    const afterItems = await after.json() as { items: Array<{ title: string; well_id: string }> }
    const uploaded = afterItems.items.filter((item) => names.includes(item.title))
    expect(uploaded.map((item) => item.title).sort()).toEqual([...names].sort())
    expect(uploaded.every((item) => item.well_id === wellId)).toBe(true)
    expectNoFailures(consoleErrors, failedResponses)
  })

  test('a deadline the server is still holding reads as "timed out", and the request was really cancelled', async ({
    page,
    request,
    consoleErrors,
    failedResponses,
    networkFailures,
  }) => {
    const wellsPath = '/api/v1/wells'
    const requests = countRequests(page, wellsPath)
    // What the browser's network stack says about the requests the page gave up on. This is the part
    // a passing UI assertion cannot show: a client that merely stopped listening would leave the
    // requests as completed, and this list would be empty.
    const abandoned: string[] = []
    page.on('requestfailed', (sent) => {
      if (new URL(sent.url()).pathname === wellsPath) abandoned.push(sent.failure()?.errorText ?? '')
    })

    // The server is slower than this stack's deadline (three seconds), and stays slower: the answer it
    // eventually sends is one nobody is waiting for any more.
    await arm(request, { method: 'GET', path: wellsPath, mode: 'slow', delay_ms: 20_000 })
    await page.goto('/wells')

    const state = errorState(page)
    await expect(state).toBeVisible({ timeout: 30_000 })
    await expect(state).toHaveAttribute('data-error-kind', 'timeout')
    await expect(state).toContainText(/timed out/i)
    await expect(state).not.toContainText(/unreachable/i)
    // A deadline is about time, so trying again is sensible.
    await expect(state.getByRole('button', { name: /retry/i })).toBeVisible()

    expect(abandoned.length, 'the deadline must cancel the request it abandoned').toBeGreaterThan(0)
    expect(abandoned.some((text) => /ABORT|ERR_/.test(text)), `browser said: ${abandoned.join(', ')}`).toBeTruthy()
    const deadlineFailures = networkFailures.filter((failure) => {
      const url = new URL(failure.url)
      return url.pathname === wellsPath && url.search === '?limit=200'
    })
    // React StrictMode remounts effects in the development build only. The production bundle
    // sends three deadline attempts, without the additional dev-only superseded fetch.
    const production = process.env.DRILLAI_E2E_PRODUCTION === 'true'
    expect(deadlineFailures.length, 'all timed-out and superseded reads must be observed').toBe(production ? 3 : 4)
    expect(
      deadlineFailures.filter((failure) => failure.signalReason === 'TimeoutError'),
      'the three retry attempts must carry the exact client-deadline signal reason',
    ).toHaveLength(3)
    expect(
      deadlineFailures.filter((failure) => failure.disposition === 'caller_abort'),
      'only the development remount may add a superseded caller-aborted fetch',
    ).toHaveLength(production ? 0 : 1)

    // Retrying a deadline is reasonable; retrying it for ever is not.
    const attemptsWhenSettled = requests.count()
    await page.waitForTimeout(4_000)
    expect(requests.count(), 'automatic retries must stop once the failure has settled').toBe(
      attemptsWhenSettled,
    )

    // Past the point where the abandoned responses arrive, the screen still shows the deadline: an
    // answer nobody is waiting for must not replace what the operator is reading.
    await page.waitForTimeout(16_000)
    await expect(state).toHaveAttribute('data-error-kind', 'timeout')
    await expect(state).toBeVisible()

    // And the page recovers for real once the server answers in time again.
    await disarm(request)
    await state.getByRole('button', { name: /retry/i }).click()
    await expect(errorState(page)).toHaveCount(0, { timeout: 30_000 })
    await expect(page.getByRole('table').or(page.getByText(/no wells/i)).first()).toBeVisible()
    expectNoFailures(consoleErrors, failedResponses, {
      allowed: [
        {
          kind: 'network',
          method: 'GET',
          pathname: '/api/v1/wells',
          query: '?limit=200',
          errorText: 'net::ERR_ABORTED',
          signalReason: 'TimeoutError',
          maxMatches: 3,
          reason:
            'the three retry attempts exceed the three-second client deadline and the UI asserts timeout',
        },
      ],
    })
  })

  test('a response that is not the contract is a protocol failure with a request id, not an outage', async ({
    page,
    request,
    consoleErrors, failedResponses,
  }) => {
    const wellsPath = '/api/v1/wells'
    await arm(request, { method: 'GET', path: wellsPath, mode: 'malformed' })

    await page.goto('/wells')
    const state = errorState(page)
    await expect(state).toBeVisible({ timeout: 30_000 })

    await expect(state).toHaveAttribute('data-error-kind', 'malformed')
    await expect(state).toContainText(/could not read|contract/i)
    await expect(state).not.toContainText(/unreachable/i)
    // The response arrived, so it has a request id: reacting to a protocol disagreement without one
    // would leave an operator with nothing to quote to whoever can look the request up.
    // The request id on the screen is the one the server sent — that is what makes it usable in a log.
    await expect(state.getByTestId('error-request-id')).not.toBeEmpty()

    // Nothing is fixed by asking again in the same way, and the page must not pretend otherwise.
    await expect(state.getByRole('button', { name: /retry/i })).toHaveCount(0)

    await disarm(request)
    await page.reload()
    await expect(errorState(page)).toHaveCount(0, { timeout: 30_000 })
    await expect(page.getByRole('table').or(page.getByText(/no wells/i)).first()).toBeVisible()
    expectNoFailures(consoleErrors, failedResponses)
  })

  test('an unhandled server fault names the request, says it was the server, and can be retried', async ({
    page,
    request,
    consoleErrors,
    failedResponses,
  }) => {
    const wellsPath = '/api/v1/wells'
    await arm(request, { method: 'GET', path: wellsPath, mode: 'unhandled' })

    // Every id the server put on *its own* answers, so the assertion below compares the screen with
    // what really came back rather than merely checking that the line is not empty. The read may be
    // attempted more than once (a server fault is worth retrying), and the screen reports the answer
    // that ended it, so the comparison is against the set, not against one arbitrary attempt.
    const servedIds: string[] = []
    page.on('response', (answer) => {
      if (new URL(answer.url()).pathname !== wellsPath) return
      const id = answer.headers()['x-request-id']
      if (id) servedIds.push(id)
    })

    await page.goto('/wells')
    const state = errorState(page)
    await expect(state).toBeVisible({ timeout: 30_000 })

    await expect(state).toHaveAttribute('data-error-kind', 'server')
    await expect(state).toHaveAttribute('data-http-status', '500')
    await expect(state).toContainText(/server/i)
    // The distinction that matters: a 500 is the server failing, not the network being gone.
    await expect(state).not.toContainText(/unreachable/i)
    await expect(state).not.toContainText(/timed out/i)
    // The request id on the screen is one the server really sent — that is what makes it usable in a
    // log, and it is the difference between quoting something and inventing something.
    const shown = (await state.getByTestId('error-request-id').textContent()) ?? ''
    expect(servedIds.length, 'the failing answers must carry an id at all').toBeGreaterThan(0)
    expect(
      servedIds.some((id) => shown.includes(id)),
      `the id on screen must be one the server sent — screen said "${shown}", server sent ${servedIds.join(', ')}`,
    ).toBeTruthy()
    await expect(state.getByRole('button', { name: /retry/i })).toBeVisible()

    await disarm(request)
    await state.getByRole('button', { name: /retry/i }).click()
    await expect(errorState(page)).toHaveCount(0, { timeout: 30_000 })
    await expect(page.getByRole('table').or(page.getByText(/no wells/i)).first()).toBeVisible()
    expectNoFailures(consoleErrors, failedResponses, {
      allowed: [
        {
          kind: 'http',
          method: 'GET',
          pathname: '/api/v1/wells',
          query: '?limit=200',
          status: 500,
          maxMatches: 4,
          reason:
            'the journey turns on fault injection for the wells list, observes its bounded automatic ' +
            'retry requests, and asserts that the interface reports the server error it asked for',
        },
      ],
    })
  })

  test('a slow read the operator navigates away from is cancelled, not reported, and cannot replace the screen', async ({
    page,
    request,
    consoleErrors,
    failedResponses,
    networkFailures,
  }) => {
    // Two real runs, started the way an operator starts them, so there is something to switch between.
    const { workflowId, wellId } = await faultSeededIds(request)
    const first = await startFaultRun(page, workflowId, wellId)
    await finishFaultRun(request, first, 'Finished so the second run can start.')
    const second = await startFaultRun(page, workflowId, wellId)
    await finishFaultRun(request, second, 'Cleanup after the cancellation journey.')

    // What the browser's network stack says about the request the page gave up on. This is the
    // evidence that the abandonment reached the connection rather than being merely ignored: a client
    // that only stopped listening would leave the request to complete, and the answer nobody wanted
    // would still arrive.
    //
    // `fetch` only: the run's event stream is torn down on the switch too, and a socket close is
    // reported as a failed request. Counting that would make the assertion pass for the wrong reason.
    let switched = false
    const outcomes: string[] = []
    page.on('requestfailed', (sent) => {
      if (sent.resourceType() !== 'fetch') return
      if (sent.url().includes(`/api/v1/runs/${first}`)) {
        outcomes.push(`failed:${switched ? 'after' : 'before'}`)
      }
    })
    page.on('requestfinished', (sent) => {
      if (sent.resourceType() !== 'fetch') return
      if (sent.url().includes(`/api/v1/runs/${first}`)) {
        outcomes.push(`finished:${switched ? 'after' : 'before'}`)
      }
    })

    // The delay is deliberately *shorter* than this stack's three-second deadline, so the deadline
    // cannot be what ends the request: only the operator navigating away can. Nothing else is
    // touched, so the list and the second run answer normally.
    await arm(request, { method: 'GET', path: `/api/v1/runs/${first}`, mode: 'slow', delay_ms: 2_000 })

    await page.goto(`/runs?run=${first}`)
    // The read of the first run is in flight and will not answer for two seconds.
    await expect(page.getByRole('link', { name: second })).toBeVisible({ timeout: 30_000 })
    // Switching to the second run abandons it.
    switched = true
    await page.getByRole('link', { name: second }).click()

    await expect(page.getByText(second, { exact: false }).first()).toBeVisible()
    await expect(page.getByText(/selected run/i).first()).toBeVisible()
    // A cancelled request is silent: no error state, no outage wording.
    await expect(errorState(page)).toHaveCount(0)

    // And it is really cancelled: the transport reports it as failed, rather than letting the request
    // run to completion and quietly ignoring the answer.
    await expect
      .poll(() => outcomes.filter((outcome) => outcome === 'failed:after').length, {
        timeout: 15_000,
        message: 'switching runs must cancel the request it abandoned',
      })
      .toBeGreaterThan(0)
    await expect
      .poll(
        () => networkFailures.some((failure) => {
          const url = new URL(failure.url)
          return url.pathname === `/api/v1/runs/${first}` && failure.method === 'GET' &&
            failure.errorText === 'net::ERR_ABORTED' && failure.signalReason === 'AbortError' &&
            failure.disposition === 'caller_abort'
        }),
        { timeout: 15_000, message: 'the superseded run fetch must carry its own caller AbortError signal' },
      )
      .toBe(true)

    // The delay is shorter than this stack's own deadline, so the deadline cannot be what ended the
    // request — and a request that was merely ignored would appear here as having completed.
    await page.waitForTimeout(3_000)
    expect(
      outcomes.filter((outcome) => outcome === 'finished:after'),
      `an abandoned read reported: ${outcomes.join(', ')}`,
    ).toEqual([])

    // Wait past the point where the abandoned response would have arrived, and check it did not
    // replace what the operator is looking at.
    await page.waitForTimeout(8_000)
    await expect(errorState(page)).toHaveCount(0)
    await expect(page.getByText(second, { exact: false }).first()).toBeVisible()
    await expect(page.getByText(/selected run/i).first()).toBeVisible()

    // Leaving the screen with a read in flight is the other cancellation: it must not leave an error
    // behind either.
    await arm(request, { method: 'GET', path: `/api/v1/runs/${second}`, mode: 'slow', delay_ms: 6_000 })
    await page.goto(`/runs?run=${second}`)
    await page.waitForTimeout(500)
    // Use the actual in-app navigation: a hard document navigation destroys the JS context
    // instead of exercising the query observer's caller-owned AbortController cleanup.
    await page.getByRole('navigation').getByRole('link', { name: 'Workflow Studio' }).click()
    await expect(page).toHaveURL(/\/workflows$/)
    await expect(page.getByRole('heading', { level: 1 }).first()).toBeVisible()
    await page.waitForTimeout(7_000)
    await expect(errorState(page)).toHaveCount(0)
    await expect(
      networkFailures.some((failure) => {
        const url = new URL(failure.url)
        return url.pathname === `/api/v1/runs/${second}` && failure.method === 'GET' &&
          failure.errorText === 'net::ERR_ABORTED' && failure.signalReason === 'AbortError' &&
          failure.disposition === 'caller_abort'
      }),
      'leaving the run screen must abort the same fetch with a caller-owned AbortError',
    ).toBe(true)

    await disarm(request)
    expectNoFailures(consoleErrors, failedResponses)
  })
})
