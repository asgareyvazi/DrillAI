#Requires -Version 5.1
<# .SYNOPSIS Starts the local DrillAI assistant and opens it in the default browser. #>
[CmdletBinding()]
param([switch]$NoBrowser)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$python = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) { throw 'DrillAI is not installed. Run scripts\windows\install.ps1 first.' }
Set-Location $root

$envFile = Join-Path $root '.env.assistant'
if (-not (Test-Path $envFile)) { throw '.env.assistant is missing. Run the installer again.' }

if (Get-Command ollama -ErrorAction SilentlyContinue) {
  $running = Get-Process -Name 'ollama' -ErrorAction SilentlyContinue
  if (-not $running) {
    Write-Host 'Starting the local model service...' -ForegroundColor Yellow
    Start-Process -FilePath 'ollama' -ArgumentList 'serve' -WindowStyle Hidden
  }
  $ready = $false
  foreach ($attempt in 1..20) {
    try {
      $null = Invoke-RestMethod -Uri 'http://127.0.0.1:11434/api/tags' -TimeoutSec 2
      $ready = $true
      break
    } catch { Start-Sleep -Milliseconds 500 }
  }
  if (-not $ready) { throw 'Ollama did not become ready on 127.0.0.1:11434.' }
} else {
  Write-Warning 'Ollama was not found. Local answers will fail unless another configured provider is running.'
}

$arguments = @('-m', 'drillai.assistant.launcher')
if ($NoBrowser) { $arguments += '--no-browser' }
Write-Host 'Starting DrillAI at http://127.0.0.1:8765/assistant' -ForegroundColor Cyan
& $python @arguments
if ($LASTEXITCODE -ne 0) { throw "DrillAI exited with code $LASTEXITCODE." }
