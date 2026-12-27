param([switch]$SystemOnly)
$ErrorActionPreference = 'Stop'
$exe = Join-Path $PSScriptRoot 'Wpf\bin\Release\net10.0-windows\Hearer.exe'
if (!(Test-Path -LiteralPath $exe)) {
    $sdk = Join-Path $PSScriptRoot '.cache\sdk\dotnet.exe'
    if (!(Test-Path -LiteralPath $sdk)) { $sdk = 'dotnet.exe' }
    & $sdk build (Join-Path $PSScriptRoot 'Wpf\Hearer.csproj') -c Release
    if ($LASTEXITCODE -ne 0) { throw 'Hearer requires .NET 10 SDK to build.' }
}
if ($SystemOnly) { Start-Process -FilePath $exe -ArgumentList '--system-only' }
else { Start-Process -FilePath $exe }
