<#
  PC Pocket installer for Windows 11.

  Run it in PowerShell as Administrator:
      powershell -ExecutionPolicy Bypass -File .\install.ps1

  It makes the venv, installs the requirements, makes a token, adds firewall
  rules for Tailscale (100.64.0.0/10) and for the private home network, and adds
  a hidden task that starts at login. Then it starts the agent and checks
  http://127.0.0.1:<port>/api/ping and http://<lan-ip>:<port>/api/ping. If a
  check fails it prints the log tail and stops.

  -Mode tailscale  reachable from Tailscale only
  -Mode lan        reachable from the home Wi-Fi only
  -Mode both       both of them (default)
#>
[CmdletBinding()]
param(
    [int]$Port = 8765,
    [ValidateSet("tailscale", "lan", "both")]
    [string]$Mode = "both"
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

# --- admin check (the firewall rules need it) --------------------------------
$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = New-Object Security.Principal.WindowsPrincipal($identity)
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Write-Host "Please run PowerShell as Administrator, then run this script again." -ForegroundColor Yellow
    exit 1
}

function Test-TailscaleAddress([string]$Address) {
    try {
        $bytes = [System.Net.IPAddress]::Parse($Address).GetAddressBytes()
    } catch {
        return $false
    }
    # 100.64.0.0/10 means the first byte is 100 and the second is 64..127.
    return ($bytes[0] -eq 100 -and $bytes[1] -ge 64 -and $bytes[1] -le 127)
}

