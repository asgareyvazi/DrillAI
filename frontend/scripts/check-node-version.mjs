// Match the intersection of the locked test/build toolchain's supported Node lines.
// Keep this dependency-free: Windows setup runs it before npm ci.
import { pathToFileURL } from 'node:url'

export function isSupportedNodeVersion(version) {
  const match = /^(\d+)\.(\d+)\.(\d+)$/.exec(version)
  if (!match) return false
  const major = Number(match[1])
  const minor = Number(match[2])
  return (major === 22 && minor >= 20) || (major === 24 && minor >= 12) || major >= 26
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  if (!isSupportedNodeVersion(process.versions.node)) {
    console.error('Node.js 22.20+, 24.12+, or 26+ and npm are required. Odd-numbered Node 23 and 25 are not supported.')
    process.exitCode = 1
  }
}
