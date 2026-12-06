param([string]$Label='current-network')
$ErrorActionPreference = 'Stop'
$taskRoot = Split-Path $PSScriptRoot -Parent
$python = (Get-Command python.exe -ErrorAction Stop).Source
$ts = 'C:\Program Files\Tailscale\tailscale.exe'
if ($Label -notmatch '^[A-Za-z0-9_-]+$') { throw 'Invalid report label' }
$requestedLabel = $Label
$adapters = @(Get-NetAdapter | Where-Object Status -EQ Up | Select-Object Name,InterfaceDescription)
$metaUp = @($adapters | Where-Object { $_.Name -eq 'Meta' -or $_.InterfaceDescription -match 'Meta Tunnel' }).Count -gt 0
if ($Label -like '*no-tun*' -and $metaUp) { $Label += '-tun-detected' }
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$transcript = Join-Path $PSScriptRoot "logs\network-$Label-$stamp.txt"
Start-Transcript -LiteralPath $transcript -Force | Out-Null
Write-Output "NETWORK TEST: $Label"
Write-Output 'No API key will be printed. Keep this window open until RESULT is shown.'
if ($requestedLabel -ne $Label) { Write-Output 'WARNING: Clash Meta adapter is UP. Connectivity can be tested, but this run does not verify TUN is disabled.' }
function Invoke-NativeCaptured([string]$FilePath,[string]$Arguments) {
    $info = New-Object System.Diagnostics.ProcessStartInfo
    $info.FileName = $FilePath
    $info.Arguments = $Arguments
    $info.UseShellExecute = $false
    $info.CreateNoWindow = $true
    $info.RedirectStandardOutput = $true
    $info.RedirectStandardError = $true
    $info.StandardOutputEncoding = [System.Text.UTF8Encoding]::new($false)
    $info.StandardErrorEncoding = [System.Text.UTF8Encoding]::new($false)
    $process = New-Object System.Diagnostics.Process
    $process.StartInfo = $info
    try {
        [void]$process.Start()
        $output = $process.StandardOutput.ReadToEndAsync()
        $errors = $process.StandardError.ReadToEndAsync()
        $process.WaitForExit()
        return [pscustomobject]@{ExitCode=$process.ExitCode;Stdout=$output.Result;Stderr=$errors.Result}
    } finally { $process.Dispose() }
}
$state = & $ts status --json | ConvertFrom-Json
$hostName = $state.Self.DNSName.TrimEnd('.')
$report = [ordered]@{
    time = (Get-Date).ToString('o')
    label = $Label
    requestedLabel = $requestedLabel
    clashMetaAdapterUp = $metaUp
    tailscaleState = $state.BackendState
    hostname = $hostName
    adapters = $adapters
    listeners = @(Get-NetTCPConnection -State Listen | Where-Object LocalPort -In 6007,8443 | Select-Object LocalAddress,LocalPort)
    supervisor = (Get-ScheduledTask -TaskName QwenDormGateway).State.ToString()
}
$report | ConvertTo-Json -Depth 5
$report | ConvertTo-Json -Depth 5 | Set-Content -Encoding UTF8 -LiteralPath (Join-Path $PSScriptRoot "logs\network-$Label.json")
$report | ConvertTo-Json -Depth 5 | Set-Content -Encoding UTF8 -LiteralPath (Join-Path $PSScriptRoot "logs\network-$Label-$stamp.json")
$netcheck = Invoke-NativeCaptured $ts 'netcheck'
@($netcheck.Stdout,$netcheck.Stderr) | Where-Object { $_ } | Tee-Object -FilePath (Join-Path $PSScriptRoot "logs\netcheck-$Label.txt")
& $ts funnel status
Write-Output 'Waiting 45 seconds for SSH and Funnel to recover after the network change...'
Start-Sleep -Seconds 45
$passed = $false
for ($attempt = 1; $attempt -le 3; $attempt++) {
    Write-Output "PUBLIC API TEST attempt $attempt / 3"
    $test = Invoke-NativeCaptured $python ('-u "'+(Join-Path $PSScriptRoot 'test-public.py')+'"')
    if ($test.Stdout) { Write-Output $test.Stdout }
    if ($test.Stderr) { Write-Output $test.Stderr }
    if ($test.ExitCode -eq 0) { $passed = $true; break }
    if ($attempt -lt 3) {
        Write-Output 'Retrying in 65 seconds (also respects gateway rate limit)...'
        1..13 | ForEach-Object { Start-Sleep -Seconds 5 }
    }
}
$report['publicApiPassed'] = $passed
$report['finished'] = (Get-Date).ToString('o')
$report | ConvertTo-Json -Depth 5 | Set-Content -Encoding UTF8 -LiteralPath (Join-Path $PSScriptRoot "logs\network-$Label.json")
$report | ConvertTo-Json -Depth 5 | Set-Content -Encoding UTF8 -LiteralPath (Join-Path $PSScriptRoot "logs\network-$Label-$stamp.json")
if ($passed) { Write-Output 'RESULT: PASS - public no-key=401, valid-key=200, chat answer=56' }
else { Write-Output 'RESULT: FAIL - retain this report for diagnosis; no configuration was changed' }
Write-Output "REPORT FILE: $transcript"
Stop-Transcript | Out-Null
if (-not $passed) { exit 1 }
