<#
.SYNOPSIS
Runs one command with the read-only database login from the SecretStore vault (security plan,
stage 6). Prints nothing secret.

.DESCRIPTION
Reads AIDJOBS_READONLY_DB_URL from the vault and sets it for this process and the command it
runs, then removes it. With -Libpq it sets PGHOST, PGPORT, PGDATABASE, PGUSER, PGPASSWORD and
PGSSLMODE=require instead, for tools such as pg_dump that read those. It refuses a value that
is not a connection string for aidjobs_readonly. With -Libpq and the environment variables
AIDJOBS_DB_TLS_HOST (the database server's real host name) and AIDJOBS_DB_CA_FILE (a CA bundle
file) set, the connection uses PGSSLMODE=verify-full instead (see the code below).

Run it from a PowerShell prompt with &, as below. Everything after -- is the command and its
arguments, passed on unchanged. (Through "powershell -File", Windows PowerShell 5.1 takes a
command's options such as -L for this script's own and the command never sees them.)

.EXAMPLE
& .\scripts\with-readonly-db.ps1 -- apps\backend\.venv311\Scripts\python.exe apps\backend\scripts\db_readonly_check.py

.EXAMPLE
& .\scripts\with-readonly-db.ps1 -Libpq -- pg_dump --schema-only --schema=public --file=schema.sql
#>
# Not an advanced script: the command's own options (-c, -f, --file=...) must not be taken for
# this script's parameters, so they arrive in $args.
param([switch]$Libpq)
$ErrorActionPreference = 'Stop'
$name = 'AIDJOBS_READONLY_DB_URL'
if ($args.Count -lt 1) {
    Write-Host "usage: with-readonly-db.ps1 [-Libpq] -- <command> [arguments]"
    exit 2
}
$Command = $args[0]
$Arguments = @($args | Select-Object -Skip 1)

if (-not (Get-Command Get-Secret -ErrorAction SilentlyContinue)) {
    Write-Host "Get-Secret is not available: install Microsoft.PowerShell.SecretManagement and Microsoft.PowerShell.SecretStore (README, 'Secrets on this machine')."
    exit 2
}
try {
    $value = Get-Secret -Name $name -AsPlainText -ErrorAction Stop
} catch {
    Write-Host "$name is not in the vault (README, 'Secrets on this machine')."
    exit 2
}
$uri = $null
if (-not ($value -is [string]) -or $value -notmatch '^postgres(ql)?://aidjobs_readonly[.:@]' -or
    -not [Uri]::TryCreate($value, [UriKind]::Absolute, [ref]$uri) -or -not $uri.Host) {
    $value = $null
    Write-Host "refused: $name is not a connection string for aidjobs_readonly."
    exit 2
}

$set = @{}
if ($Libpq) {
    $user, $password = $uri.UserInfo.Split(':', 2)
    $set['PGHOST'] = $uri.Host
    $set['PGPORT'] = [string]$(if ($uri.Port -gt 0) { $uri.Port } else { 5432 })
    $set['PGDATABASE'] = $uri.AbsolutePath.TrimStart('/')
    $set['PGUSER'] = [Uri]::UnescapeDataString($user)
    $set['PGPASSWORD'] = [Uri]::UnescapeDataString($password)
    $set['PGSSLMODE'] = 'require'
    # Verified TLS: when the caller names the real server (AIDJOBS_DB_TLS_HOST) and a CA bundle
    # (AIDJOBS_DB_CA_FILE), the URL's host (the local end of an SSH tunnel) becomes PGHOSTADDR,
    # the server's name becomes PGHOST, and libpq checks the certificate against that name.
    $tlsHost = [Environment]::GetEnvironmentVariable('AIDJOBS_DB_TLS_HOST', 'Process')
    $caFile = [Environment]::GetEnvironmentVariable('AIDJOBS_DB_CA_FILE', 'Process')
    if ([bool]$tlsHost -ne [bool]$caFile) {
        Write-Host 'refused: set both AIDJOBS_DB_TLS_HOST and AIDJOBS_DB_CA_FILE, or neither.'
        exit 2
    }
    if ($tlsHost -and $caFile) {
        if (-not (Test-Path -LiteralPath $caFile)) {
            Write-Host "refused: the CA bundle $caFile does not exist."
            exit 2
        }
        $set['PGHOSTADDR'] = $uri.Host
        $set['PGHOST'] = $tlsHost
        $set['PGSSLMODE'] = 'verify-full'
        $set['PGSSLROOTCERT'] = $caFile
    }
    $user = $null; $password = $null
} else {
    $set[$name] = $value
}
$value = $null; $uri = $null

$previous = @{}
foreach ($key in $set.Keys) {
    $previous[$key] = [Environment]::GetEnvironmentVariable($key, 'Process')
    [Environment]::SetEnvironmentVariable($key, $set[$key], 'Process')
}
$set = $null
$code = 1
try {
    & $Command @Arguments
    $code = $LASTEXITCODE
} finally {
    foreach ($key in $previous.Keys) {
        [Environment]::SetEnvironmentVariable($key, $previous[$key], 'Process')
    }
}
exit $code
