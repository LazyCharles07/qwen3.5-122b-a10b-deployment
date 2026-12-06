param([Parameter(Mandatory=$true)][string]$FunnelHost)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path $PSScriptRoot -Parent
$python = (Get-Command python.exe -ErrorAction Stop).Source
$privatePath = Join-Path $PSScriptRoot 'private'
New-Item -ItemType Directory -Path $privatePath -Force | Out-Null
$identity = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
& icacls.exe $privatePath /inheritance:r /grant:r "$($identity):(OI)(CI)F" 'SYSTEM:(OI)(CI)F' | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'Could not restrict private directory ACL; credentials were not initialized.' }
& $python (Join-Path $PSScriptRoot 'init-local.py') --host $FunnelHost
if ($LASTEXITCODE -ne 0) { throw 'Local initialization failed' }
$sshFile = Join-Path $projectRoot 'ssh.txt'
if (Test-Path -LiteralPath $sshFile) {
    & icacls.exe $sshFile /inheritance:r /grant:r "$($identity):F" 'SYSTEM:F' | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Could not restrict ssh.txt ACL' }
}
Write-Output 'Local configuration ready. Private values were not printed.'
