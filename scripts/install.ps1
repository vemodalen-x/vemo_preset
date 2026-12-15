$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
if (-not (Test-Path '.venv\Scripts\python.exe')) {
    if (Get-Command py -ErrorAction SilentlyContinue) {
        py -3.11 -m venv .venv
    } else {
        python -m venv .venv
    }
    if ($LASTEXITCODE) { throw "Python 3.11 x64 is required" }
}
$python = '.\.venv\Scripts\python.exe'
& $python -c "import struct,sys; assert sys.version_info[:2]==(3,11) and struct.calcsize('P')==8"
if ($LASTEXITCODE) { throw 'This environment must use CPython 3.11 x64.' }
& $python -m pip install --only-binary=:all: --require-hashes -r requirements-windows.lock
if ($LASTEXITCODE) { throw 'Dependency installation failed' }
& $python -m pip check
if ($LASTEXITCODE) { throw 'Dependency check failed' }
