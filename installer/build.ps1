#requires -Version 5.1
param(
    [string] $Version = '0.5.2',
    [string] $Dotnet = 'dotnet.exe',
    [string] $Uv = 'uv.exe',
    [string] $Iscc = "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$env:UV_PYTHON_INSTALL_DIR = Join-Path $root '.cache\installer\python'
$env:UV_CACHE_DIR = Join-Path $root '.cache\installer\uv-cache'
$pythonDir = Join-Path $env:UV_PYTHON_INSTALL_DIR 'cpython-3.11.18-windows-x86_64-none'
if (-not (Test-Path -LiteralPath (Join-Path $pythonDir 'pythonw.exe'))) {
    & $Uv python install 3.11.18 --no-bin
    if ($LASTEXITCODE) { exit $LASTEXITCODE }
}
$publish = Join-Path $root '.cache\installer\wpf'
& $Dotnet publish (Join-Path $root 'Wpf') -c Release -r win-x64 --self-contained true -o $publish "-p:Version=$Version" -p:DebugType=None --source https://api.nuget.org/v3/index.json
if ($LASTEXITCODE) { exit $LASTEXITCODE }
& $Iscc /Qp "/DPythonDir=$pythonDir" "/DAppVersion=$Version" (Join-Path $PSScriptRoot 'Hearer.iss')
exit $LASTEXITCODE
