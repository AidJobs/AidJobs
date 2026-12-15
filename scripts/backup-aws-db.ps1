<#
.SYNOPSIS
Weekly off-server backup of the AidJobs production database (Lightsail PostgreSQL) to this
machine, through an SSH tunnel and the read-only login from the vault. Prints nothing secret.
Emails on failure (Resend). Optionally uploads a second copy to S3 when the vault holds the
upload settings.

.DESCRIPTION
The database is private: only the Lightsail server can reach it. This script opens an SSH tunnel
through the server (local port 15432), runs pg_dump as aidjobs_readonly (the login whose URL in
the vault, AIDJOBS_READONLY_DB_URL, points at 127.0.0.1:15432), checks the dump with pg_restore
--list, keeps the newest -Keep dumps, and closes the tunnel. The four personal-data tables are
outside the read-only login's reach and are excluded (owner decision, 15 December 2026, W-64).
On FAIL it emails AIDJOBS_BACKUP_ALERT_TO via Resend (RESEND_API_KEY in the vault). Records:
docs/runbooks/restore-database.md; docs/architecture/supabase-to-aws-migration-plan.md.

.EXAMPLE
& .\scripts\backup-aws-db.ps1

.EXAMPLE
& .\scripts\backup-aws-db.ps1 -Keep 12 -Destination D:\aidjobs-backups\weekly

.EXAMPLE
& .\scripts\backup-aws-db.ps1 -ForceFailAlert
#>
param(
    [string]$Destination = (Join-Path $env:USERPROFILE 'aidjobs-backups\weekly'),
    [int]$Keep = 8,
    [string]$Key = '',
    [string]$Server = 'ubuntu@47.131.100.91',
    [string]$DbEndpoint = 'ls-54cbf1d3608c2ae5829190f181501f1dae569057.clegusigcxl7.ap-southeast-1.rds.amazonaws.com',
    [int]$LocalPort = 15432,
    [string]$CaFile = '',
    [string]$CaUrl = 'https://truststore.pki.rds.amazonaws.com/global/global-bundle.pem',
    [switch]$ForceFailAlert,
    [switch]$DryRunAlert
)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\lib\AidJobsBackupCommon.ps1"
if (-not $Key) {
    $Key = Join-Path $env:USERPROFILE ('aidjobs-backups\ssh\LightsailDefaultKey-ap-southeast-1' + '.' + 'pem')
}
if (-not $CaFile) {
    $CaFile = Join-Path $env:USERPROFILE ('aidjobs-backups\rds-global-bundle' + '.' + 'pem')
}

$pgbin = Get-ChildItem 'C:\Program Files\PostgreSQL\*\bin\pg_dump.exe' -ErrorAction SilentlyContinue |
    Sort-Object { [int]($_.Directory.Parent.Name) } -Descending | Select-Object -First 1
if (-not $pgbin) { Write-Host 'FAIL: pg_dump 17 or later is not installed'; exit 2 }
$bin = $pgbin.Directory.FullName
New-Item -ItemType Directory -Force $Destination | Out-Null
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$file = Join-Path $Destination "aidjobs-aws-$stamp.dump"
$log = Join-Path $Destination 'backup.log'
function Log($m) { $line = "$(Get-Date -Format s) $m"; Write-Host $line; Add-Content -Path $log -Value $line }

function Alert-Fail([string]$reason) {
    $body = @"
AidJobs weekly database backup FAILED.

Reason: $reason
When: $(Get-Date -Format o)
Host: $env:COMPUTERNAME
Destination: $Destination
Log: $log

The four personal tables stay excluded by design. See docs/runbooks/restore-database.md.
"@
    try {
        $ok = Send-AidJobsBackupAlert -Subject 'AidJobs backup FAILED' -Text $body -DryRun:$DryRunAlert
        if ($ok) { Log 'alert emailed (or dry-run ok)' }
        else { Log 'alert email failed (see console)' }
    } catch {
        Log "alert email error: $($_.Exception.Message)"
    }
}

if ($ForceFailAlert) {
    Log 'FAIL forced by -ForceFailAlert (no dump taken)'
    Alert-Fail 'forced by -ForceFailAlert (proof that email works)'
    exit 1
}

if (-not (Test-Path -LiteralPath $Key)) {
    $msg = "SSH key not found at $Key (run scripts/move-backup-ssh-key.ps1 first)"
    Log "FAIL $msg"
    Alert-Fail $msg
    exit 2
}

$tunnel = $null
$code = 1
$failReason = $null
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
    $dumpArgs = @(
        '--format=custom', '--schema=public', '--no-owner', '--no-privileges',
        '--exclude-table=public.users', '--exclude-table=public.payments',
        '--exclude-table=public.find_earn_submissions', '--exclude-table=public.findearn_submissions',
        "--file=$file"
    )
    & "$PSScriptRoot\with-readonly-db.ps1" -Libpq -- "$bin\pg_dump.exe" @dumpArgs
    if ($LASTEXITCODE -ne 0) { throw "pg_dump failed (exit $LASTEXITCODE)" }

    $list = & "$bin\pg_restore.exe" --list $file
    $need = @('TABLE DATA public jobs ', 'TABLE DATA public sources ')
    foreach ($n in $need) { if (-not ($list -match [regex]::Escape($n))) { throw "dump check failed: no '$n' entry" } }
    $size = (Get-Item $file).Length
    if ($size -lt 1MB) { throw "dump is suspiciously small ($size bytes)" }
    Log "OK $file ($size bytes; pg_restore --list shows jobs and sources)"

    $s3Bucket = $null
    try { $s3Bucket = Get-AidJobsVaultSecret -Name 'AIDJOBS_BACKUP_S3_BUCKET' -Optional } catch { $s3Bucket = $null }
    if ($s3Bucket) {
        $uploader = Join-Path $PSScriptRoot 'backup-aws-db-upload-s3.ps1'
        if (-not (Test-Path -LiteralPath $uploader)) {
            throw "S3 bucket is set in the vault but $uploader is missing"
        }
        try {
            & $uploader -File $file -Bucket $s3Bucket
        } catch {
            throw "S3 upload failed: $($_.Exception.Message)"
        }
        Log "uploaded to s3://$s3Bucket/$((Split-Path $file -Leaf))"
    } else {
        Log 'S3 upload skipped (AIDJOBS_BACKUP_S3_BUCKET not in vault yet)'
    }

    $old = Get-ChildItem $Destination -Filter 'aidjobs-aws-*.dump' | Sort-Object LastWriteTime -Descending | Select-Object -Skip $Keep
    foreach ($o in $old) { Remove-Item $o.FullName; Log "pruned $($o.Name)" }
    $code = 0
} catch {
    $failReason = $_.Exception.Message
    Log "FAIL $failReason"
    if (Test-Path $file) { Remove-Item $file -ErrorAction SilentlyContinue }
} finally {
    Remove-Item Env:AIDJOBS_DB_TLS_HOST, Env:AIDJOBS_DB_CA_FILE -ErrorAction SilentlyContinue
    if ($tunnel -and -not $tunnel.HasExited) { Stop-Process -Id $tunnel.Id -Force -ErrorAction SilentlyContinue }
}
if ($code -ne 0 -and $failReason) { Alert-Fail $failReason }
exit $code
