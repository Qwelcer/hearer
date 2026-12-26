#requires -Version 5.1
[CmdletBinding()]
param(
    [string] $Audio,
    [ValidateRange(1, 7200)]
    [int] $Seconds = 30,
    [int] $Mic,
    [int] $Loopback,
    [switch] $SetupOnly
)

$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false

function Invoke-CheckedProgram {
    param([string] $Executable, [string[]] $Arguments)
    & $Executable @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "$Executable exited with code $LASTEXITCODE."
    }
}

function Find-Python311 {
    $launcher = Get-Command py.exe -ErrorAction SilentlyContinue
    if ($launcher) {
        $path = & $launcher.Source -3.11 -c 'import sys; print(sys.executable)' 2>$null
        if ($LASTEXITCODE -eq 0 -and $path -and (Test-Path -LiteralPath $path)) {
            return $path
        }
    }
    $candidates = @(
        (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python311\python.exe')
        (Join-Path $env:ProgramFiles 'Python311\python.exe')
    )
    $command = Get-Command python.exe -ErrorAction SilentlyContinue
    if ($command -and $command.Source -notlike '*\Microsoft\WindowsApps\python.exe') {
        $candidates += $command.Source
    }
    foreach ($candidate in $candidates) {
        if (Test-Path -LiteralPath $candidate) {
            & $candidate -c 'import sys; sys.exit(sys.version_info[:2] != (3, 11))'
            if ($LASTEXITCODE -eq 0) { return $candidate }
        }
    }
}

function Install-WinGetPackage {
    param([string] $PackageId)
    $winget = Get-Command winget.exe -ErrorAction SilentlyContinue
    if (-not $winget) {
        throw "WinGet is unavailable. Install or update App Installer, then rerun this script."
    }
    Invoke-CheckedProgram $winget.Source @(
        'install', '--id', $PackageId, '--exact', '--source', 'winget',
        '--accept-package-agreements', '--accept-source-agreements'
    )
}

function Add-FFmpegToPath {
    if ((Get-Command ffmpeg.exe -ErrorAction SilentlyContinue) -and
        (Get-Command ffprobe.exe -ErrorAction SilentlyContinue)) { return }

    $links = Join-Path $env:LOCALAPPDATA 'Microsoft\WinGet\Links'
    $roots = @(
        (Join-Path $env:LOCALAPPDATA 'Microsoft\WinGet\Packages')
        (Join-Path $env:ProgramFiles 'WinGet\Packages')
    )
    foreach ($root in $roots) {
        $packageDirs = Get-ChildItem -LiteralPath $root -Directory -ErrorAction SilentlyContinue |
            Where-Object Name -Like 'Gyan.FFmpeg_*'
        foreach ($directory in $packageDirs) {
            $binary = Get-ChildItem -LiteralPath $directory.FullName -Recurse -File -Filter ffmpeg.exe |
                Where-Object { Test-Path -LiteralPath (Join-Path $_.DirectoryName 'ffprobe.exe') } |
                Select-Object -First 1
            if ($binary) {
                $env:Path = "$($binary.DirectoryName);$env:Path"
                return
            }
        }
    }
    if ((Test-Path -LiteralPath (Join-Path $links 'ffmpeg.exe')) -and
        (Test-Path -LiteralPath (Join-Path $links 'ffprobe.exe'))) {
        $env:Path = "$links;$env:Path"
    }
}

if ($Audio) { $Audio = (Resolve-Path -LiteralPath $Audio).Path }
Push-Location -LiteralPath $PSScriptRoot
try {
    if (-not $Audio) { $Audio = Join-Path $PSScriptRoot 'testdata\smoke-ru.wav' }
    if (-not (Test-Path -LiteralPath $Audio -PathType Leaf)) {
        throw "Sample audio is missing. Specify a short speech recording with -Audio."
    }

    $python = Join-Path $PSScriptRoot '.venv-intel\Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $python)) {
        $basePython = Find-Python311
        if (-not $basePython) {
            Install-WinGetPackage 'Python.Python.3.11'
            $basePython = Find-Python311
        }
        if (-not $basePython) { throw 'Python 3.11 was not found after installation.' }
        Invoke-CheckedProgram $basePython @('-m', 'venv', '.venv-intel')
    }

    Add-FFmpegToPath
    if (-not ((Get-Command ffmpeg.exe -ErrorAction SilentlyContinue) -and
              (Get-Command ffprobe.exe -ErrorAction SilentlyContinue))) {
        Install-WinGetPackage 'Gyan.FFmpeg'
        Add-FFmpegToPath
    }
    if (-not ((Get-Command ffmpeg.exe -ErrorAction SilentlyContinue) -and
              (Get-Command ffprobe.exe -ErrorAction SilentlyContinue))) {
        throw 'FFmpeg or FFprobe is missing from PATH after installation.'
    }

    $cache = Join-Path $PSScriptRoot '.cache\pip'
    $revision = '323ca6982c2238f9a7dd728e769dce09e1bcb908'
    Invoke-CheckedProgram $python @('-m', 'pip', '--cache-dir', $cache, 'install', '--upgrade', 'pip')
    Invoke-CheckedProgram $python @(
        '-m', 'pip', '--cache-dir', $cache, 'install',
        'torch==2.8.0+cpu', 'torchaudio==2.8.0+cpu',
        '--index-url', 'https://download.pytorch.org/whl/cpu',
        '--extra-index-url', 'https://pypi.org/simple'
    )
    Invoke-CheckedProgram $python @(
        '-m', 'pip', '--cache-dir', $cache, 'install',
        "gigaam @ https://github.com/salute-developers/GigaAM/archive/$revision.zip",
        'openvino==2026.5.1', 'PyAudioWPatch==0.2.12.9', 'pywebview==5.4'
    )
    if ($SetupOnly) {
        Write-Host 'Setup complete. Run start-hearer.ps1 to open the application.'
        return
    }

    $run = Join-Path $PSScriptRoot ('results\intel-' + (Get-Date -Format 'yyyyMMdd-HHmmss-fff'))
    New-Item -ItemType Directory -Path $run | Out-Null
    $recognition = Join-Path $run 'iris.json'
    Write-Host "Testing GigaAM-v4 RNNT on the Intel GPU. First export can take a few minutes."
    $gpuPassed = $false
    try {
        Invoke-CheckedProgram $python @(
            '-X', 'utf8', 'prototype.py', $Audio, '--model', 'v4_rnnt',
            '--device', 'openvino', '--openvino-target', 'GPU', '--output', $recognition
        )
        $result = Get-Content -LiteralPath $recognition -Raw -Encoding UTF8 | ConvertFrom-Json
        $gpuPassed = $result.backend -eq 'openvino' -and
            $result.device -like 'OpenVINO GPU*Intel*' -and
            -not [string]::IsNullOrWhiteSpace($result.files[0].text)
    } catch {
        Write-Warning "Intel GPU test failed: $($_.Exception.Message)"
    }
    if (-not $gpuPassed) {
        Write-Warning 'Intel GPU recognition was not verified. The recording test will still run.'
    }

    Invoke-CheckedProgram $python @('-X', 'utf8', 'record.py', '--list')
    $capture = Join-Path $run 'capture'
    $recordArguments = @(
        '-X', 'utf8', 'record.py', '--seconds', $Seconds, '--output', $capture
    )
    if ($PSBoundParameters.ContainsKey('Mic')) { $recordArguments += @('--mic', $Mic) }
    if ($PSBoundParameters.ContainsKey('Loopback')) { $recordArguments += @('--loopback', $Loopback) }
    Write-Host "Recording starts in 3 seconds. Speak into the mic and play a sound through Windows."
    Start-Sleep -Seconds 3
    Invoke-CheckedProgram $python $recordArguments
    $recording = Get-Content -LiteralPath (Join-Path $capture 'capture.json') -Raw -Encoding UTF8 |
        ConvertFrom-Json
    foreach ($name in @('microphone', 'system')) {
        $wav = Get-Item -LiteralPath (Join-Path $capture "$name.wav")
        $track = $recording.tracks.$name
        if ($wav.Length -le 44 -or $track.captured_frames -le 0 -or
            $track.callback_errors_or_overflows -gt 0) {
            throw "Check the $name input and capture.json. WAV files are in $capture."
        }
    }
    Write-Host "Both tracks saved to $capture"
    if (-not $gpuPassed) { throw 'Recording finished, but the Intel GPU test did not pass.' }
    Write-Host "Intel GPU recognition passed. Report: $recognition"
}
finally {
    Pop-Location
}
