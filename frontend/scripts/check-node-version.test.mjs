import { describe, expect, it } from 'vitest'
import { isSupportedNodeVersion } from './check-node-version.mjs'

describe('local setup Node.js support', () => {
  it.each([
    ['20.19.0', false], ['22.19.9', false], ['22.20.0', true], ['22.22.3', true],
    ['23.0.0', false], ['24.11.9', false], ['24.12.0', true], ['25.1.0', false],
    ['26.0.0', true], ['27.0.0', true], ['22', false], ['22.20.0-extra', false],
  ])('checks %s', (version, expected) => {
    expect(isSupportedNodeVersion(version)).toBe(expected)
  })
})
