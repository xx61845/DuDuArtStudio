param([string]$Python = 'python', [switch]$RegisterPlugin)
$ErrorActionPreference = 'Stop'

$manifest = Get-Content -LiteralPath "$PSScriptRoot\plugins\dudu-artstudio\plugin.json" -Raw -Encoding UTF8 | ConvertFrom-Json
$version = $manifest.version
if ($version -cnotmatch '\A1\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\z') { throw 'Invalid release version' }
$venv = Join-Path $env:LOCALAPPDATA "DuDuArtStudio\$version"
$exe = Join-Path $venv 'Scripts\python.exe'
if (-not (Test-Path -LiteralPath "$venv\pyvenv.cfg")) {
    if (Test-Path -LiteralPath $venv) { throw "Check incomplete installation at $venv" }
    & $Python -I -m venv $venv
    if ($LASTEXITCODE) { throw "Cannot create $venv" }
}
$py = & $exe -I -c "import sys; print('%d.%d' % sys.version_info[:2]); sys.exit(sys.prefix == sys.base_prefix or sys.version_info < (3,11))"
if ($LASTEXITCODE) { throw 'Use an isolated Python 3.11+ environment' }
$options = @()
if ($py -eq '3.15') { $options = @('-c',"$PSScriptRoot\constraints-win-py315.txt") }
$wheel = Join-Path $PSScriptRoot "dist\dudu_artstudio-$version-py3-none-any.whl"
if (-not (Test-Path -LiteralPath $wheel -PathType Leaf)) {
    & $exe -I -m pip wheel --disable-pip-version-check --no-deps --wheel-dir "$PSScriptRoot\dist" $PSScriptRoot
    if ($LASTEXITCODE -or -not (Test-Path -LiteralPath $wheel)) { throw "Expected the $version wheel" }
}
& $exe -I -m pip install --disable-pip-version-check --only-binary=:all: @options "$wheel[mcp,studio]"
if ($LASTEXITCODE) { throw "Cannot install $wheel and its dependencies" }
& $exe -I -m pip check
if ($LASTEXITCODE) { throw 'Dependency check failed' }
$cli = Join-Path $venv 'Scripts\dudu.exe'
$actual = & $cli --version
if ($LASTEXITCODE -or ($actual -split ' ')[-1] -ne $version) { throw "Expected DuDuArtStudio $version" }
Write-Output $cli

if ($RegisterPlugin) {
    & codex plugin marketplace add $PSScriptRoot
    if ($LASTEXITCODE) { throw 'Codex marketplace registration failed. Check existing marketplace paths.' }
    $result = & codex plugin add dudu-artstudio@dudu-art-tools --json
    if ($LASTEXITCODE) { throw 'Codex plugin installation failed' }
    $plugin = $result | ConvertFrom-Json
    if ($plugin.version -ne $version -or -not (Test-Path -LiteralPath "$($plugin.installedPath)\skills\dudu-art-production\scripts\dudu.ps1")) {
        throw "Check the DuDuArtStudio $version plugin cache"
    }
    Write-Output "Installed $($plugin.pluginId) $version. Start a new Codex session."
}
