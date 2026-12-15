#Requires -Version 5.1
# Isolated CI quickstart verification. Uses synthetic empty temporary data only.
param([switch]$Authenticated)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$backend = Join-Path $root 'backend'
$frontend = Join-Path $root 'frontend'
$python = Join-Path $backend '.venv\Scripts\python.exe'
$work = Join-Path ([IO.Path]::GetTempPath()) ("drillai-quickstart-" + [guid]::NewGuid())
New-Item -ItemType Directory -Path $work | Out-Null
$env:DRILLAI_ENVIRONMENT = 'development'
$env:DRILLAI_AUTH_ENABLED = if ($Authenticated) { 'true' } else { 'false' }
$env:DRILLAI_OCR_ENABLED = 'false'
$env:DRILLAI_DATABASE_URL = 'sqlite+aiosqlite:///' + (Join-Path $work 'smoke.db').Replace('\', '/')
$env:DRILLAI_BLOB_ROOT = Join-Path $work 'blobs'
$env:DRILLAI_API_URL = 'http://127.0.0.1:18299'
$api = $null
$web = $null
try {
    foreach ($port in @(18299, 15173)) {
        $listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, $port)
        try { $listener.Start() } catch { throw "Quickstart port $port is already in use" } finally { $listener.Stop() }
    }
    Push-Location $backend
    try {
        & $python -m alembic upgrade head
        if ($LASTEXITCODE -ne 0) { throw 'Migration failed' }
        & $python -m alembic check
        if ($LASTEXITCODE -ne 0) { throw 'Migration drift check failed' }
    } finally { Pop-Location }
    if ($Authenticated) {
        Push-Location $frontend
        try { & npm.cmd run build; if ($LASTEXITCODE -ne 0) { throw 'Frontend production build failed' } } finally { Pop-Location }
    }
    $api = Start-Process -FilePath $python -ArgumentList '-m','uvicorn','drillai.api.app:create_app','--factory','--host','127.0.0.1','--port','18299' -WorkingDirectory $backend -PassThru -RedirectStandardOutput (Join-Path $work 'api-out.log') -RedirectStandardError (Join-Path $work 'api-err.log')
    $node = (Get-Command node.exe).Source
    $viteArgs = @('node_modules/vite/bin/vite.js')
    if ($Authenticated) { $viteArgs += 'preview' }
    $viteArgs += @('--host','127.0.0.1','--port','15173','--strictPort')
    $web = Start-Process -FilePath $node -ArgumentList $viteArgs -WorkingDirectory $frontend -PassThru -RedirectStandardOutput (Join-Path $work 'web-out.log') -RedirectStandardError (Join-Path $work 'web-err.log')
    # Startup polling is only readiness waiting: a failed browser/assertion is never retried.
    $ready = $false
    for ($i = 0; $i -lt 60; $i++) {
        if ($api.HasExited -or $web.HasExited) { throw 'A quickstart service exited during startup' }
        try {
            $apiStatus = Invoke-RestMethod -Uri 'http://127.0.0.1:18299/api/v1/health' -TimeoutSec 2
            $pageStatus = Invoke-WebRequest -Uri 'http://127.0.0.1:15173/' -UseBasicParsing -TimeoutSec 2
            if ($apiStatus.status -eq 'ok' -and $pageStatus.StatusCode -eq 200) { $ready = $true; break }
        } catch { Start-Sleep -Seconds 1 }
    }
    if (-not $ready) { throw 'Quickstart services did not become ready within 60 seconds' }
    Push-Location $frontend
    try {
        $probe = if ($Authenticated) { 'scripts/windows-auth-first-well.mjs' } else { 'scripts/windows-quickstart-browser.mjs' }
        & $node $probe
        if ($LASTEXITCODE -ne 0) { throw 'Browser/proxy verification failed' }
    } finally { Pop-Location }
} catch {
    foreach ($file in @('api-out.log', 'api-err.log', 'web-out.log', 'web-err.log')) {
        $path = Join-Path $work $file
        if (Test-Path $path) { Write-Host "--- $file ---"; Get-Content $path -Tail 80 }
    }
    throw
} finally {
    foreach ($process in @($web, $api)) {
        if ($process -and -not $process.HasExited) { & taskkill.exe /PID $process.Id /T /F | Out-Null }
    }
    # This directory is created uniquely by this invocation, never a user's database.
    Remove-Item -LiteralPath $work -Recurse -Force -ErrorAction SilentlyContinue
}
