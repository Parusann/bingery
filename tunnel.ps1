<#
.SYNOPSIS
  Connect the Fly.io taste guide to this PC's Ollama chat model.
  Start with .\tunnel.ps1, inspect with -Status, and stop with -Stop.
#>
[CmdletBinding(DefaultParameterSetName='Up')]
param(
  [Parameter(ParameterSetName='Stop')] [switch] $Stop,
  [Parameter(ParameterSetName='Status')] [switch] $Status,
  [Parameter(ParameterSetName='Status')] [switch] $PassThru
)

$ErrorActionPreference = 'Stop'
$App = 'bingery'
$CloudflaredExe = Join-Path $HOME '.cloudflared\cloudflared.exe'
$FlyctlExe = Join-Path $HOME '.fly\bin\flyctl.exe'
$RelayScript = Join-Path $PSScriptRoot 'bingery_ollama_relay.py'
$RelayUrl = 'http://127.0.0.1:11435'
$StateDir = Join-Path $env:LOCALAPPDATA 'Bingery\tunnel'
$StatePath = Join-Path $StateDir 'state.json'
$Log = Join-Path $StateDir 'cloudflared.log'

function Get-TunnelState {
  if (Test-Path -LiteralPath $StatePath) {
    Get-Content -LiteralPath $StatePath -Raw | ConvertFrom-Json
  }
}

function Save-TunnelState($State) {
  $tempPath = $StatePath + '.new'
  $State | ConvertTo-Json | Set-Content -LiteralPath $tempPath -Encoding UTF8
  if (Test-Path -LiteralPath $StatePath) {
    [IO.File]::Replace($tempPath, $StatePath, ($StatePath + '.old'))
  } else {
    [IO.File]::Move($tempPath, $StatePath)
  }
}

function Get-ProcessRecord($Process) {
  @{ Id = $Process.Id; Name = $Process.ProcessName; Started = $Process.StartTime.ToUniversalTime().Ticks.ToString() }
}

function Get-OwnedProcess($Record) {
  if (!$Record) { return }
  $p = Get-Process -Id $Record.Id -ErrorAction SilentlyContinue
  if ($p -and $p.ProcessName -eq $Record.Name -and $p.StartTime.ToUniversalTime().Ticks.ToString() -eq $Record.Started) { $p }
}

function Stop-OwnedProcesses($State) {
  foreach ($record in @($State.Edge, $State.Relay)) {
    $p = Get-OwnedProcess $record
    if ($p) {
      $p.Kill()
      [void]$p.WaitForExit(5000)
    }
  }
}

function Test-Ollama {
  try {
    return (Invoke-WebRequest -Uri 'http://127.0.0.1:11434/api/tags' -TimeoutSec 2 -UseBasicParsing).StatusCode -eq 200
  } catch { return $false }
}

function Test-AuthenticationGate([string]$Url) {
  try {
    $null = Invoke-WebRequest "$Url/api/chat" -Method Post -Body '{}' -ContentType 'application/json' -MaximumRedirection 0 -TimeoutSec 4 -UseBasicParsing
  } catch {
    return [int]$_.Exception.Response.StatusCode -eq 401
  }
  return $false
}

if ($Status) {
  $state = Get-TunnelState
  $edge = Get-OwnedProcess $state.Edge
  $relay = Get-OwnedProcess $state.Relay
  $view = [pscustomobject]@{
    Running = [bool]($edge -and $relay -and $state.Ready)
    HasProcesses = [bool]($edge -or $relay)
    Pid = $edge.Id
    Url = $state.Url
    OllamaUp = Test-Ollama
  }
  if ($PassThru) { return $view }
  $view | Format-List
  return
}

