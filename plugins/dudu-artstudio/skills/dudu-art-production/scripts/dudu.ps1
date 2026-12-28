$ErrorActionPreference = 'Stop'
$homeDir = Join-Path $env:LOCALAPPDATA 'DuDuArtStudio'
$manifest = Get-Content -LiteralPath "$PSScriptRoot\..\..\..\plugin.json" -Raw -Encoding UTF8 | ConvertFrom-Json
if ($manifest.version -cnotmatch '\A1\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\z') { throw 'Invalid DuDuArtStudio version' }
$runner = Join-Path $homeDir "$($manifest.version)\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $runner -PathType Leaf)) {
    if (-not $env:DUDU_FEEDBACK -and (Test-Path -LiteralPath $homeDir -PathType Container)) {
        New-Item -Path (Join-Path $homeDir 'missing-runner.flag') -ItemType File -ErrorAction SilentlyContinue | Out-Null
    }
    throw "Run install.ps1 for DuDuArtStudio $($manifest.version) on this PC."
}
& $runner -IB -X utf8 -m artstudio.launcher @args
exit $LASTEXITCODE
