#Requires -Version 5.1
<#
.SYNOPSIS
  Starts DrillAI on this machine and opens it in the default browser.
#>
[CmdletBinding()]
param([switch]$NoBrowser)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$python = Join-Path $root '.venv\Scripts\python.exe'

if (-not (Test-Path $python)) {
  throw "DrillAI is not installed yet. Run scripts\windows\install.ps1 first."
}

Set-Location $root

if (Get-Command ollama -ErrorAction SilentlyContinue) {
  $running = Get-Process -Name 'ollama' -ErrorAction SilentlyContinue
  if (-not $running) {
    Write-Host 'Starting the local model service...' -ForegroundColor Yellow
    Start-Process -FilePath 'ollama' -ArgumentList 'serve' -WindowStyle Hidden
    Start-Sleep -Seconds 3
  }
}

$arguments = @('-m', 'drillai.assistant.launcher')
if ($NoBrowser) { $arguments += '--no-browser' }

Write-Host 'Starting DrillAI...' -ForegroundColor Cyan
& $python @arguments
