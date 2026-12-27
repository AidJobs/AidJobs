<#
.SYNOPSIS
Weekly read-only drift check: production public catalogs vs infra/schema_baseline.sql (T1-04 / W-67).
Prints nothing secret. Ask before opening the tunnel. Exit 1 on unexplained drift.

.DESCRIPTION
Compares table names, columns (name/type/nullability), and check-constraint names in public
against the committed baseline. Does not auto-apply. Prefer the hybrid server catalog probe
(scripts/_server_schema_drift.py) because aidjobs_app lacks SELECT on some tables.
The manifest's [active] migration files are sent too: what they create (for example S-2's
three tables) is expected although the baseline dump lacks it, and is listed under
"expected_from_active" instead of failing the check.

.EXAMPLE
& .\scripts\check-schema-drift.ps1
#>
param(
    [string]$Baseline = '',
    [string]$Key = '',
    [string]$Server = 'ubuntu@47.131.100.91'
)
$ErrorActionPreference = 'Stop'
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
if (-not $Baseline) { $Baseline = Join-Path $RepoRoot 'infra\schema_baseline.sql' }
if (-not (Test-Path -LiteralPath $Baseline)) { throw "baseline missing: $Baseline" }
if (-not $Key) {
    $Key = Join-Path $env:USERPROFILE ('aidjobs-backups\ssh\LightsailDefaultKey-ap-southeast-1' + '.' + 'pem')
}
if (-not (Test-Path -LiteralPath $Key)) { throw "SSH key not found at $Key" }

$driftPy = Join-Path $RepoRoot 'scripts\_server_schema_drift.py'
if (-not (Test-Path -LiteralPath $driftPy)) { throw "missing $driftPy" }

$manifest = Join-Path $RepoRoot 'infra\migrations\manifest.txt'
$section = ''
$activeSql = @()
foreach ($line in Get-Content -LiteralPath $manifest) {
    $entry = $line.Trim()
    if ($entry -match '^\[(\w+)\]$') { $section = $Matches[1]; continue }
    if ($section -ne 'active' -or -not $entry -or $entry.StartsWith('#')) { continue }
    $path = Join-Path $RepoRoot ('infra\migrations\' + $entry)
    if (-not (Test-Path -LiteralPath $path)) { throw "[active] file missing: $entry" }
    $activeSql += Get-Content -LiteralPath $path -Raw -Encoding UTF8
}
$localActive = Join-Path $env:TEMP ('aidjobs-schema-active-' + [guid]::NewGuid().ToString('n') + '.sql')
[IO.File]::WriteAllText($localActive, ($activeSql -join "`n"), (New-Object Text.UTF8Encoding $false))

$remoteBaseline = '/tmp/aidjobs-schema-baseline-compare.sql'
$remoteActive = '/tmp/aidjobs-schema-active-compare.sql'
$remoteOut = '/tmp/aidjobs-schema-drift.json'
try {
    scp -i $Key -o StrictHostKeyChecking=accept-new $driftPy "${Server}:/tmp/_server_schema_drift.py"
    if ($LASTEXITCODE -ne 0) { throw 'scp drift script failed' }
    scp -i $Key -o StrictHostKeyChecking=accept-new $Baseline "${Server}:${remoteBaseline}"
    if ($LASTEXITCODE -ne 0) { throw 'scp baseline failed' }
    scp -i $Key -o StrictHostKeyChecking=accept-new $localActive "${Server}:${remoteActive}"
    if ($LASTEXITCODE -ne 0) { throw 'scp active migrations failed' }
} finally {
    Remove-Item -LiteralPath $localActive -ErrorAction SilentlyContinue
}

ssh -i $Key -o StrictHostKeyChecking=accept-new $Server "/home/ubuntu/AidJobs/apps/backend/.venv/bin/python /tmp/_server_schema_drift.py --baseline $remoteBaseline --active $remoteActive --out $remoteOut"
$code = $LASTEXITCODE

$localOut = Join-Path $env:TEMP ('aidjobs-schema-drift-' + [guid]::NewGuid().ToString('n') + '.json')
scp -i $Key -o StrictHostKeyChecking=accept-new "${Server}:${remoteOut}" $localOut
ssh -i $Key -o StrictHostKeyChecking=accept-new $Server "rm -f /tmp/_server_schema_drift.py $remoteBaseline $remoteActive $remoteOut"

if (Test-Path -LiteralPath $localOut) {
    Get-Content -LiteralPath $localOut -Raw | Write-Host
    Remove-Item $localOut -ErrorAction SilentlyContinue
}
if ($code -ne 0) { throw "schema drift detected (exit $code)" }
Write-Host 'OK: production public schema matches committed baseline plus [active] migrations (tables/columns/checks).'
