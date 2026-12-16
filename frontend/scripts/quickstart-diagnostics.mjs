#!/usr/bin/env node
/**
 * Render a small, non-sensitive Windows quickstart failure annotation from Playwright's JSON report.
 * The runner log and full report can contain paths, URLs, credentials, and test titles; none are
 * copied into an annotation. This helper never decides whether a test passed: the calling workflow
 * always fails on the original npm exit code, even if this helper cannot parse the report.
 */
import { readFileSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..')
const MAX_LOCATIONS = 15
const MAX_ESCAPED_LENGTH = 3400
const statusNames = new Set(['failed', 'timedOut', 'interrupted'])

function readJson(filename) {
  return JSON.parse(readFileSync(filename, 'utf8'))
}

function summarizeError(error) {
  const text = String(error?.message ?? error?.value ?? '').replace(/\u001b\[[0-9;]*[a-zA-Z]/g, '')
  const result = []
  const network = [...new Set(text.match(/\b(?:net::ERR_(?:NO_BUFFER_SPACE|CONNECTION_RESET|CONNECTION_REFUSED|CONNECTION_CLOSED|TIMED_OUT|ABORTED|FAILED|INTERNET_DISCONNECTED|NETWORK_CHANGED)|E(?:CONNRESET|CONNREFUSED|PIPE|TIMEDOUT))\b/g) ?? [])].slice(0, 3)
  if (network.length) result.push(`network: ${network.join(', ')}`)
  const matcher = text.match(/\b(toHaveCount|toHaveText|toHaveAttribute|toHaveValue|toHaveURL|toBeVisible|toBeHidden|toBeEnabled|toBeDisabled|toBeTruthy|toBeFalsy|toBeNull|toEqual|toContain|toMatch|toBe)\b/)
  if (matcher) result.push(`assertion: ${matcher[1]}`)
  for (const label of ['Expected', 'Received']) {
    // Only scalar non-sensitive values are retained. Never print arbitrary values or strings.
    const value = text.match(new RegExp(`(?:^|\\n)\\s*${label}:\\s*(\\d{1,9}|true|false|null|undefined)\\s*(?:\\n|$)`, 'i'))
    if (value) result.push(`${label.toLowerCase()}: ${value[1].toLowerCase()}`)
  }
  if (/\btimeout\b|timed out/i.test(text)) result.push('timeout reported')
  if (/unprovoked (?:GET|POST|PUT|PATCH|DELETE|HEAD)\b/i.test(text)) result.push('unexpected HTTP or transport failure')
  return result.length ? result.join('; ') : 'details not available in sanitized summary'
}

function escapeData(value) {
  return value.replaceAll('%', '%25').replaceAll('\r', '%0D').replaceAll('\n', '%0A')
}

function buildSummary(report, manifest) {
  const reviewedSpecs = new Set(manifest?.e2e?.spec_files ?? [])
  const reviewedProjects = new Set(Object.keys(manifest?.e2e?.projects ?? {}))
  const findings = []
  function visit(suites) {
    if (!Array.isArray(suites)) return
    for (const suite of suites) {
      for (const spec of Array.isArray(suite.specs) ? suite.specs : []) {
        const basename = String(spec.file ?? '').replaceAll('\\', '/').split('/').at(-1)
        const file = reviewedSpecs.has(basename) ? basename : 'unreviewed.spec.ts'
        const line = Number.isSafeInteger(spec.line) && spec.line > 0 && spec.line < 1_000_000 ? `:${spec.line}` : ''
        for (const test of Array.isArray(spec.tests) ? spec.tests : []) {
          const project = reviewedProjects.has(test.projectName) ? test.projectName : 'unreviewed-project'
          for (const result of Array.isArray(test.results) ? test.results : []) {
            if (!statusNames.has(result.status)) continue
            const errors = Array.isArray(result.errors) ? result.errors : []
            const detail = errors.length ? summarizeError(errors[0]) : `status: ${result.status}`
            findings.push(`${project} ${file}${line} — ${detail}`)
          }
        }
      }
      visit(suite.suites)
    }
  }
  visit(report?.suites)
  if (!findings.length) return 'No failed test details available in the Playwright report.'
  const selected = findings.slice(0, MAX_LOCATIONS)
  if (findings.length > MAX_LOCATIONS) selected.push(`${findings.length - MAX_LOCATIONS} more failure(s) omitted`)
  return selected.join('\n')
}

let summary
try {
  const reportPath = process.argv[2]
  if (!reportPath) throw new Error('report path missing')
  summary = buildSummary(readJson(reportPath), readJson(path.join(root, 'ci/test-inventory.json')))
} catch {
  summary = 'Playwright report unavailable or invalid; inspect the job log.'
}
const escaped = escapeData(summary)
// Bound after escaping because workflow commands and GitHub annotations have size limits.
console.log(`::error title=Windows quickstart Playwright failure::${escaped.slice(0, MAX_ESCAPED_LENGTH)}`)
