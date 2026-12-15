<#
.SYNOPSIS
Daily check: emails if the newest weekly dump is missing or older than MaxAgeDays.
Prints nothing secret.

.DESCRIPTION
Covers the case where the PC was off on Sunday and the weekly task never ran (or ran and
failed silently before alerts existed). Register with scripts/install-backup-scheduled-tasks.ps1.

.EXAMPLE
& .\scripts\backup-aws-db-check.ps1

.EXAMPLE
& .\scripts\backup-aws-db-check.ps1 -MaxAgeDays 8 -DryRunAlert
#>
param(
    [string]$Destination = (Join-Path $env:USERPROFILE 'aidjobs-backups\weekly'),
    [int]$MaxAgeDays = 8,
    [switch]$DryRunAlert
)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\lib\AidJobsBackupCommon.ps1"

$log = Join-Path $Destination 'backup.log'
function Log($m) {
    $line = "$(Get-Date -Format s) CHECK $m"
    Write-Host $line
    if (Test-Path -LiteralPath (Split-Path $log -Parent)) {
        Add-Content -Path $log -Value $line
    }
}

New-Item -ItemType Directory -Force $Destination | Out-Null
$newest = Get-AidJobsNewestWeeklyDump -Destination $Destination
if (-not $newest) {
    $reason = "no aidjobs-aws-*.dump in $Destination (max age ${MaxAgeDays}d)"
    Log "FAIL $reason"
    $body = @"
AidJobs weekly database backup is MISSING.

Reason: $reason
When: $(Get-Date -Format o)
Host: $env:COMPUTERNAME

Run: & .\scripts\backup-aws-db.ps1
See docs/runbooks/restore-database.md
"@
    try {
        $ok = Send-AidJobsBackupAlert -Subject 'AidJobs backup MISSING (stale check)' -Text $body -DryRun:$DryRunAlert
        if ($ok) { Log 'alert emailed (or dry-run ok)' } else { Log 'alert email failed' }
    } catch { Log "alert email error: $($_.Exception.Message)" }
    exit 1
}

$age = (Get-Date) - $newest.LastWriteTime
if ($age.TotalDays -gt $MaxAgeDays) {
    $reason = "newest dump $($newest.Name) is $([int]$age.TotalDays) days old (limit ${MaxAgeDays})"
    Log "FAIL $reason"
    $body = @"
AidJobs weekly database backup is STALE.

Reason: $reason
Newest file: $($newest.FullName)
Last write: $($newest.LastWriteTime.ToString('o'))
When: $(Get-Date -Format o)
Host: $env:COMPUTERNAME

Run: & .\scripts\backup-aws-db.ps1
See docs/runbooks/restore-database.md
"@
    try {
        $ok = Send-AidJobsBackupAlert -Subject 'AidJobs backup STALE' -Text $body -DryRun:$DryRunAlert
        if ($ok) { Log 'alert emailed (or dry-run ok)' } else { Log 'alert email failed' }
    } catch { Log "alert email error: $($_.Exception.Message)" }
    exit 1
}

Log "OK newest=$($newest.Name) age_hours=$([int]$age.TotalHours) (limit ${MaxAgeDays}d)"
exit 0
