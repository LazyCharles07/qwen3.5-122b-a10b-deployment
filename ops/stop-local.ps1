$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path $PSScriptRoot -Parent
& 'C:\Program Files\Tailscale\tailscale.exe' funnel --https=443 off
Disable-ScheduledTask -TaskName 'QwenLocalGateway' | Out-Null
Stop-ScheduledTask -TaskName 'QwenLocalGateway'
$roles = [ordered]@{
    'supervisor.pid' = Join-Path $PSScriptRoot 'supervise.py'
    'tunnel.pid' = Join-Path $PSScriptRoot 'tunnel.py'
    'caddy.pid' = Join-Path $projectRoot 'Caddyfile'
}
foreach ($item in $roles.GetEnumerator()) {
    $pidFile = Join-Path $PSScriptRoot ('private\' + $item.Key)
    if (-not (Test-Path -LiteralPath $pidFile)) { continue }
    $managedPid = [int](Get-Content -LiteralPath $pidFile -Raw).Trim()
    if ($managedPid -le 0) { throw 'Invalid PID file' }
    $process = Get-CimInstance Win32_Process -Filter "ProcessId = $managedPid"
    if ($null -eq $process) { continue }
    if (-not $process.CommandLine -or
        $process.CommandLine.IndexOf($item.Value, [System.StringComparison]::OrdinalIgnoreCase) -lt 0) {
        throw "Refusing to stop an unrelated process: $managedPid"
    }
    Stop-Process -Id $managedPid -ErrorAction Stop
}
Get-ScheduledTask -TaskName 'QwenLocalGateway' | Select-Object TaskName, State
Write-Output 'Local project stopped. Shut down the AutoDL instance separately in its console.'
