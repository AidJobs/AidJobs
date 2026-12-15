<#
.SYNOPSIS
Registers the weekly backup and daily age-check tasks.

.DESCRIPTION
Default (owner decision 15 December 2026, W-64): Interactive logon — runs when this Windows
account is signed in (or next time after the PC was off, via StartWhenAvailable). Microsoft
account + "run whether signed in or not" (Password logon) failed on this PC even with the
correct Microsoft password; the daily age-check email covers a missed week so it is not silent.

Optional -PasswordLogon retries Password logon (asks for the account credential once).

.EXAMPLE
& .\scripts\install-backup-scheduled-tasks.ps1

.EXAMPLE
& .\scripts\install-backup-scheduled-tasks.ps1 -PasswordLogon -UserId 'MUBASHER\Mir'
#>
param(
    [string]$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path,
    [string]$UserId = ($env:COMPUTERNAME + '\' + $env:USERNAME),
    [switch]$PasswordLogon
)
$ErrorActionPreference = 'Stop'

$weeklyName = 'AidJobs weekly AWS database backup'
$dailyName = 'AidJobs daily backup age check'
$backupScript = Join-Path $RepoRoot 'scripts\backup-aws-db.ps1'
$checkScript = Join-Path $RepoRoot 'scripts\backup-aws-db-check.ps1'
foreach ($p in @($backupScript, $checkScript)) {
    if (-not (Test-Path -LiteralPath $p)) { throw "missing $p" }
}

$plain = $null
$logonType = 'Interactive'
if ($PasswordLogon) {
    $logonType = 'Password'
    $secure = Read-Host -AsSecureString "Windows account credential for $UserId (Task Scheduler keeps it; not stored in the repo)"
    $cred = New-Object System.Management.Automation.PSCredential ($UserId, $secure)
    $plain = $cred.GetNetworkCredential().Password
    $secure = $null
    $cred = $null
}

Write-Host "Registering tasks as $UserId (LogonType=$logonType)."

function Register-AidJobsTask {
    param(
        [string]$Name,
        [string]$ScriptPath,
        [CimInstance]$Trigger
    )
    $arg = "-NoProfile -ExecutionPolicy Bypass -File `"$ScriptPath`""
    $action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument $arg
    $settings = New-ScheduledTaskSettingsSet `
        -StartWhenAvailable `
        -AllowStartIfOnBatteries `
        -DontStopIfGoingOnBatteries `
        -ExecutionTimeLimit (New-TimeSpan -Minutes 30)
    $principal = New-ScheduledTaskPrincipal -UserId $UserId -LogonType $logonType -RunLevel Limited
    $task = New-ScheduledTask -Action $action -Trigger $Trigger -Settings $settings -Principal $principal
    Unregister-ScheduledTask -TaskName $Name -Confirm:$false -ErrorAction SilentlyContinue
    if ($PasswordLogon) {
        Register-ScheduledTask -TaskName $Name -InputObject $task -User $UserId -Password $plain -ErrorAction Stop | Out-Null
    } else {
        Register-ScheduledTask -TaskName $Name -InputObject $task -ErrorAction Stop | Out-Null
    }
    $info = Get-ScheduledTask -TaskName $Name -ErrorAction Stop
    if ($info.Principal.LogonType -ne $logonType) {
        throw "$Name registered but LogonType is $($info.Principal.LogonType), expected $logonType"
    }
    Write-Host "registered $Name (LogonType=$logonType)"
    Get-ScheduledTaskInfo -TaskName $Name |
        Select-Object TaskName, NextRunTime, LastRunTime, LastTaskResult |
        Format-List
}

try {
    $weeklyTrigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Sunday -At '10:00'
    Register-AidJobsTask -Name $weeklyName -ScriptPath $backupScript -Trigger $weeklyTrigger

    $dailyTrigger = New-ScheduledTaskTrigger -Daily -At '10:30'
    Register-AidJobsTask -Name $dailyName -ScriptPath $checkScript -Trigger $dailyTrigger
} finally {
    $plain = $null
}

Write-Host 'Done. Daily age-check emails if the newest dump is missing or older than 8 days.'
exit 0
