$ErrorActionPreference = 'Stop'
$taskRoot = Split-Path $PSScriptRoot -Parent
$identity = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$pythonw = (Join-Path (Split-Path (Get-Command python.exe -ErrorAction Stop).Source -Parent) 'pythonw.exe')
if (-not (Test-Path -LiteralPath $pythonw)) { throw 'pythonw.exe is missing' }
$name = 'QwenLocalGateway'
$script = Join-Path $PSScriptRoot 'supervise.py'
$legacyScript = Join-Path $PSScriptRoot 'supervise-local.ps1'
$existing = Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue
if ($existing -and -not (($existing.Actions.Arguments -join ' ').Contains($script)) -and -not (($existing.Actions.Arguments -join ' ').Contains($legacyScript))) {
    throw 'A different task already uses QwenLocalGateway; refusing to overwrite'
}
$action = New-ScheduledTaskAction -Execute $pythonw -Argument ('"'+$script+'"') -WorkingDirectory $taskRoot
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $identity
$recovery = New-ScheduledTaskTrigger -Once -At ((Get-Date).AddMinutes(1)) -RepetitionInterval (New-TimeSpan -Minutes 1)
$principal = New-ScheduledTaskPrincipal -UserId $identity -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -MultipleInstances IgnoreNew
if ($existing) {
    $backup = Join-Path $PSScriptRoot ('private\task-before-consoleless-'+(Get-Date -Format 'yyyyMMdd-HHmmss')+'.xml')
    Export-ScheduledTask -TaskName $name | Set-Content -Encoding UTF8 -LiteralPath $backup
}
Register-ScheduledTask -TaskName $name -Action $action -Trigger @($trigger,$recovery) -Principal $principal -Settings $settings -Description 'Console-free Qwen SSH and Caddy supervisor. Runs after Charles signs in; retried every minute if stopped.' -Force | Out-Null
Start-ScheduledTask -TaskName $name
Get-ScheduledTask -TaskName $name | Select-Object TaskName,State
