#Requires -Version 5.1
<#
.SYNOPSIS
  Installs DrillAI for local, single-user use on Windows.
.DESCRIPTION
  Creates a virtual environment, installs the backend, builds the web UI and creates a
  Start Menu shortcut. Nothing is sent outside this machine.
#>
[CmdletBinding()]
param(
  [switch]$SkipFrontend,
  [switch]$SkipShortcut
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
Write-Host "DrillAI installation" -ForegroundColor Cyan
Write-Host "Repository: $root"

function Assert-Command($name, $hint) {
  if (-not (Get-Command $name -ErrorAction SilentlyContinue)) {
    throw "$name was not found on PATH. $hint"
  }
}

Assert-Command 'python' 'Install Python 3.11 or newer from python.org and tick "Add to PATH".'

$version = (python -c "import sys;print(f'{sys.version_info.major}.{sys.version_info.minor}')").Trim()
if ([version]$version -lt [version]'3.11') { throw "Python $version found; 3.11 or newer is required." }
Write-Host "Python $version detected" -ForegroundColor Green

$venv = Join-Path $root '.venv'
if (-not (Test-Path $venv)) {
  Write-Host 'Creating virtual environment...'
  python -m venv $venv
}
$python = Join-Path $venv 'Scripts\python.exe'

Write-Host 'Installing the backend (this can take a few minutes)...'
& $python -m pip install --upgrade pip --quiet
& $python -m pip install -e (Join-Path $root 'backend')
if ($LASTEXITCODE -ne 0) { throw 'Backend installation failed.' }

if (-not $SkipFrontend) {
  if (Get-Command npm -ErrorAction SilentlyContinue) {
    Write-Host 'Building the web interface...'
    Push-Location (Join-Path $root 'frontend')
    try {
      npm install --no-audit --no-fund
      npm run build
    } finally { Pop-Location }
  } else {
    Write-Warning 'npm was not found; the UI will not be built. Install Node.js 20+ and re-run, or use the API docs at /api/v1/docs.'
  }
}

$envFile = Join-Path $root '.env.assistant'
if (-not (Test-Path $envFile)) {
  @(
    '# DrillAI local configuration. Everything stays on this machine unless cloud is enabled.',
    'DRILLAI_ASSISTANT_PROVIDER=ollama',
    'DRILLAI_ASSISTANT_BASE_URL=http://127.0.0.1:11434/v1',
    'DRILLAI_ASSISTANT_MODEL=qwen2.5:7b-instruct-q4_K_M',
    'DRILLAI_ASSISTANT_PORT=8765',
    'DRILLAI_ASSISTANT_CLOUD_ENABLED=false'
  ) | Set-Content -Path $envFile -Encoding UTF8
  Write-Host "Created $envFile" -ForegroundColor Green
}

if (-not (Get-Command ollama -ErrorAction SilentlyContinue)) {
  Write-Warning 'Ollama was not found. Install it from https://ollama.com/download, then run: ollama pull qwen2.5:7b-instruct-q4_K_M'
} else {
  Write-Host 'Ollama detected. Pull a model if you have not already: ollama pull qwen2.5:7b-instruct-q4_K_M' -ForegroundColor Yellow
}

if (-not $SkipShortcut) {
  $startMenu = Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs\DrillAI.lnk'
  $shell = New-Object -ComObject WScript.Shell
  $shortcut = $shell.CreateShortcut($startMenu)
  $shortcut.TargetPath = 'powershell.exe'
  $shortcut.Arguments = "-ExecutionPolicy Bypass -File `"$(Join-Path $root 'scripts\windows\start.ps1')`""
  $shortcut.WorkingDirectory = $root
  $shortcut.Description = 'DrillAI drilling document assistant'
  $shortcut.Save()
  Write-Host "Start Menu shortcut created" -ForegroundColor Green
}

Write-Host ''
Write-Host 'Installation complete. Launch DrillAI from the Start Menu or run scripts\windows\start.ps1' -ForegroundColor Cyan
