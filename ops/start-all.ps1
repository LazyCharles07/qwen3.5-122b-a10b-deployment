$ErrorActionPreference = 'Stop'
$python = (Get-Command python.exe -ErrorAction Stop).Source
$ts = 'C:\Program Files\Tailscale\tailscale.exe'
Enable-ScheduledTask -TaskName 'QwenLocalGateway' | Out-Null
$task = Get-ScheduledTask -TaskName 'QwenLocalGateway'
if ($task.State.ToString() -ne 'Running') { Start-ScheduledTask -TaskName 'QwenLocalGateway' }
Write-Output 'The existing AutoDL instance must already be powered on.'
& $python (Join-Path $PSScriptRoot 'remote.py') (Join-Path $PSScriptRoot 'start-cloud.sh') --timeout 240
if ($LASTEXITCODE -ne 0) { throw 'Cloud startup failed; Funnel was not enabled by this script.' }
& $python (Join-Path $PSScriptRoot 'remote.py') (Join-Path $PSScriptRoot 'wait-cloud-ready.sh') --timeout 240
if ($LASTEXITCODE -ne 0) { throw 'Model readiness check failed; Funnel was not enabled by this script.' }
& $ts funnel --bg --https=443 https+insecure://127.0.0.1:8443
if ($LASTEXITCODE -ne 0) { throw 'Funnel startup failed' }
& $ts funnel status
Write-Output ('Cloud ready. Friend credentials: ' + (Join-Path $PSScriptRoot 'private\friend-1-access.txt'))
