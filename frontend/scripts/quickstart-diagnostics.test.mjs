import { spawnSync } from 'node:child_process'
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'

const frontendRoot = path.dirname(path.dirname(fileURLToPath(import.meta.url)))
const script = path.join(frontendRoot, 'scripts', 'quickstart-diagnostics.mjs')

function render(report) {
  const dir = mkdtempSync(path.join(os.tmpdir(), 'drillai-quickstart-report-'))
  try {
    const filename = path.join(dir, 'report.json')
    if (report !== undefined) writeFileSync(filename, JSON.stringify(report))
    return spawnSync(process.execPath, [script, filename], { cwd: frontendRoot, encoding: 'utf8' })
  } finally {
    rmSync(dir, { recursive: true, force: true })
  }
}

function reportFor(message) {
  return { suites: [{ suites: [{ specs: [{
    file: 'D:\\private\\context-deeplinks.spec.ts', line: 165,
    title: 'private title', tests: [{ projectName: 'chromium-auth', results: [
      { status: 'failed', errors: [{ message }] },
    ] }],
  }] }] }] }
}

describe('Windows quickstart diagnostics', () => {
  it('retains reviewed failure location, transport class and scalar assertions without private data', () => {
    const result = render(reportFor('Error: expect(received).toEqual(expected)\nExpected: 0\nReceived: 1\nunprovoked GET https://private.invalid/id?token=secret -> net::ERR_NO_BUFFER_SPACE'))
    expect(result.status).toBe(0)
    expect(result.stdout).toContain('chromium-auth context-deeplinks.spec.ts:165')
    expect(result.stdout).toContain('net::ERR_NO_BUFFER_SPACE')
    expect(result.stdout).toContain('assertion: toEqual')
    expect(result.stdout).toContain('expected: 0')
    expect(result.stdout).toContain('received: 1')
    expect(result.stdout).not.toMatch(/private|secret|https|token/)
  })

  it('does not emit arbitrary labels, paths, strings, fabricated network codes or matcher names', () => {
    const report = reportFor('Error: toContainSecretValue\nExpected: private-data\nReceived: user-secret\nnet::ERR_SECRET_TOKEN')
    const spec = report.suites[0].suites[0].specs[0]
    spec.file = '/secrets/customer-name.spec.ts'
    spec.tests[0].projectName = 'customer-secret-project'
    const result = render(report)
    expect(result.stdout).toContain('unreviewed-project unreviewed.spec.ts:165')
    expect(result.stdout).toContain('details not available in sanitized summary')
    expect(result.stdout).not.toMatch(/private|secret|customer|SECRET|user/)
  })

  it('handles missing or invalid reports without asserting success', () => {
    const result = render(undefined)
    expect(result.status).toBe(0)
    expect(result.stdout).toContain('Playwright report unavailable or invalid')
    expect(result.stdout).toContain('::error title=')
    expect(result.stdout).not.toContain(os.tmpdir())
  })

  it('bounds failure count and annotation length, ignoring passed and skipped tests', () => {
    const report = reportFor('Error: toHaveCount\nExpected: 9\nReceived: 0')
    const spec = report.suites[0].suites[0].specs[0]
    spec.tests[0].results = Array.from({ length: 40 }, () => ({ status: 'failed', errors: [{ message: 'net::ERR_TIMED_OUT' }] }))
    spec.tests[0].results.push({ status: 'passed' }, { status: 'skipped' })
    const result = render(report)
    expect(result.stdout).toContain('25 more failure(s) omitted')
    expect(result.stdout.match(/net::ERR_TIMED_OUT/g)).toHaveLength(15)
    expect(result.stdout.length).toBeLessThan(3600)
  })

  it('reports that a report without failed results cannot explain the failure', () => {
    const result = render({ suites: [] })
    expect(result.stdout).toContain('No failed test details available')
  })

  it('keeps the original process failure decisive in every Windows quickstart Playwright step', () => {
    const source = readFileSync(path.join(frontendRoot, '../.github/workflows/windows-quickstart.yml'), 'utf8')
    const lf = source.replaceAll('\r\n', '\n')
    // Git on Windows may check out CRLF. Verify the same contract against both forms.
    for (const raw of [lf, lf.replaceAll('\n', '\r\n')]) {
      const workflow = raw.replaceAll('\r\n', '\n')
      const steps = workflow.split(/^      - name: /m).filter((step) => step.includes('npm run e2e --'))
      expect(steps).toHaveLength(9)
      const reportDirectories = new Set()
      for (const step of steps) {
        const reportDirectory = step.match(/Join-Path \$env:RUNNER_TEMP '(report-[^']+)'/)?.[1]
        expect(reportDirectory).toBeTruthy()
        reportDirectories.add(reportDirectory)
        expect(step).toMatch(/if \(Test-Path \$report\) \{ Remove-Item \$report -Force \}[\s\S]*npm run e2e --[^\n]*\n\s*\$result = \$LASTEXITCODE\n\s*if \(\$result -ne 0\) \{\n\s*node scripts\/quickstart-diagnostics\.mjs \$report\n\s*throw /)
      }
      expect(reportDirectories.size).toBe(9)
    }
  })
})
