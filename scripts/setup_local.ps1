#Requires -Version 5.1
<# Prepare the experimental local workspace software; never create, reset or remove user data. #>
$ErrorActionPreference = 'Stop'
$Root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$Frontend = Join-Path $Root 'frontend'

Write-Host 'DrillAI experimental local setup: dependencies will be downloaded from configured package registries.'
Write-Host 'This prepares software only; it does not create or modify a workspace.'
if (Get-Command python -ErrorAction SilentlyContinue) {
    & python -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)'
} elseif (Get-Command py -ErrorAction SilentlyContinue) {
    & py -3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)'
} else {
    throw 'Python 3.11 or newer must be available on PATH.'
}
if ($LASTEXITCODE -ne 0) { throw 'Python 3.11 or newer is required.' }
if (-not (Get-Command node -ErrorAction SilentlyContinue) -or -not (Get-Command npm -ErrorAction SilentlyContinue)) {
    throw 'Node.js 22.20+, 24.12+, or 26+ and npm must be available on PATH.'
}
# The dependency-free version check runs before bootstrap/npm ci and works on PowerShell 5.1.
& node (Join-Path $Frontend 'scripts/check-node-version.mjs')
if ($LASTEXITCODE -ne 0) { throw 'Unsupported Node.js version; see the requirements above.' }

& (Join-Path $PSScriptRoot 'bootstrap.ps1')
Push-Location $Frontend
try {
    & npm run build
    if ($LASTEXITCODE -ne 0) { throw 'Frontend production build failed.' }
} finally {
    Pop-Location
}
Write-Host 'Software prepared. Run Start-DrillAI.cmd to create or open the experimental local workspace.'
Write-Host 'Do not use sensitive or operational data until security and engineering validation are complete.'
