<#
.SYNOPSIS
Weekly off-server backup of the AidJobs production database (Lightsail PostgreSQL) to this
machine, through an SSH tunnel and the read-only login from the vault. Prints nothing secret.

.DESCRIPTION
The database is private: only the Lightsail server can reach it. This script opens an SSH tunnel
through the server (local port 15432), runs pg_dump as aidjobs_readonly (the login whose URL in
the vault, AIDJOBS_READONLY_DB_URL, points at 127.0.0.1:15432), checks the dump with pg_restore
--list, keeps the newest -Keep dumps, and closes the tunnel. The four personal-data tables are
outside the read-only login's reach and are excluded. Records: docs/architecture/supabase-to-aws-migration-plan.md.

.EXAMPLE
& .\scripts\backup-aws-db.ps1

.EXAMPLE
& .\scripts\backup-aws-db.ps1 -Keep 12 -Destination D:\aidjobs-backups\weekly
#>
param(
    [string]$Destination = (Join-Path $env:USERPROFILE 'aidjobs-backups\weekly'),
    [int]$Keep = 8,
    [string]$Key = (Join-Path $env:USERPROFILE 'Downloads\LightsailDefaultKey-ap-southeast-1.pem'),
    [string]$Server = 'ubuntu@47.131.100.91',
    [string]$DbEndpoint = 'ls-54cbf1d3608c2ae5829190f181501f1dae569057.clegusigcxl7.ap-southeast-1.rds.amazonaws.com',
    [int]$LocalPort = 15432,
    [string]$CaFile = (Join-Path $env:USERPROFILE 'aidjobs-backups\rds-global-bundle.pem'),
    [string]$CaUrl = 'https://truststore.pki.rds.amazonaws.com/global/global-bundle.pem'
)
$ErrorActionPreference = 'Stop'
$pgbin = Get-ChildItem 'C:\Program Files\PostgreSQL\*\bin\pg_dump.exe' -ErrorAction SilentlyContinue |
    Sort-Object { [int]($_.Directory.Parent.Name) } -Descending | Select-Object -First 1
if (-not $pgbin) { Write-Host 'FAIL: pg_dump 17 or later is not installed'; exit 2 }
$bin = $pgbin.Directory.FullName
if (-not (Test-Path $Key)) { Write-Host "FAIL: SSH key not found at $Key"; exit 2 }
New-Item -ItemType Directory -Force $Destination | Out-Null
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$file = Join-Path $Destination "aidjobs-aws-$stamp.dump"
$log = Join-Path $Destination 'backup.log'
function Log($m) { $line = "$(Get-Date -Format s) $m"; Write-Host $line; Add-Content -Path $log -Value $line }

$tunnel = $null
$code = 1
try {
    $busy = Get-NetTCPConnection -LocalPort $LocalPort -State Listen -ErrorAction SilentlyContinue
    if ($busy) { throw "local port $LocalPort is already in use (another tunnel?)" }
    $sshArgs = @('-N', '-L', "${LocalPort}:${DbEndpoint}:5432", '-i', $Key, '-o', 'ExitOnForwardFailure=yes',
        '-o', 'ServerAliveInterval=15', '-o', 'StrictHostKeyChecking=accept-new', $Server)
    $tunnel = Start-Process -FilePath ssh -ArgumentList $sshArgs -WindowStyle Hidden -PassThru
    $up = $false
    for ($i = 0; $i -lt 30; $i++) {
        Start-Sleep -Seconds 1
        if ($tunnel.HasExited) { throw 'the SSH tunnel exited (key, server or network problem)' }
        if (Get-NetTCPConnection -LocalPort $LocalPort -State Listen -ErrorAction SilentlyContinue) { $up = $true; break }
    }
    if (-not $up) { throw 'the SSH tunnel did not open within 30 seconds' }

    # Verified TLS: the certificate is checked against the database's real name, through the tunnel.
    if (-not (Test-Path $CaFile)) {
        try {
            Invoke-WebRequest -Uri $CaUrl -OutFile $CaFile -UseBasicParsing
            if ((Select-String -Path $CaFile -Pattern 'BEGIN CERTIFICATE' | Measure-Object).Count -lt 2) {
                throw "the downloaded CA bundle from $CaUrl is not a certificate bundle"
            }
        } catch {
            Remove-Item $CaFile -ErrorAction SilentlyContinue
            throw
        }
        Log "downloaded the RDS CA bundle to $CaFile"
    }
    $env:AIDJOBS_DB_TLS_HOST = $DbEndpoint
    $env:AIDJOBS_DB_CA_FILE = $CaFile
    & "$PSScriptRoot\with-readonly-db.ps1" -Libpq -- "$bin\pg_dump.exe" --format=custom --schema=public --no-owner --no-privileges `
        --exclude-table=public.users --exclude-table=public.payments `
        --exclude-table=public.find_earn_submissions --exclude-table=public.findearn_submissions `
        "--file=$file"
    if ($LASTEXITCODE -ne 0) { throw "pg_dump failed (exit $LASTEXITCODE)" }

    $list = & "$bin\pg_restore.exe" --list $file
    $need = @('TABLE DATA public jobs ', 'TABLE DATA public sources ')
    foreach ($n in $need) { if (-not ($list -match [regex]::Escape($n))) { throw "dump check failed: no '$n' entry" } }
    $size = (Get-Item $file).Length
    if ($size -lt 1MB) { throw "dump is suspiciously small ($size bytes)" }
    Log "OK $file ($size bytes; pg_restore --list shows jobs and sources)"

    $old = Get-ChildItem $Destination -Filter 'aidjobs-aws-*.dump' | Sort-Object LastWriteTime -Descending | Select-Object -Skip $Keep
    foreach ($o in $old) { Remove-Item $o.FullName; Log "pruned $($o.Name)" }
    $code = 0
} catch {
    Log "FAIL $($_.Exception.Message)"
    if (Test-Path $file) { Remove-Item $file -ErrorAction SilentlyContinue }
} finally {
    Remove-Item Env:AIDJOBS_DB_TLS_HOST, Env:AIDJOBS_DB_CA_FILE -ErrorAction SilentlyContinue
    if ($tunnel -and -not $tunnel.HasExited) { Stop-Process -Id $tunnel.Id -Force -ErrorAction SilentlyContinue }
}
exit $code
