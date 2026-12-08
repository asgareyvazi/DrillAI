#Requires -Version 5.1
<#
.SYNOPSIS
  Installs DrillAI for local, single-user use on Windows.
.DESCRIPTION
  Creates a Python virtual environment, installs the backend, builds the React UI,
  prepares the local Ollama model, verifies the installation and creates a Start Menu shortcut.
#>
[CmdletBinding()]
param(
  [switch]$SkipFrontend,
  [switch]$SkipShortcut,
  [switch]$SkipModelPull
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$model = 'qwen2.5:7b-instruct-q4_K_M'
Write-Host 'DrillAI installation' -ForegroundColor Cyan
Write-Host "Repository: $root"

function Assert-Command($name, $hint) {
  if (-not (Get-Command $name -ErrorAction SilentlyContinue)) { throw "$name was not found on PATH. $hint" }
}

Assert-Command 'python' 'Install 64-bit Python 3.11 from python.org and enable Add to PATH.'
$version = (python -c "import sys;print(f'{sys.version_info.major}.{sys.version_info.minor}')").Trim()
if ([version]$version -lt [version]'3.11') { throw "Python $version found; Python 3.11 or newer is required." }
if ([Environment]::Is64BitOperatingSystem -and -not (python -c "import sys;print(sys.maxsize > 2**32)").Trim().Equals('True')) {
  throw '32-bit Python was detected. Install 64-bit Python for local model support.'
}
Write-Host "Python $version detected" -ForegroundColor Green

$venv = Join-Path $root '.venv'
if (-not (Test-Path $venv)) {
  Write-Host 'Creating virtual environment...'
  python -m venv $venv
  if ($LASTEXITCODE -ne 0) { throw 'Virtual environment creation failed.' }
}
$python = Join-Path $venv 'Scripts\python.exe'

Write-Host 'Installing the backend...'
& $python -m pip install --upgrade pip --quiet
if ($LASTEXITCODE -ne 0) { throw 'pip upgrade failed.' }
& $python -m pip install -e (Join-Path $root 'backend')
if ($LASTEXITCODE -ne 0) { throw 'Backend installation failed.' }

if (-not $SkipFrontend) {
  Assert-Command 'npm' 'Install Node.js 20 LTS, reopen PowerShell and run this installer again.'
  Write-Host 'Building the web interface...'
  Push-Location (Join-Path $root 'frontend')
  try {
    if (Test-Path 'package-lock.json') { npm ci --no-audit --no-fund } else { npm install --no-audit --no-fund }
    if ($LASTEXITCODE -ne 0) { throw 'Frontend dependency installation failed.' }
    npm run build
    if ($LASTEXITCODE -ne 0) { throw 'Frontend build failed.' }
  } finally { Pop-Location }
}

$envFile = Join-Path $root '.env.assistant'
if (-not (Test-Path $envFile)) {
  Copy-Item (Join-Path $root '.env.assistant.example') $envFile
  Write-Host "Created $envFile" -ForegroundColor Green
} else {
  Write-Host 'Keeping the existing .env.assistant configuration.' -ForegroundColor Yellow
}

if (-not (Get-Command ollama -ErrorAction SilentlyContinue)) {
  Write-Warning 'Ollama is not installed. Install it from https://ollama.com/download and rerun this installer.'
  if (-not $SkipModelPull) { throw 'Ollama is required for the default offline mode. Use -SkipModelPull only when configuring a provider manually.' }
} elseif (-not $SkipModelPull) {
  $running = Get-Process -Name 'ollama' -ErrorAction SilentlyContinue
  if (-not $running) {
    Write-Host 'Starting Ollama...'
    Start-Process -FilePath 'ollama' -ArgumentList 'serve' -WindowStyle Hidden
    Start-Sleep -Seconds 4
  }
  Write-Host "Downloading local model $model. This is several GB and may take time..."
  & ollama pull $model
  if ($LASTEXITCODE -ne 0) { throw "Ollama could not download $model." }
}

Write-Host 'Verifying the DrillAI assistant import...'
& $python -c "from drillai.api.assistant_app import create_assistant_app; app=create_assistant_app(); print(app.title)"
if ($LASTEXITCODE -ne 0) { throw 'DrillAI verification failed.' }

if (-not $SkipShortcut) {
  $startMenu = Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs\DrillAI.lnk'
  $shell = New-Object -ComObject WScript.Shell
  $shortcut = $shell.CreateShortcut($startMenu)
  $shortcut.TargetPath = 'powershell.exe'
  $shortcut.Arguments = "-NoProfile -ExecutionPolicy Bypass -File `"$(Join-Path $root 'scripts\windows\start.ps1')`""
  $shortcut.WorkingDirectory = $root
  $shortcut.Description = 'DrillAI drilling document assistant'
  $shortcut.Save()
  Write-Host "Start Menu shortcut created: $startMenu" -ForegroundColor Green
}

Write-Host ''
Write-Host 'Installation complete. Launch DrillAI from the Start Menu.' -ForegroundColor Cyan
