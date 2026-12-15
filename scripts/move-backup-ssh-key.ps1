<#
.SYNOPSIS
Moves the Lightsail SSH key out of Downloads into aidjobs-backups\ssh with a Mir-only ACL.
Prints nothing secret (only paths and whether the move happened).

.EXAMPLE
& .\scripts\move-backup-ssh-key.ps1
#>
param(
    [string]$Source = (Join-Path $env:USERPROFILE 'Downloads\LightsailDefaultKey-ap-southeast-1.pem'),
    [string]$DestDir = (Join-Path $env:USERPROFILE 'aidjobs-backups\ssh'),
    [string]$DestName = 'LightsailDefaultKey-ap-southeast-1.pem'
)
$ErrorActionPreference = 'Stop'
$dest = Join-Path $DestDir $DestName
New-Item -ItemType Directory -Force $DestDir | Out-Null

if (Test-Path -LiteralPath $dest) {
    Write-Host "already in place: $dest"
} elseif (Test-Path -LiteralPath $Source) {
    Move-Item -LiteralPath $Source -Destination $dest
    Write-Host "moved key to $dest"
} else {
    Write-Host "FAIL: key not found at $Source and not at $dest"
    exit 2
}

# Restrict ACL to the current user when the process has the right. icacls is enough on
# a normal interactive session; agents without SeSecurityPrivilege skip without failing.
$user = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$icacls = Get-Command icacls.exe -ErrorAction SilentlyContinue
if ($icacls) {
    & icacls.exe $dest /inheritance:r | Out-Null
    & icacls.exe $dest /grant:r "${user}:F" | Out-Null
    if ($LASTEXITCODE -eq 0) {
        Write-Host "ACL set to current user only on $dest"
    } else {
        Write-Host "WARN: could not tighten ACL on $dest (exit $LASTEXITCODE); key is still moved"
    }
} else {
    Write-Host "WARN: icacls not found; key is at $dest without an ACL tighten"
}
exit 0
