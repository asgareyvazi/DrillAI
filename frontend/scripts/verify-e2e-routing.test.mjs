import { describe, expect, it } from 'vitest'
import { verifyDevelopmentIdentityRouting } from './verify-e2e-routing.mjs'

const inventory = {
  spec_files: ['mixed.spec.ts'],
  projects: { chromium: 1, 'chromium-dev-identity': 1 },
  development_identity_tests: [{ file: 'mixed.spec.ts', title: 'development role switch' }],
}
function report(devProject = 'chromium-dev-identity', productionProject = 'chromium', tags = ['dev-identity']) {
  return { suites: [{ specs: [
    { file: 'mixed.spec.ts', title: 'development role switch', tags, tests: [{ projectName: devProject }] },
    { file: 'mixed.spec.ts', title: 'production journey', tags: [], tests: [{ projectName: productionProject }] },
  ] }] }
}

describe('reviewed development-identity routing', () => {
  it('accepts only the reviewed switch journey in the development project', () => {
    expect(() => verifyDevelopmentIdentityRouting(report(), inventory)).not.toThrow()
  })
  it('rejects a production journey swapped into development even if project counts stay equal', () => {
    expect(() => verifyDevelopmentIdentityRouting(report('chromium', 'chromium-dev-identity'), inventory)).toThrow(/routing/)
  })
  it('rejects a missing development journey or removed explicit tag', () => {
    expect(() => verifyDevelopmentIdentityRouting({ suites: [] }, inventory)).toThrow(/missing/)
    expect(() => verifyDevelopmentIdentityRouting(report('chromium-dev-identity', 'chromium', []), inventory)).toThrow(/untagged/)
  })
  it('rejects duplicate manifest entries and missing project count', () => {
    expect(() => verifyDevelopmentIdentityRouting(report(), {
      ...inventory, projects: { 'chromium-dev-identity': 2 },
      development_identity_tests: [...inventory.development_identity_tests, ...inventory.development_identity_tests],
    })).toThrow(/duplicate/)
    expect(() => verifyDevelopmentIdentityRouting(report(), { ...inventory, projects: {} })).toThrow(/count/)
  })
})