$mutex = New-Object Threading.Mutex($false, 'Local\BingeryTasteGuideTunnel')
$hasLock = $false
try {
  try { $hasLock = $mutex.WaitOne(0) } catch [Threading.AbandonedMutexException] { $hasLock = $true }
  if (!$hasLock) { throw 'Another Bingery tunnel operation is in progress.' }
  $state = Get-TunnelState
  if ($Stop) {
    Stop-OwnedProcesses $state
    if (Test-Path -LiteralPath $StatePath) { Remove-Item -LiteralPath $StatePath }
    Write-Host 'Bingery tunnel stopped.'
    return
  }
  if ($state.Ready -and (Get-OwnedProcess $state.Edge) -and (Get-OwnedProcess $state.Relay) -and (Test-AuthenticationGate $state.Url)) {
    Write-Host 'Bingery tunnel is already running.'
    return
  }
  if (!(Test-Ollama)) { throw 'Start Ollama before starting the Bingery tunnel.' }
  foreach ($file in @($CloudflaredExe, $FlyctlExe, $RelayScript)) {
    if (!(Test-Path -LiteralPath $file -PathType Leaf)) { throw "Missing required file: $file" }
  }
  $pythonExe = (& python -c 'import sys;print(sys.executable)').Trim()
  if ($LASTEXITCODE -ne 0 -or !(Test-Path -LiteralPath $pythonExe -PathType Leaf)) { throw 'Python 3 is required.' }
  $model = & $FlyctlExe ssh console --app $App -C 'printenv OLLAMA_MODEL'
  if ($LASTEXITCODE -ne 0 -or @($model).Count -ne 1 -or $model.Trim() -notmatch '^[\w./:-]+$') {
    throw 'Could not read the configured Ollama model from Fly.'
  }
  [void][IO.Directory]::CreateDirectory($StateDir)
  Stop-OwnedProcesses $state
  $state = @{ Edge = $null; Relay = $null; Url = $null; Ready = $false }
  Save-TunnelState $state
  if (Get-NetTCPConnection -LocalPort 11435 -State Listen -ErrorAction SilentlyContinue) {
    throw 'Port 11435 is occupied. The process using it was left running.'
  }
  $bytes = New-Object byte[] 32
  $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
  try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
  $bearer = [BitConverter]::ToString($bytes).Replace('-', '')
  $start = New-Object Diagnostics.ProcessStartInfo
  $start.FileName = $pythonExe
  $start.Arguments = '-u "' + $RelayScript + '"'
  $start.UseShellExecute = $false
  $start.CreateNoWindow = $true
  $start.WindowStyle = 'Hidden'
  $start.EnvironmentVariables['BINGERY_RELAY_TOKEN'] = $bearer
  $start.EnvironmentVariables['OLLAMA_MODEL'] = $model.Trim()
  $relay = [Diagnostics.Process]::Start($start)
  $edge = $null
  try {
    $state.Relay = Get-ProcessRecord $relay
    Save-TunnelState $state
    for ($i = 0; $i -lt 15 -and !$relay.HasExited; $i++) {
      if (Test-AuthenticationGate $RelayUrl) { break }
      Start-Sleep -Milliseconds 300
    }
    if ($relay.HasExited -or !(Test-AuthenticationGate $RelayUrl)) { throw 'Authenticated chat relay did not start.' }
    $edge = Start-Process -FilePath $CloudflaredExe -ArgumentList @('tunnel','--url',$RelayUrl) -WindowStyle Hidden -RedirectStandardError $Log -PassThru
    $state.Edge = Get-ProcessRecord $edge
    Save-TunnelState $state
    for ($i = 0; $i -lt 60 -and !$edge.HasExited; $i++) {
      $match = Select-String -LiteralPath $Log -Pattern 'https://[\w-]+\.trycloudflare\.com' -ErrorAction SilentlyContinue | Select-Object -First 1
      if ($match) { $state.Url = $match.Matches[0].Value }
      if ($state.Url -and (Test-AuthenticationGate $state.Url)) { break }
      Start-Sleep -Seconds 1
    }
    if ($edge.HasExited -or !$state.Url -or !(Test-AuthenticationGate $state.Url)) { throw "Public chat relay is unavailable. Check $Log." }
    $headers = @{ Authorization = "Bearer $bearer" } | ConvertTo-Json -Compress
    $settings = "OLLAMA_BASE_URL=$($state.Url)" + [Environment]::NewLine + "OLLAMA_EXTRA_HEADERS='$headers'"
    Write-Host 'Connecting the production guide to the authenticated chat relay...'
    # Fly reads secrets from stdin. Keep validation errors and credentials out of logs.
    # Windows PowerShell 5 treats Fly's normal stderr progress as an exception
    # when redirected under ErrorActionPreference=Stop. Use the CLI exit code.
    $previousPreference = $ErrorActionPreference
    try {
      $ErrorActionPreference = 'Continue'
      $settings | & $FlyctlExe secrets import --app $App *> $null
    } finally {
      $ErrorActionPreference = $previousPreference
    }
    if ($LASTEXITCODE -ne 0) { throw 'Fly could not apply the chat connection settings.' }
    $state.Ready = $true
    Save-TunnelState $state
    Write-Host 'Bingery taste guide connected.'
  } catch {
    if ($edge -and !$edge.HasExited) { $edge.Kill() }
    if (!$relay.HasExited) { $relay.Kill() }
    throw
  }
} finally {
  if ($hasLock) { $mutex.ReleaseMutex() }
  $mutex.Dispose()
}
