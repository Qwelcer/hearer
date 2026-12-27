#requires -Version 5.1
param(
    [string] $Version = '0.4.1',
    [string] $Uv = 'uv.exe',
    [string] $Iscc = "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$env:UV_PYTHON_INSTALL_DIR = Join-Path $root '.cache\installer\python'
$env:UV_CACHE_DIR = Join-Path $root '.cache\installer\uv-cache'
& $Uv python install 3.11.18 --no-bin
if ($LASTEXITCODE) { exit $LASTEXITCODE }
$pythonDir = Join-Path $env:UV_PYTHON_INSTALL_DIR 'cpython-3.11.18-windows-x86_64-none'
if (-not (Test-Path -LiteralPath (Join-Path $pythonDir 'pythonw.exe'))) {
    throw "Portable Python was not found in $pythonDir."
}
& $Iscc /Qp "/DPythonDir=$pythonDir" "/DAppVersion=$Version" (Join-Path $PSScriptRoot 'Hearer.iss')
exit $LASTEXITCODE
