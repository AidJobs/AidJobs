<#
.SYNOPSIS
Restores a weekly AidJobs dump into a disposable local PostgreSQL database and prints counts.
Strips Amazon RDS-only column options (pg_attver) that vanilla PostgreSQL rejects.
Prints nothing secret. Drops the database when -KeepDb is not set.

.EXAMPLE
& .\scripts\restore-aws-db-local.ps1

.EXAMPLE
& .\scripts\restore-aws-db-local.ps1 -KeepDb
#>
param(
    [string]$Dump = '',
    [string]$Database = 'aidjobs_restore_drill',
    [string]$PgBin = 'C:\Program Files\PostgreSQL\17\bin',
    [switch]$KeepDb
)
$ErrorActionPreference = 'Stop'
if (-not (Test-Path -LiteralPath (Join-Path $PgBin 'psql.exe'))) {
    throw "PostgreSQL tools not found under $PgBin"
}
if (-not $Dump) {
    $Dump = @(
        Get-ChildItem (Join-Path $env:USERPROFILE 'aidjobs-backups\weekly\aidjobs-aws-*.dump') |
            Sort-Object LastWriteTime -Descending |
            Select-Object -First 1 -ExpandProperty FullName
    )[0]
}
if (-not $Dump -or -not (Test-Path -LiteralPath $Dump)) {
    throw "dump not found: $Dump"
}

if (-not (Get-Command Get-Secret -ErrorAction SilentlyContinue)) {
    throw 'Get-Secret is not available (README, Secrets on this machine).'
}
$env:PGPASSWORD = Get-Secret -Name AIDJOBS_LOCAL_PG_SUPERUSER_PASSWORD -AsPlainText

$plain = Join-Path $env:TEMP ("aidjobs-restore-" + [guid]::NewGuid().ToString('n') + '.sql')
$clean = $plain -replace '\.sql$', '-clean.sql'
try {
    Write-Host "dump=$Dump"
    & "$PgBin\pg_restore.exe" -f $plain $Dump
    if ($LASTEXITCODE -notin 0, 1) { throw "pg_restore -f failed: $LASTEXITCODE" }

    # Lightsail/RDS dumps include ALTER COLUMN ... SET (pg_attver=...); vanilla PG 17 rejects them.
    Get-Content -LiteralPath $plain | Where-Object { $_ -notmatch 'SET \(pg_attver=' } |
        Set-Content -LiteralPath $clean -Encoding utf8

    & "$PgBin\dropdb.exe" -U postgres --if-exists $Database 2>$null
    $sw = [Diagnostics.Stopwatch]::StartNew()
    & "$PgBin\createdb.exe" -U postgres $Database
    if ($LASTEXITCODE -ne 0) { throw 'createdb failed' }
    & "$PgBin\psql.exe" -U postgres -d $Database -v ON_ERROR_STOP=0 -f $clean | Out-Null
    $sw.Stop()

    $counts = & "$PgBin\psql.exe" -U postgres -d $Database -t -A -c `
        "select (select count(*) from public.jobs)::text || ' jobs, ' || (select count(*) from public.sources)::text || ' sources'"
    $personal = & "$PgBin\psql.exe" -U postgres -d $Database -t -A -c `
        "select count(*) from information_schema.tables where table_schema='public' and table_name in ('users','payments','find_earn_submissions','findearn_submissions')"
    Write-Host "elapsed_sec=$([int]$sw.Elapsed.TotalSeconds)"
    Write-Host "counts=$counts"
    Write-Host "personal_tables_present=$personal"
    if (-not $KeepDb) {
        & "$PgBin\dropdb.exe" -U postgres $Database
        Write-Host "dropped $Database"
    } else {
        Write-Host "kept database $Database"
    }
} finally {
    Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue
    Remove-Item $plain, $clean -ErrorAction SilentlyContinue
}
exit 0
