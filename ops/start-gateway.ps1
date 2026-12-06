param([switch]$ValidateOnly)
$ErrorActionPreference = 'Stop'
$taskRoot = Split-Path $PSScriptRoot -Parent
$python = (Get-Command python.exe -ErrorAction Stop).Source
& $python (Join-Path $PSScriptRoot 'gateway_auth.py')
if ($LASTEXITCODE -ne 0) { throw 'Cannot render private authentication map' }
$limitsFile = Join-Path $PSScriptRoot 'gateway-profile.json'
$rpm = 6
if (Test-Path -LiteralPath $limitsFile) { $rpm = (Get-Content -LiteralPath $limitsFile -Raw | ConvertFrom-Json).requests_per_minute }
$parsedRpm = 0
if (-not [int]::TryParse([string]$rpm,[ref]$parsedRpm) -or $parsedRpm -lt 1 -or $parsedRpm -gt 120) { throw 'Invalid authenticated request rate' }
$env:CLIENT_REQUESTS_PER_MINUTE = [string]$parsedRpm
$env:CADDY_STORAGE_ROOT = (Join-Path $PSScriptRoot 'private\caddy-data').Replace('\','/')
$hostFile = Join-Path $PSScriptRoot 'funnel-host.txt'
if (Test-Path -LiteralPath $hostFile) {
    $env:FUNNEL_HOST = (Get-Content -LiteralPath $hostFile -Raw).Trim()
} else { $env:FUNNEL_HOST = 'gateway.invalid' }
if ($env:FUNNEL_HOST -notmatch '^[a-zA-Z0-9.-]+$') { throw 'Invalid Funnel hostname' }
$secrets = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'private\gateway-secrets.json') -Raw | ConvertFrom-Json
foreach ($name in @('CLOUD_API_KEY','CLIENT_API_KEY')) {
    $value = $secrets.$name
    if ($value -notmatch '^sk-(cloud|client)-[a-f0-9]{64}$') { throw "Missing or invalid $name" }
    [Environment]::SetEnvironmentVariable($name, $value, 'Process')
}
if ($env:CLOUD_API_KEY -eq $env:CLIENT_API_KEY) { throw 'Public and internal keys must differ' }
$caddy = Join-Path $taskRoot 'bin\caddy-ratelimit.exe'
$config = Join-Path $taskRoot 'Caddyfile'
& $caddy validate --config $config --adapter caddyfile
if ($LASTEXITCODE -ne 0) { throw 'Caddy configuration validation failed' }
if ($ValidateOnly) { exit 0 }
# Foreground process is intentionally supervised by the launcher or Task Scheduler.
& $caddy run --config $config --adapter caddyfile
exit $LASTEXITCODE
