param([string]$RawDir)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
$oldQt = $env:QT_QPA_PLATFORM
$oldRaw = $env:VEMO_RAW_DIR
try {
    $env:QT_QPA_PLATFORM = "offscreen"
    if ($RawDir) { $env:VEMO_RAW_DIR = (Resolve-Path $RawDir).Path }
    & .\.venv\Scripts\python.exe -m pytest -q -ra
    if ($LASTEXITCODE) { throw 'Tests failed' }
    & .\.venv\Scripts\python.exe app.py --self-test
    if ($LASTEXITCODE) { throw 'Self test failed' }
}
finally {
    $env:QT_QPA_PLATFORM = $oldQt
    $env:VEMO_RAW_DIR = $oldRaw
}
