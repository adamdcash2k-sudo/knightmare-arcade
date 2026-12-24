<#
Knightmare Server - Windows one-click installer.

Run from an elevated PowerShell in this folder:
  powershell -ExecutionPolicy Bypass -File .\install.ps1
  powershell -ExecutionPolicy Bypass -File .\install.ps1 -RomRoot "D:\Games\roms" -Port 8790
  powershell -ExecutionPolicy Bypass -File .\install.ps1 -Uninstall

What it does:
  1. Checks for Python 3.10+ (offers winget install if missing).
  2. Copies arcade.py (+ ui\ if present beside it or at ..\app\ui) to
     C:\KnightmareArcade\server and writes config.json there.
  3. Opens the Windows Firewall port (Private profile only).
  4. Registers scheduled task "KnightmareServer" (at startup, SYSTEM,
     restart on failure) and starts it.
  5. Verifies http://127.0.0.1:<port>/api/health and prints the LAN URL
     to enter in the Arcade app's first-run setup screen.

Ships with no games. Point -RomRoot at a library you own, with one
subfolder per system: gb, nes, snes, megadrive, gba, n64, psx,
"Atari Jaguar". ADB launch to a Fire TV stick also needs Android
platform-tools (adb.exe) on PATH or -Adb <path>.
#>
param(
  [string]$RomRoot = "",
  [int]$Port = 8790,
  [string]$Adb = "adb",
  [string]$InstallDir = "C:\KnightmareArcade\server",
  [switch]$Uninstall
)
$ErrorActionPreference = "Stop"
$TaskName = "KnightmareServer"

if (-not ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
    ).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
  throw "Run this installer from an elevated (Administrator) PowerShell."
}

if ($Uninstall) {
  Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue
  Remove-NetFirewallRule -DisplayName "Knightmare Server" -ErrorAction SilentlyContinue
  Write-Host "Task and firewall rule removed. Files left in $InstallDir (delete manually if wanted)."
  return
}

# 1. Python
$py = Get-Command python -ErrorAction SilentlyContinue
if (-not $py) {
  Write-Host "Python not found. Installing via winget..."
  winget install --id Python.Python.3.12 --accept-source-agreements --accept-package-agreements
  $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" +
              [Environment]::GetEnvironmentVariable("Path", "User")
  $py = Get-Command python -ErrorAction SilentlyContinue
  if (-not $py) { throw "Python still not on PATH - install from python.org, then re-run." }
}
$pyExe = $py.Source
Write-Host "Python: $pyExe"

if (-not $RomRoot) {
  $RomRoot = Read-Host "Folder holding YOUR game library (subfolders: gb, nes, snes, megadrive, gba, n64, psx, 'Atari Jaguar')"
}
if (-not (Test-Path $RomRoot)) { throw "ROM root not found: $RomRoot" }

# 2. Files + config
New-Item -ItemType Directory -Force $InstallDir | Out-Null
Copy-Item (Join-Path $PSScriptRoot "arcade.py") $InstallDir -Force
foreach ($uiSrc in @((Join-Path $PSScriptRoot "ui"),
                     (Join-Path $PSScriptRoot "..\app\ui"))) {
  if (Test-Path (Join-Path $uiSrc "index.html")) {
    Copy-Item $uiSrc (Join-Path $InstallDir "ui") -Recurse -Force
    Write-Host "Bundled UI from $uiSrc"
    break
  }
}
$config = [ordered]@{
  rom_root = $RomRoot; port = $Port; bind = "0.0.0.0"; adb = $Adb
  stick = ""; art_dir = "art"; ui_dir = ""; art_fetch = $true; token = ""
}
$config | ConvertTo-Json | Set-Content (Join-Path $InstallDir "config.json") -Encoding UTF8

# 3. Firewall (private networks only - never expose this server to the internet)
Remove-NetFirewallRule -DisplayName "Knightmare Server" -ErrorAction SilentlyContinue
New-NetFirewallRule -DisplayName "Knightmare Server" -Direction Inbound `
  -Protocol TCP -LocalPort $Port -Profile Private -Action Allow | Out-Null

# 4. Scheduled task: start at boot as SYSTEM, restart on failure
$action  = New-ScheduledTaskAction -Execute $pyExe `
             -Argument "`"$InstallDir\arcade.py`"" -WorkingDirectory $InstallDir
$trigger = New-ScheduledTaskTrigger -AtStartup
$settings = New-ScheduledTaskSettingsSet -RestartCount 5 `
              -RestartInterval (New-TimeSpan -Minutes 1) `
              -ExecutionTimeLimit (New-TimeSpan -Hours 0) -StartWhenAvailable
$principal = New-ScheduledTaskPrincipal -UserId "SYSTEM" -RunLevel Highest
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger `
  -Settings $settings -Principal $principal -Force | Out-Null
Start-ScheduledTask -TaskName $TaskName

# 5. Verify + report
Start-Sleep -Seconds 3
try {
  $health = Invoke-RestMethod "http://127.0.0.1:$Port/api/health" -TimeoutSec 10
  Write-Host ("Server OK: {0} games indexed from {1}" -f $health.games, $health.rom_root)
} catch {
  Write-Warning "Health check failed: $_  (check $InstallDir\launch.log)"
}
$lan = (Get-NetIPAddress -AddressFamily IPv4 |
        Where-Object { $_.IPAddress -notlike "169.254*" -and $_.IPAddress -ne "127.0.0.1" } |
        Select-Object -First 1).IPAddress
Write-Host ""
Write-Host "Knightmare Server installed."
Write-Host "  Menu / setup page : http://$lan`:$Port"
Write-Host "  In the Arcade app : Settings -> Your Game Server -> http://$lan`:$Port"
Write-Host "  Config            : $InstallDir\config.json"
Write-Host "  Uninstall         : .\install.ps1 -Uninstall"
