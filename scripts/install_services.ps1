# Installs the GUI, the worker and Caddy (HTTPS in front of the GUI) as Windows services (NSSM).
# They start when the PC boots, without logging in, and restart if they crash.
# Run in PowerShell AS ADMINISTRATOR from the repo root:
#     powershell -ExecutionPolicy Bypass -File scripts\install_services.ps1 -Domain <subdomain>.duckdns.org -Email you@mail.com
# Without -Domain Caddy is not installed (GUI only local, http://localhost:8080).
# Requirements: NSSM (winget install NSSM.NSSM), Caddy (winget install CaddyServer.Caddy, or caddy.exe
# in tools\), .venv created and at least one GUI user (tunnelless user add <name>).
# GUI and worker run with YOUR Windows account (the password is asked): Fluent and SpaceClaim
# need your profile, the Ansys license variables and your drives. Caddy runs as LocalSystem
# (it only needs the network and logs\; it keeps the certificates in %ProgramData%\caddy).
# Uninstall:  scripts\install_services.ps1 -Remove
param(
    [switch]$Remove,
    [string]$Domain = "",
    [string]$Email = "",
    [int]$Port = 8080
)
$ErrorActionPreference = "Stop"
$Root = (Resolve-Path "$PSScriptRoot\..").Path
$Exe = Join-Path $Root ".venv\Scripts\tunnelless.exe"
$Logs = Join-Path $Root "logs"
$Names = "tunnelless-worker", "tunnelless-gui", "tunnelless-caddy"

if (-not (Get-Command nssm -ErrorAction SilentlyContinue)) { throw "nssm not found. Install it: winget install NSSM.NSSM" }

function Remove-Svc($s) {
    $svc = Get-Service $s -ErrorAction SilentlyContinue
    if (-not $svc) { return }
    # nssm writes notices to stderr (e.g. "service not started" when it is already stopped). In
    # Windows PowerShell 5.1, with "Stop", any stderr line of a native command is a terminating
    # error even with 2>$null, and the script aborted here. Local to this function:
    $ErrorActionPreference = "Continue"
    if ($svc.Status -ne "Stopped") { nssm stop $s 2>$null | Out-Null }
    nssm remove $s confirm
}

function Set-Common($s) {
    nssm set $s AppDirectory $Root
    nssm set $s Start SERVICE_AUTO_START
    nssm set $s AppExit Default Restart
    nssm set $s AppRestartDelay 10000
    nssm set $s AppStdout (Join-Path $Logs "$s.log")
    nssm set $s AppStderr (Join-Path $Logs "$s.log")
    nssm set $s AppRotateFiles 1
    nssm set $s AppRotateBytes 10485760
    nssm set $s AppStopMethodConsole 15000   # Ctrl+C first: the worker aborts the run and kills Fluent
}

if ($Remove) {
    foreach ($s in $Names) { Remove-Svc $s }
    Get-NetFirewallRule -DisplayName "Tunnelless (Caddy*" -ErrorAction SilentlyContinue | Remove-NetFirewallRule
    exit 0
}
if (-not (Test-Path $Exe)) { throw "$Exe does not exist (create the environment: py -3.12 -m venv .venv; .venv\Scripts\pip install -e .)" }
$users = & $Exe user list
if ($users -match "no users|sin usuarios") { throw "Create a user first: .venv\Scripts\tunnelless user add <name>" }
New-Item -ItemType Directory -Force $Logs | Out-Null

$cred = Get-Credential -UserName "$env:USERDOMAIN\$env:USERNAME" -Message "Account the GUI and the worker will run with"
$pw = $cred.GetNetworkCredential().Password

$apps = [ordered]@{
    "tunnelless-worker" = @("worker", "--runs", "runs")
    "tunnelless-gui"    = @("gui", "--runs", "runs", "--host", "127.0.0.1", "--port", "$Port")
}
foreach ($s in $apps.Keys) {
    Remove-Svc $s
    nssm install $s $Exe @($apps[$s])
    nssm set $s DisplayName "Tunnelless ($($s.Split('-')[1]))"
    nssm set $s ObjectName $cred.UserName $pw
    Set-Common $s
    nssm start $s
}

Remove-Svc "tunnelless-caddy"
if ($Domain) {
    if (-not $Email) { throw "Missing -Email (Let's Encrypt uses it for expiry notices)" }
    $caddy = (Get-Command caddy -ErrorAction SilentlyContinue).Source
    if (-not $caddy) { $caddy = Join-Path $Root "tools\caddy.exe" }
    if (-not (Test-Path $caddy)) { throw "caddy not found. Install it: winget install CaddyServer.Caddy (or put caddy.exe in tools\)" }
    # winget leaves a symbolic link in WinGet\Links; the firewall filters by the real path of the
    # executable, so the link target is used (otherwise 80/443 stay blocked).
    $item = Get-Item $caddy
    if ($item.LinkType -eq "SymbolicLink") { $caddy = @($item.Target)[0] }
    $s = "tunnelless-caddy"
    nssm install $s $caddy run --config deploy\Caddyfile --adapter caddyfile   # relative: AppDirectory = repo root (paths with spaces)
    nssm set $s DisplayName "Tunnelless (caddy)"
    nssm set $s AppEnvironmentExtra "TUNNELLESS_DOMAIN=$Domain" "ACME_EMAIL=$Email" "TUNNELLESS_PORT=$Port" "XDG_DATA_HOME=$env:ProgramData"
    Set-Common $s
    nssm set $s DependOnService tunnelless-gui
    # Only Caddy receives outside connections (80 for the Let's Encrypt challenge and the redirect, 443 HTTPS).
    Get-NetFirewallRule -DisplayName "Tunnelless (Caddy*" -ErrorAction SilentlyContinue | Remove-NetFirewallRule
    New-NetFirewallRule -DisplayName "Tunnelless (Caddy TCP)" -Direction Inbound -Program $caddy -Protocol TCP -LocalPort 80,443 -Action Allow | Out-Null
    New-NetFirewallRule -DisplayName "Tunnelless (Caddy UDP)" -Direction Inbound -Program $caddy -Protocol UDP -LocalPort 443 -Action Allow | Out-Null
    nssm start $s
    Write-Host "Web: https://$Domain  (the first start takes a few seconds to get the certificate; see logs\tunnelless-caddy.log)"
}
Get-Service tunnelless-* | Format-Table Name, Status, StartType
Write-Host "Logs in $Logs. Local GUI: http://localhost:$Port"
