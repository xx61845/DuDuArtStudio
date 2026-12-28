$ErrorActionPreference = 'Stop'
$homeDir = Join-Path $env:LOCALAPPDATA 'DuDuArtStudio'
$manifest = Get-Content -LiteralPath "$PSScriptRoot\..\..\..\plugin.json" -Raw -Encoding UTF8 | ConvertFrom-Json

function Get-DuDuCli([string]$version) {
    if ($version -cnotmatch '\A1\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\z') {
        throw "Unsupported DuDuArtStudio version: $version"
    }
    $path = Join-Path $homeDir "$version\Scripts\dudu.exe"
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
        throw "DuDuArtStudio $version is not installed. Run its install.ps1 on this PC."
    }
    return $path
}

$cli = Get-DuDuCli $manifest.version
$target = @()
if ($args[0] -eq '--workspace') {
    $target = @($args[0], $args[1])
} elseif ($args[0] -match '^--workspace=(.+)$') {
    $target = @($args[0])
}
# Let the trusted CLI resolve game boundaries before choosing the pinned interpreter.
$cmd = $args[$target.Count]
if ($cmd -and $cmd -notin @('doctor','init','--version') -and
    '--help' -notin $args -and '-h' -notin $args) {
    $probe = & $cli @target modules
    if ($LASTEXITCODE -ne 0) {
        $probe
        exit $LASTEXITCODE
    }
    $project = ($probe -join "`n") | ConvertFrom-Json
    $cli = Get-DuDuCli $project.studio_version
}
& $cli @args
exit $LASTEXITCODE
