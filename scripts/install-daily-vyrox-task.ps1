[CmdletBinding()]
param(
  [ValidatePattern("^([01]\d|2[0-3]):[0-5]\d$")]
  [string]$DailyTime = "10:00",
  [string]$ProjectRoot = (Split-Path -Parent $PSScriptRoot)
)
$ErrorActionPreference = "Stop"
$ProjectRoot = [IO.Path]::GetFullPath($ProjectRoot)
$runner = Join-Path $ProjectRoot "scripts\run-daily-vyrox.ps1"
if (-not (Test-Path -LiteralPath $runner)) { throw "Daily runner not found: $runner" }

# Use the installed Python executable directly. Do not depend on the Windows
# Python Launcher or the forbidden 'py -3.12' selector.
$python = Get-Command python.exe -ErrorAction SilentlyContinue
$ffmpeg = Get-Command ffmpeg.exe -ErrorAction SilentlyContinue
$ffprobe = Get-Command ffprobe.exe -ErrorAction SilentlyContinue
if (-not $python -or -not $ffmpeg -or -not $ffprobe) {
  throw "Python 3.12, FFmpeg and FFprobe must be installed and available on PATH."
}
$pythonVersion = (& $python.Source --version 2>&1 | Out-String).Trim()
if ($LASTEXITCODE -ne 0 -or $pythonVersion -notmatch '^Python 3\.12(?:\.|$)') {
  throw "The python.exe on PATH must be Python 3.12. Detected: $pythonVersion"
}
$publisher = Join-Path $ProjectRoot "scripts\publish_social.py"
if (-not (Test-Path -LiteralPath $publisher)) { throw "Social publisher is missing: $publisher" }

# This is a local credential-presence check only; it does not upload or publish.
& $python.Source $publisher check --page-id "1574613545729181"
if ($LASTEXITCODE -ne 0) {
  throw "Local social credentials are not configured. Complete the one-time YouTube and Facebook authorization before registering the daily task."
}
$action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$runner`" -ProjectRoot `"$ProjectRoot`" -PythonExe `"$($python.Source)`""
$trigger = New-ScheduledTaskTrigger -Daily -At ([DateTime]::ParseExact($DailyTime, "HH:mm", [Globalization.CultureInfo]::InvariantCulture))
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -WakeToRun -ExecutionTimeLimit (New-TimeSpan -Hours 3) -MultipleInstances IgnoreNew
$principal = New-ScheduledTaskPrincipal -UserId ([Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName "VYROX Daily Video Production" -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Description "Creates a VYROX short locally, then schedules it directly from the local MP4 to YouTube Shorts and Facebook Reels through official APIs. No ImageKit dependency." -Force | Out-Null
Write-Host "Scheduled task installed for every day at $DailyTime (local Windows time)." -ForegroundColor Green
Write-Host "Python: $($python.Source)"
Write-Host "The Windows account must be signed in and the PC awake/online. Sleep/hibernation and network/service outages can delay or fail a run."
Write-Host "Task Scheduler runs local production and direct official-API scheduling from the local MP4. ImageKit is not used."
Write-Host "Run once now with: Start-ScheduledTask -TaskName 'VYROX Daily Video Production'"
