param([switch]$Example)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
$python = '.\.venv\Scripts\python.exe'
if (-not (Test-Path $python)) { & .\scripts\install.ps1 }
if ($Example) { & $python app.py --example } else { & $python app.py }
if ($LASTEXITCODE) { throw "Vemo exited with code $LASTEXITCODE" }
