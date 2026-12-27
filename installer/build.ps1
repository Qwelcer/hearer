#requires -Version 5.1
param(
    [string] $Version = '0.6.0',
    [string] $Dotnet = 'dotnet.exe',
    [string] $CpuEnvironment,
    [string] $VcDir,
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
if (!$VcDir) { $VcDir = Join-Path $root '.cache\installer\vc' }
foreach ($name in 'msvcp140','msvcp140_1','vcruntime140','vcruntime140_1','vcomp140') {
    $file = Join-Path $VcDir "$name.dll"
    if (!(Test-Path $file)) { throw "Missing Microsoft x64 runtime: $file" }
}
foreach ($dll in Get-ChildItem -LiteralPath $VcDir -Filter '*.dll') {
    $sig = Get-AuthenticodeSignature -FilePath $dll.FullName
    if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Subject -notmatch 'O=Microsoft Corporation,') {
        throw "Unexpected runtime DLL: $dll"
    }
}
$runtime = Join-Path $pythonDir 'python.exe'
if (!$CpuEnvironment) {
    $CpuEnvironment = Join-Path $root '.cache\installer\cpu-env'
    & $runtime -I -m venv $CpuEnvironment
    if ($LASTEXITCODE) { exit $LASTEXITCODE }
    & (Join-Path $CpuEnvironment 'Scripts\python.exe') -I -m pip install --extra-index-url https://download.pytorch.org/whl/cpu -r (Join-Path $PSScriptRoot 'cpu-requirements.txt')
    if ($LASTEXITCODE) { exit $LASTEXITCODE }
}
$cpuSite = Join-Path $root ('.cache\installer\stage-' + [guid]::NewGuid().ToString('N').Substring(0,8))
& $runtime -I (Join-Path $PSScriptRoot 'stage_cpu.py') (Join-Path $CpuEnvironment 'Lib\site-packages') $cpuSite
if ($LASTEXITCODE) { exit $LASTEXITCODE }
$publish = Join-Path $root '.cache\installer\wpf'
& $Dotnet publish (Join-Path $root 'Wpf') -c Release -r win-x64 --self-contained true -o $publish "-p:Version=$Version" -p:DebugType=None --source https://api.nuget.org/v3/index.json
if ($LASTEXITCODE) { exit $LASTEXITCODE }
& $Iscc /Qp "/DPythonDir=$pythonDir" "/DCpuSite=$cpuSite" "/DVcDir=$VcDir" "/DAppVersion=$Version" (Join-Path $PSScriptRoot 'Hearer.iss')
exit $LASTEXITCODE
