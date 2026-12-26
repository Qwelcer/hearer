#requires -Version 5.1
param([switch] $SystemOnly)

$ErrorActionPreference = 'Stop'
$paths = @(
    $env:Path
    [Environment]::GetEnvironmentVariable('Path', 'User')
    [Environment]::GetEnvironmentVariable('Path', 'Machine')
    (Join-Path $env:LOCALAPPDATA 'Microsoft\WinGet\Links')
)
$env:Path = ($paths | Where-Object { $_ }) -join ';'
function Find-HearerPython {
    foreach ($environment in '.venv-intel', '.venv') {
        $candidate = Join-Path $PSScriptRoot "$environment\Scripts\python.exe"
        if (Test-Path -LiteralPath $candidate) { return $candidate }
    }
}

$launcher = Find-HearerPython
if (-not $launcher) {
    Write-Host 'First run: installing Python dependencies for Hearer.'
    & (Join-Path $PSScriptRoot 'intel-laptop.ps1') -SetupOnly
    $launcher = Find-HearerPython
    if (-not $launcher) { throw 'Hearer setup did not create a Python environment.' }
}
$app = Join-Path $PSScriptRoot 'desktop.py'
$appArguments = '"' + $app + '"'
if ($SystemOnly) { $appArguments += ' --system-only' }
Start-Process -FilePath $launcher -ArgumentList $appArguments -WindowStyle Hidden
