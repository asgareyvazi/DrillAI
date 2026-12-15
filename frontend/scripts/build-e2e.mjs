// Build both deployment variants: the fault client has a deliberately shorter timeout.
import { spawnSync } from 'node:child_process'

for (const [outDir, timeout] of [['dist-e2e', undefined], ['dist-e2e-fault', '3000']]) {
  const env = { ...process.env }
  if (timeout) env.VITE_API_TIMEOUT_MS = timeout
  else delete env.VITE_API_TIMEOUT_MS
  const result = spawnSync(process.execPath, ['node_modules/vite/bin/vite.js', 'build', '--outDir', outDir], { stdio: 'inherit', env })
  if (result.error || result.status !== 0) {
    console.error(result.error ?? `Build failed: ${outDir}`)
    process.exit(result.status || 1)
  }
}
