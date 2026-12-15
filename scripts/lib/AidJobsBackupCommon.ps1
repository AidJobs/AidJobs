# Shared helpers for AidJobs backup scripts. Dot-source only. Prints nothing secret.
$ErrorActionPreference = 'Stop'

function Get-AidJobsVaultSecret {
    param([Parameter(Mandatory)][string]$Name, [switch]$Optional)
    if (-not (Get-Command Get-Secret -ErrorAction SilentlyContinue)) {
        throw "Get-Secret is not available: install Microsoft.PowerShell.SecretManagement and Microsoft.PowerShell.SecretStore (README)."
    }
    try {
        $value = Get-Secret -Name $Name -AsPlainText -ErrorAction Stop
    } catch {
        if ($Optional) { return $null }
        throw "$Name is not in the vault (README, 'Secrets on this machine')."
    }
    if (-not ($value -is [string]) -or [string]::IsNullOrWhiteSpace($value)) {
        if ($Optional) { return $null }
        throw "$Name is empty in the vault."
    }
    return $value
}

function Send-AidJobsBackupAlert {
    <#
    .SYNOPSIS
    Emails a short alert via Resend. Never logs the API key or the response body.
    Returns $true on HTTP 2xx, otherwise $false.
    #>
    param(
        [Parameter(Mandatory)][string]$Subject,
        [Parameter(Mandatory)][string]$Text,
        [switch]$DryRun
    )
    $apiKey = Get-AidJobsVaultSecret -Name 'RESEND_API_KEY'
    $toAddr = Get-AidJobsVaultSecret -Name 'AIDJOBS_BACKUP_ALERT_TO'
    $fromAddr = Get-AidJobsVaultSecret -Name 'AIDJOBS_BACKUP_ALERT_FROM' -Optional
    if (-not $fromAddr) { $fromAddr = 'AidJobs Backup <onboarding@resend.dev>' }

    if ($DryRun) {
        Write-Host "DRY-RUN alert to vault recipient: $Subject"
        return $true
    }

    $payload = @{
        from    = $fromAddr
        to      = @($toAddr)
        subject = $Subject
        text    = $Text
    } | ConvertTo-Json -Compress

    # Mirror crawl_health.send_resend: no redirects; Authorization is not followed.
    $headers = @{
        Authorization = "Bearer $apiKey"
        Accept        = 'application/json'
    }
    $apiKey = $null
    try {
        $resp = Invoke-WebRequest -Uri 'https://api.resend.com/emails' -Method POST `
            -ContentType 'application/json; charset=utf-8' -Headers $headers `
            -Body ([Text.Encoding]::UTF8.GetBytes($payload)) `
            -MaximumRedirection 0 -UseBasicParsing -TimeoutSec 30
        $code = [int]$resp.StatusCode
    } catch {
        $ex = $_.Exception
        if ($ex.Response -and $ex.Response.StatusCode) {
            $code = [int]$ex.Response.StatusCode
        } else {
            Write-Host "alert send failed: $($ex.Message)"
            return $false
        }
    } finally {
        $headers = $null
    }
    if ($code -ge 200 -and $code -lt 300) { return $true }
    Write-Host "alert send returned HTTP $code"
    return $false
}

function Get-AidJobsNewestWeeklyDump {
    param([Parameter(Mandatory)][string]$Destination)
    Get-ChildItem -LiteralPath $Destination -Filter 'aidjobs-aws-*.dump' -ErrorAction SilentlyContinue |
        Sort-Object LastWriteTime -Descending |
        Select-Object -First 1
}

function Test-AidJobsBackupAge {
    <#
    .SYNOPSIS
    Returns $true when a dump exists and is at most MaxAgeDays old.
    #>
    param(
        [Parameter(Mandatory)][string]$Destination,
        [int]$MaxAgeDays = 8
    )
    $newest = Get-AidJobsNewestWeeklyDump -Destination $Destination
    if (-not $newest) { return $false }
    return ($newest.LastWriteTime -ge (Get-Date).AddDays(-1 * $MaxAgeDays))
}
