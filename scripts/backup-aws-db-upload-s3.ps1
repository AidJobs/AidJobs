<#
.SYNOPSIS
Uploads one weekly dump file to the AidJobs backup S3 bucket (put-only). Prints nothing secret.

.DESCRIPTION
Reads AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY from the SecretStore vault (and the optional
region AIDJOBS_BACKUP_S3_REGION; default ap-southeast-1). Uses a native SigV4 PUT — no AWS CLI.
Called by backup-aws-db.ps1 when AIDJOBS_BACKUP_S3_BUCKET is in the vault. Object key is the
file name under the bucket root (for example aidjobs-aws-20261215.dump).

.EXAMPLE
& .\scripts\backup-aws-db-upload-s3.ps1 -File C:\Users\DELL\aidjobs-backups\weekly\aidjobs-aws-20261215.dump -Bucket aidjobs-db-backups
#>
param(
    [Parameter(Mandatory)][string]$File,
    [Parameter(Mandatory)][string]$Bucket,
    [string]$Region = ''
)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\lib\AidJobsBackupCommon.ps1"

if (-not (Test-Path -LiteralPath $File)) { throw "dump file not found: $File" }
$item = Get-Item -LiteralPath $File
if ($item.Length -lt 1) { throw "dump file is empty: $File" }

$keyName = $item.Name
if ($keyName -notmatch '^aidjobs-aws-.+\.dump$') {
    throw "refusing to upload unexpected file name: $keyName"
}

if (-not $Region) {
    $Region = Get-AidJobsVaultSecret -Name 'AIDJOBS_BACKUP_S3_REGION' -Optional
    if (-not $Region) { $Region = 'ap-southeast-1' }
}

$accessKey = $null
$secretKey = $null
try {
    $accessKey = Get-AidJobsVaultSecret -Name 'AWS_ACCESS_KEY_ID'
    $secretKey = Get-AidJobsVaultSecret -Name 'AWS_SECRET_ACCESS_KEY'

    function Get-AidJobsHmacSha256Bytes {
        param([byte[]]$KeyBytes, [byte[]]$DataBytes)
        $hmac = [System.Security.Cryptography.HMACSHA256]::new($KeyBytes)
        try { return $hmac.ComputeHash($DataBytes) }
        finally { $hmac.Dispose() }
    }

    function Get-AidJobsSha256HexFile {
        param([string]$Path)
        $sha = [System.Security.Cryptography.SHA256]::Create()
        try {
            $stream = [System.IO.File]::OpenRead($Path)
            try {
                $hash = $sha.ComputeHash($stream)
            } finally { $stream.Dispose() }
            return ([System.BitConverter]::ToString($hash) -replace '-', '').ToLowerInvariant()
        } finally { $sha.Dispose() }
    }

    function Get-AidJobsSha256HexString {
        param([string]$Text)
        $sha = [System.Security.Cryptography.SHA256]::Create()
        try {
            $bytes = [System.Text.Encoding]::UTF8.GetBytes($Text)
            $hash = $sha.ComputeHash($bytes)
            return ([System.BitConverter]::ToString($hash) -replace '-', '').ToLowerInvariant()
        } finally { $sha.Dispose() }
    }

    $payloadHash = Get-AidJobsSha256HexFile -Path $item.FullName
    $amzDate = (Get-Date).ToUniversalTime().ToString('yyyyMMddTHHmmssZ')
    $dateStamp = $amzDate.Substring(0, 8)
    $service = 's3'
    $hostHeader = "$Bucket.s3.$Region.amazonaws.com"
    $canonicalUri = '/' + [uri]::EscapeDataString($keyName).Replace('%2F', '/')
    $canonicalHeaders = "host:$hostHeader`nx-amz-content-sha256:$payloadHash`nx-amz-date:$amzDate`n"
    $signedHeaders = 'host;x-amz-content-sha256;x-amz-date'
    $canonicalRequest = "PUT`n$canonicalUri`n`n$canonicalHeaders`n$signedHeaders`n$payloadHash"
    $credentialScope = "$dateStamp/$Region/$service/aws4_request"
    $stringToSign = "AWS4-HMAC-SHA256`n$amzDate`n$credentialScope`n$(Get-AidJobsSha256HexString $canonicalRequest)"

    $kDate = Get-AidJobsHmacSha256Bytes -KeyBytes ([Text.Encoding]::UTF8.GetBytes("AWS4$secretKey")) -DataBytes ([Text.Encoding]::UTF8.GetBytes($dateStamp))
    $kRegion = Get-AidJobsHmacSha256Bytes -KeyBytes $kDate -DataBytes ([Text.Encoding]::UTF8.GetBytes($Region))
    $kService = Get-AidJobsHmacSha256Bytes -KeyBytes $kRegion -DataBytes ([Text.Encoding]::UTF8.GetBytes($service))
    $kSigning = Get-AidJobsHmacSha256Bytes -KeyBytes $kService -DataBytes ([Text.Encoding]::UTF8.GetBytes('aws4_request'))
    $signature = ([System.BitConverter]::ToString(
        (Get-AidJobsHmacSha256Bytes -KeyBytes $kSigning -DataBytes ([Text.Encoding]::UTF8.GetBytes($stringToSign)))
    ) -replace '-', '').ToLowerInvariant()

    $authorization = "AWS4-HMAC-SHA256 Credential=$accessKey/$credentialScope, SignedHeaders=$signedHeaders, Signature=$signature"
    $uri = "https://$hostHeader$canonicalUri"

    # Windows PowerShell 5.1: HttpWebRequest (no System.Net.Http assembly load required).
    $request = [System.Net.HttpWebRequest]::Create($uri)
    $request.Method = 'PUT'
    $request.Timeout = 30 * 60 * 1000
    $request.ReadWriteTimeout = 30 * 60 * 1000
    $request.AllowWriteStreamBuffering = $false
    $request.ContentType = 'application/octet-stream'
    $request.ContentLength = $item.Length
    $request.Headers.Add('Authorization', $authorization)
    $request.Headers.Add('x-amz-content-sha256', $payloadHash)
    $request.Headers.Add('x-amz-date', $amzDate)

    $fileStream = [System.IO.File]::OpenRead($item.FullName)
    try {
        $requestStream = $request.GetRequestStream()
        try {
            $fileStream.CopyTo($requestStream)
        } finally {
            $requestStream.Dispose()
        }
        try {
            $response = $request.GetResponse()
        } catch [System.Net.WebException] {
            $webEx = $_.Exception
            $code = if ($webEx.Response) { [int]$webEx.Response.StatusCode } else { 0 }
            if ($webEx.Response) { $webEx.Response.Dispose() }
            throw "S3 PutObject returned HTTP $code"
        }
        try {
            $code = [int]$response.StatusCode
            if ($code -lt 200 -or $code -ge 300) {
                throw "S3 PutObject returned HTTP $code"
            }
        } finally {
            $response.Dispose()
        }
    } finally {
        $fileStream.Dispose()
    }

    Write-Host "OK s3://$Bucket/$keyName ($($item.Length) bytes)"
    # Do not call exit here: when invoked with & from backup-aws-db.ps1, exit would
    # terminate the parent before it prunes old local dumps.
} finally {
    $accessKey = $null
    $secretKey = $null
}
