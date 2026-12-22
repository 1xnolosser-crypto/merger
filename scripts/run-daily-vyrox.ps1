[CmdletBinding()]
param(
  [string]$ProjectRoot = (Split-Path -Parent $PSScriptRoot),
  [string]$OutputRoot = "",
  [int]$TimeoutMinutes = 180,
  [string]$FacebookPageId = "1574613545729181",
  [string]$PublishAt = "",
  [string]$PythonExe = ""
)
$ErrorActionPreference = "Stop"
$ProjectRoot = [IO.Path]::GetFullPath($ProjectRoot)
if (-not $OutputRoot) { $OutputRoot = Join-Path $ProjectRoot "media-output-daily" }
$OutputRoot = [IO.Path]::GetFullPath($OutputRoot)
$logDir = Join-Path $ProjectRoot "logs\daily"
New-Item -ItemType Directory -Force -Path $logDir,$OutputRoot | Out-Null
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$log = Join-Path $logDir "$stamp.log"

function Invoke-BoundedProcess {
  param(
    [Parameter(Mandatory=$true)][string]$FilePath,
    [Parameter(Mandatory=$true)][string[]]$Arguments,
    [Parameter(Mandatory=$true)][int]$LimitMinutes,
    [Parameter(Mandatory=$true)][string]$Label,
    [Parameter(Mandatory=$true)][string]$WorkingDirectory
  )
  if ($LimitMinutes -lt 1) { throw "Overall daily timeout reached before $Label." }
  $childStamp = Get-Date -Format "yyyyMMdd-HHmmss"
  $stdout = Join-Path $logDir "$childStamp-$Label.out.log"
  $stderr = Join-Path $logDir "$childStamp-$Label.err.log"
  $argumentLine = ($Arguments | ForEach-Object { '"' + ([string]$_).Replace('"','\"') + '"' }) -join " "
  $process = Start-Process -FilePath $FilePath -ArgumentList $argumentLine -WorkingDirectory $WorkingDirectory -PassThru -NoNewWindow -RedirectStandardOutput $stdout -RedirectStandardError $stderr
  $deadline = [DateTime]::UtcNow.AddMinutes($LimitMinutes)
  while (-not $process.HasExited -and [DateTime]::UtcNow -lt $deadline) {
    [void]$process.WaitForExit(2000)
  }
  if (-not $process.HasExited) {
    Write-Warning "$Label exceeded its timeout. Terminating the process tree."
    & taskkill.exe /PID $process.Id /T /F 2>&1 | Out-Null
    throw "$Label exceeded the remaining daily timeout of $LimitMinutes minutes."
  }
  $process.Refresh()
  if (Test-Path -LiteralPath $stdout) {
    $content = Get-Content -LiteralPath $stdout -Raw -ErrorAction SilentlyContinue
    if ($content) { Write-Host $content }
  }
  if (Test-Path -LiteralPath $stderr) {
    $content = Get-Content -LiteralPath $stderr -Raw -ErrorAction SilentlyContinue
    if ($content) { Write-Host $content }
  }
  if ($process.ExitCode -ne 0) { throw "$Label failed with exit code $($process.ExitCode). See $stdout and $stderr." }
  return [int]$process.ExitCode
}
$mutex = New-Object System.Threading.Mutex($false, "Global\MergerFreeVideoDaily")
$hasLock = $false
try {
  $hasLock = $mutex.WaitOne(0)
  if (-not $hasLock) { throw "Another daily video run is already active. This run was skipped safely." }
  Start-Transcript -LiteralPath $log -Force | Out-Null
  Write-Host "VYROX DAILY PRODUCTION + PUBLISH RUN: $(Get-Date -Format o)"
  Write-Host "Project: $ProjectRoot"
  Write-Host "Output: $OutputRoot"
  Write-Host "Direct local-file YouTube scheduling is enabled; Facebook is intentionally excluded."

  if (-not $PythonExe) {
    $pythonCommand = Get-Command python.exe -ErrorAction SilentlyContinue
    if ($pythonCommand) { $PythonExe = $pythonCommand.Source }
  }
  if (-not $PythonExe -or -not (Test-Path -LiteralPath $PythonExe -PathType Leaf)) {
    throw "A verified Python 3.12 executable path is required. No Python Launcher fallback is used."
  }
  $pythonVersion = (& $PythonExe --version 2>&1 | Out-String).Trim()
  if ($LASTEXITCODE -ne 0 -or $pythonVersion -notmatch '^Python 3\.12(?:\.|$)') {
    throw "The selected Python executable must be Python 3.12. Detected: $pythonVersion"
  }
  $ffmpeg = Get-Command ffmpeg.exe -ErrorAction SilentlyContinue
  $ffprobe = Get-Command ffprobe.exe -ErrorAction SilentlyContinue
  if (-not $ffmpeg -or -not $ffprobe) { throw "FFmpeg and FFprobe must be available on PATH." }

  $publisher = Join-Path $ProjectRoot "scripts\publish_social.py"
  if (-not (Test-Path -LiteralPath $publisher)) { throw "Social publisher is missing: $publisher" }
  Write-Host "Checking YouTube-only local credential presence before rendering..."
  & $PythonExe $publisher check --platforms youtube
  if ($LASTEXITCODE -ne 0) {
    throw "YouTube publishing credentials are incomplete. No video was rendered."
  }

  $runner = Join-Path $ProjectRoot "scripts\run-free-video.ps1"
  if (-not (Test-Path -LiteralPath $runner)) { throw "Video runner not found: $runner" }
  $started = Get-Date
  $remaining = [math]::Floor($TimeoutMinutes - ((Get-Date) - $started).TotalMinutes)
  $runnerArgs = @("-NoProfile","-NonInteractive","-ExecutionPolicy","Bypass","-File",$runner,"-AutoTopic","-CreateMetricoolPackage","-OutputDir",$OutputRoot,"-PythonExe",$PythonExe)
  [void](Invoke-BoundedProcess -FilePath (Join-Path $PSHOME "powershell.exe") -Arguments $runnerArgs -LimitMinutes $remaining -Label "video-render" -WorkingDirectory $ProjectRoot)
  $package = Get-ChildItem -LiteralPath $OutputRoot -Filter "metricool-publish-package.json" -Recurse -File |
    Where-Object { $_.LastWriteTime -ge $started.AddMinutes(-1) } |
    Sort-Object LastWriteTime -Descending | Select-Object -First 1
  if (-not $package) { throw "No fresh publishing package was created during this run." }
  $payload = Get-Content -LiteralPath $package.FullName -Raw -Encoding UTF8 | ConvertFrom-Json
  if (-not $payload.description -or -not $payload.youtubeTitle -or -not $payload.localVideoPath -or -not (Test-Path -LiteralPath $payload.localVideoPath)) {
    throw "The generated publishing package is incomplete. It will not be published."
  }
  Write-Host "LOCAL_VIDEO_AND_PUBLISH_PACKAGE_READY"
  Write-Host "Publish package: $($package.FullName)"
  if (-not $PublishAt) {
    $egyptZone = [TimeZoneInfo]::FindSystemTimeZoneById("Egypt Standard Time")
    $nowEgypt = [TimeZoneInfo]::ConvertTime((Get-Date), $egyptZone)
    $targetEgypt = $nowEgypt.Date.AddHours(10)
    if ($targetEgypt -le $nowEgypt.AddMinutes(15)) { $targetEgypt = $targetEgypt.AddDays(1) }
    $PublishAt = [TimeZoneInfo]::ConvertTimeToUtc($targetEgypt, $egyptZone).ToString("yyyy-MM-ddTHH:mm:ssZ")
  }
  Write-Host ("Scheduling directly from the local MP4 to YouTube only for: " + $PublishAt)
  $remaining = [math]::Floor($TimeoutMinutes - ((Get-Date) - $started).TotalMinutes)
  $publishArgs = @($publisher,"publish","--package",$package.FullName,"--platforms","youtube","--publish-at",$PublishAt)
  [void](Invoke-BoundedProcess -FilePath $PythonExe -Arguments $publishArgs -LimitMinutes $remaining -Label "youtube-schedule" -WorkingDirectory $ProjectRoot)
  $statePath = Join-Path $package.DirectoryName "publication-state.json"
  if (-not (Test-Path -LiteralPath $statePath)) { throw "Publisher returned success but publication-state.json is missing." }
  $state = Get-Content -LiteralPath $statePath -Raw -Encoding UTF8 | ConvertFrom-Json
  if ($state.status -ne "scheduled" -or
      -not ($state.platforms.youtube.scheduled -or $state.platforms.youtube.success)) {
    throw "YouTube scheduling is not fully confirmed in publication-state.json."
  }
  Write-Host "YOUTUBE_SCHEDULED_CONFIRMED"
  $summary = [ordered]@{
    runId = $stamp
    startedAt = $started.ToString("o")
    completedAt = (Get-Date).ToString("o")
    status = "scheduled"
    topicId = $payload.topicId
    title = $payload.title
    package = $package.FullName
    scheduledAt = $state.scheduledAt
    youtubeUrl = $state.platforms.youtube.url
    log = $log
  }
  $summary | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath (Join-Path $logDir "$stamp-result.json") -Encoding UTF8
  Write-Host "VYROX_DAILY_RUN_SCHEDULED_SUCCESSFULLY" -ForegroundColor Green
  Write-Host ("Scheduled YouTube Short: " + $state.platforms.youtube.url)
  exit 0
}
catch {
  Write-Error $_
  try {
    [ordered]@{ runId=$stamp; completedAt=(Get-Date).ToString("o"); status="failed"; error=$_.Exception.Message; log=$log } |
      ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $logDir "$stamp-result.json") -Encoding UTF8
  } catch {}
  exit 1
}
finally {
  try { Stop-Transcript | Out-Null } catch {}
  if ($hasLock) { try { $mutex.ReleaseMutex() } catch {} }
  $mutex.Dispose()
}
