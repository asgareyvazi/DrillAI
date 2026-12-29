/** Verify exactly which reviewed tests may use the development-identity client. */
export function verifyDevelopmentIdentityRouting(report, inventory) {
  const reviewed = inventory?.development_identity_tests
  if (!Array.isArray(reviewed) || reviewed.length !== inventory?.projects?.['chromium-dev-identity']) {
    throw new Error('development-identity list must match the reviewed project count')
  }
  const key = (file, title) => JSON.stringify([file, title])
  const expected = new Set()
  for (const test of reviewed) {
    if (typeof test?.file !== 'string' || typeof test?.title !== 'string' || !inventory.spec_files.includes(test.file)) {
      throw new Error('invalid development-identity test in manifest')
    }
    const id = key(test.file, test.title)
    if (expected.has(id)) throw new Error('duplicate development-identity test in manifest')
    expected.add(id)
  }
  const observed = new Set()
  function visit(suites) {
    if (!Array.isArray(suites)) return
    for (const suite of suites) {
      for (const spec of suite.specs ?? []) {
        const file = String(spec.file ?? '').replaceAll('\\', '/').split('/').at(-1)
        const id = key(file, spec.title)
        for (const test of spec.tests ?? []) {
          const isDevelopment = test.projectName === 'chromium-dev-identity'
          if (isDevelopment !== expected.has(id)) {
            throw new Error(`unreviewed development-identity routing: ${file}`)
          }
          if (isDevelopment) {
            if (observed.has(id) || !spec.tags?.includes('dev-identity')) {
              throw new Error(`duplicate or untagged development-identity test: ${file}`)
            }
            observed.add(id)
          }
        }
      }
      visit(suite.suites)
    }
  }
  visit(report?.suites)
  if (observed.size !== expected.size || [...expected].some((id) => !observed.has(id))) {
    throw new Error('a reviewed development-identity test is missing from the report')
  }
}
