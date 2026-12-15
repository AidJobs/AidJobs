<#
.SYNOPSIS
Read-only dump of production public schema into infra/schema_baseline.sql (T1-04 / W-67).
Prints nothing secret. Ask the owner before running.

.DESCRIPTION
aidjobs_app lacks SELECT on some public tables, so a plain tunnel pg_dump --schema=public
fails. This script copies scripts/_server_schema_dump.py to the Lightsail host, runs it
against the local PgBouncer URL (read-only session), fetches the file, then runs
scripts/_postprocess_schema_baseline.py (restrict/RLS strip, function order).

.EXAMPLE
& .\scripts\dump-schema-baseline.ps1
#>
param(
    [string]$OutFile = '',
    [string]$Key = '',
    [string]$Server = 'ubuntu@47.131.100.91'
)
$ErrorActionPreference = 'Stop'
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
if (-not $OutFile) { $OutFile = Join-Path $RepoRoot 'infra\schema_baseline.sql' }
if (-not $Key) {
    $Key = Join-Path $env:USERPROFILE ('aidjobs-backups\ssh\LightsailDefaultKey-ap-southeast-1' + '.' + 'pem')
}
if (-not (Test-Path -LiteralPath $Key)) { throw "SSH key not found at $Key" }

$dumpPy = Join-Path $RepoRoot 'scripts\_server_schema_dump.py'
$postPy = Join-Path $RepoRoot 'scripts\_postprocess_schema_baseline.py'
if (-not (Test-Path -LiteralPath $dumpPy)) { throw "missing $dumpPy" }
if (-not (Test-Path -LiteralPath $postPy)) { throw "missing $postPy" }

$ssh = @('-i', $Key, '-o', 'StrictHostKeyChecking=accept-new', $Server)
scp @('-i', $Key, '-o', 'StrictHostKeyChecking=accept-new', $dumpPy, "${Server}:/tmp/_server_schema_dump.py")
if ($LASTEXITCODE -ne 0) { throw "scp dump script failed" }

ssh @ssh '/home/ubuntu/AidJobs/apps/backend/.venv/bin/python /tmp/_server_schema_dump.py'
if ($LASTEXITCODE -ne 0) { throw "server schema dump failed" }

scp @('-i', $Key, '-o', 'StrictHostKeyChecking=accept-new', "${Server}:/tmp/aidjobs-schema-baseline.sql", $OutFile)
if ($LASTEXITCODE -ne 0) { throw "scp baseline failed" }

ssh @ssh 'rm -f /tmp/_server_schema_dump.py /tmp/aidjobs-schema-baseline.sql /tmp/aidjobs-schema-baseline-raw.sql'

python $postPy $OutFile
if ($LASTEXITCODE -ne 0) { throw "postprocess failed" }

$bytes = (Get-Item -LiteralPath $OutFile).Length
$text = Get-Content -LiteralPath $OutFile -Raw
$tables = ([regex]::Matches($text, '(?i)CREATE TABLE')).Count
Write-Host "OK wrote $OutFile ($bytes bytes; CREATE TABLE count=$tables)"