function Get-LanAddress {
    $route = Get-NetRoute -DestinationPrefix "0.0.0.0/0" -ErrorAction SilentlyContinue |
        Sort-Object RouteMetric | Select-Object -First 1
    if (-not $route) { return "" }
    $address = Get-NetIPAddress -InterfaceIndex $route.InterfaceIndex -AddressFamily IPv4 `
        -ErrorAction SilentlyContinue |
        Where-Object { $_.IPAddress -notlike "169.254.*" } |
        Select-Object -First 1
    if ($address) { return $address.IPAddress }
    return ""
}

$tailscaleIp = (Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
    Where-Object { Test-TailscaleAddress $_.IPAddress } |
    Select-Object -First 1).IPAddress
$lanIp = Get-LanAddress

if ($Mode -ne "lan" -and -not $tailscaleIp) {
    Write-Host "Tailscale address not found. Install Tailscale and sign in for the Tailscale mode." -ForegroundColor Yellow
    if ($Mode -eq "tailscale") { $Mode = "both" }
}
if (-not $lanIp) {
    Write-Host "LAN address not found. Is the PC on Wi-Fi or Ethernet?" -ForegroundColor Yellow
}

# --- virtual environment -----------------------------------------------------
Write-Host "==> Making the virtual environment"
if (-not (Test-Path ".venv\Scripts\python.exe")) {
    & py -3 -m venv .venv
    if ($LASTEXITCODE -ne 0) {
        throw "Could not make .venv. Install Python 3.11+ from python.org and tick 'Add python.exe to PATH'."
    }
}
$venvPython = Join-Path $Root ".venv\Scripts\python.exe"
$venvPythonW = Join-Path $Root ".venv\Scripts\pythonw.exe"

Write-Host "==> Installing Python packages"
& $venvPython -m pip install --upgrade pip --quiet
& $venvPython -m pip install -r (Join-Path $Root "requirements.txt") --quiet
if ($LASTEXITCODE -ne 0) { throw "pip install failed." }

# --- token -------------------------------------------------------------------
$dataDir = Join-Path $Root "data"
New-Item -ItemType Directory -Force -Path $dataDir | Out-Null
$tokenFile = Join-Path $dataDir "token.txt"
$token = ""
if (Test-Path $tokenFile) {
    $token = (Get-Content $tokenFile -Raw).Trim()
}
if (-not $token) {
    $bytes = New-Object byte[] 24
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    $rng.GetBytes($bytes)
    $token = [Convert]::ToBase64String($bytes).Replace("+", "-").Replace("/", "_").TrimEnd("=")
    Set-Content -Path $tokenFile -Value $token -Encoding ascii -NoNewline
    Write-Host "==> New token made in data\token.txt"
}

# --- bind mode and port for the agent ---------------------------------------
$configFile = Join-Path $dataDir "config.json"
@{ bind = $Mode; port = $Port } | ConvertTo-Json | Set-Content -Path $configFile -Encoding utf8

# --- firewall rules ----------------------------------------------------------
Write-Host "==> Adding the firewall rules"
Get-NetFirewallRule -DisplayName "PC Pocket Tailscale ($Port)" -ErrorAction SilentlyContinue |
    Remove-NetFirewallRule
Get-NetFirewallRule -DisplayName "PC Pocket LAN ($Port)" -ErrorAction SilentlyContinue |
    Remove-NetFirewallRule

# Tailscale range only.
New-NetFirewallRule `
    -DisplayName "PC Pocket Tailscale ($Port)" `
    -Direction Inbound `
    -Action Allow `
    -Protocol TCP `
    -LocalPort $Port `
    -RemoteAddress "100.64.0.0/10" `
    -Program $venvPythonW `
    -Profile Any | Out-Null

# Home network only: private profile and the local subnet.
New-NetFirewallRule `
    -DisplayName "PC Pocket LAN ($Port)" `
    -Direction Inbound `
    -Action Allow `
    -Protocol TCP `
    -LocalPort $Port `
    -RemoteAddress LocalSubnet `
    -Program $venvPythonW `
    -Profile Private | Out-Null

# --- icons -------------------------------------------------------------------
# The PNG icons are not in the repository: draw them with Pillow.
Write-Host "==> Drawing the app icons"
& $venvPython -m agent.make_icons
if ($LASTEXITCODE -ne 0) { throw "Could not draw the app icons." }

# --- start at login, no window -----------------------------------------------
Write-Host "==> Adding the scheduled task"
$taskName = "PC Pocket"
$action = New-ScheduledTaskAction `
    -Execute $venvPythonW `
    -Argument ('"' + (Join-Path $Root "start_agent.pyw") + '"') `
    -WorkingDirectory $Root
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$taskSettings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -RestartCount 3 `
    -RestartInterval (New-TimeSpan -Minutes 1) `
    -ExecutionTimeLimit ([TimeSpan]::Zero)
$taskPrincipal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive
Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger `
    -Settings $taskSettings -Principal $taskPrincipal -Force | Out-Null

Write-Host "==> Starting PC Pocket"
Write-Host "    The task '$taskName' runs this command line:"
Write-Host "    `"$venvPythonW`" `"$(Join-Path $Root 'start_agent.pyw')`""
Write-Host "    Working directory: $Root"
Write-Host "    User: $env:USERDOMAIN\$env:USERNAME"
Start-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue

function Test-Ping([string]$Url) {
    try {
        $reply = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 3
        return ($reply.StatusCode -eq 200)
    } catch {
        return $false
    }
}

function Show-LogTail {
    $logFile = Join-Path $Root "logs\pc-pocket.log"
    if (Test-Path $logFile) {
        Write-Host "The last lines of logs\pc-pocket.log:" -ForegroundColor Yellow
        Get-Content $logFile -Tail 25 | ForEach-Object { Write-Host "    $_" }
    } else {
        Write-Host "There is no log file at logs\pc-pocket.log yet." -ForegroundColor Yellow
    }
}

$pingUrl = "http://127.0.0.1:$Port/api/ping"
$running = $false
for ($i = 0; $i -lt 10; $i++) {
    Start-Sleep -Milliseconds 500
    if (Test-Ping $pingUrl) { $running = $true; break }
}

if (-not $running) {
    Write-Host "The scheduled task did not start the agent. Starting it directly." -ForegroundColor Yellow
    Start-Process -FilePath $venvPythonW `
        -ArgumentList ('"' + (Join-Path $Root "start_agent.pyw") + '"') `
        -WorkingDirectory $Root
    for ($i = 0; $i -lt 10; $i++) {
        Start-Sleep -Milliseconds 500
        if (Test-Ping $pingUrl) { $running = $true; break }
    }
}

if (-not $running) {
    Write-Host "PC Pocket does not answer on 127.0.0.1:$Port." -ForegroundColor Red
    Write-Host "The task did not start it, or it stopped with an error." -ForegroundColor Red
    Show-LogTail
    throw "PC Pocket did not start. Fix the error above, then run this script again."
}
Write-Host "PC Pocket answers on 127.0.0.1:$Port." -ForegroundColor Green

# --- show the QR code --------------------------------------------------------
$lanUrl = ""
if ($lanIp) { $lanUrl = "http://${lanIp}:$Port/?token=$token" }
$tailscaleUrl = ""
if ($tailscaleIp) { $tailscaleUrl = "http://${tailscaleIp}:$Port/?token=$token" }

if ($lanIp) {
    Write-Host "==> Checking the LAN address"
    & $venvPython -m agent.selfcheck --host $lanIp --port $Port
    if ($LASTEXITCODE -ne 0) {
        Write-Host "The PC does not answer on ${lanIp}:$Port, so the phone cannot connect." -ForegroundColor Red
        Write-Host "Check that Windows sees this network as Private and that the rule 'PC Pocket LAN ($Port)' is on." -ForegroundColor Red
        Show-LogTail
        throw "The LAN self-check failed."
    }
}

if ($lanUrl) {
    Write-Host ""
    Write-Host "Scan this QR code with the phone camera (same Wi-Fi):" -ForegroundColor Green
    & $venvPython -c "import sys, qrcode; qr = qrcode.QRCode(border=1); qr.add_data(sys.argv[1]); qr.make(fit=True); qr.print_ascii(invert=True)" $lanUrl
}

Write-Host ""
Write-Host "PC Pocket is installed." -ForegroundColor Green
Write-Host "Mode:      $Mode"
if ($lanUrl) { Write-Host "Wi-Fi URL: $lanUrl" }
if ($tailscaleUrl) { Write-Host "Tailscale URL: $tailscaleUrl" }
Write-Host "Token:     $token"
Write-Host ""
Write-Host "The tray icon is in the notification area. Use 'Show QR code' or 'Copy address'."
Write-Host "Add the URL to your phone home screen for full screen."
Write-Host "To change the mode later, edit data\config.json and pick Restart in the tray menu,"
Write-Host "or run install.ps1 again with -Mode tailscale, -Mode lan or -Mode both."
