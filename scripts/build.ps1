$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
$python = '.\.venv\Scripts\python.exe'
& $python -m PyInstaller --clean --noconfirm --onedir --windowed --noupx --name VemoPreset --collect-all rawpy --collect-data cv2 --hidden-import keyring.backends.Windows --hidden-import win32ctypes.pywin32.win32cred app.py
if ($LASTEXITCODE) { throw 'PyInstaller failed' }
Copy-Item -Recurse -Path VemoBridge.lrplugin,docs,README.md -Destination dist\VemoPreset
& $python scripts\licenses.py dist\VemoPreset
if ($LASTEXITCODE) { throw 'License collection failed' }
$prog = Start-Process -FilePath (Resolve-Path dist\VemoPreset\VemoPreset.exe).Path -ArgumentList '--self-test' -PassThru -Wait -WindowStyle Hidden
if ($prog.ExitCode -ne 0) { throw 'Packaged smoke test failed' }
Compress-Archive -Path dist\VemoPreset -DestinationPath dist\VemoPreset-win-x64.zip -Force
Get-FileHash dist\VemoPreset-win-x64.zip
