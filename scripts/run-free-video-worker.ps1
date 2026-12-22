# VYROX_PINNED_WORKER_VERSION: 2026-12-23-1
[CmdletBinding()]
param(
  [string]$SpecPath = (Join-Path $PSScriptRoot "..\examples\free-video-project.json"),
  [string]$OutputDir = (Join-Path $PSScriptRoot "..\media-output"),
  [switch]$AutoTopic,
  [ValidateSet("any", "science", "technology")][string]$TopicCategory = "any",
  [string]$TopicHistoryPath = (Join-Path $PSScriptRoot "..\topic-history.txt"),
  [string]$PythonExe,
  [switch]$CreateMetricoolPackage
)

$ErrorActionPreference = "Stop"
# Force UTF-8 for Arabic output on Windows PowerShell 5.1.
$env:PYTHONIOENCODING = "utf-8"
$env:PYTHONUTF8 = "1"
$repoRoot = Split-Path -Parent $PSScriptRoot
$worker = Join-Path $PSScriptRoot "free_video_studio.py"
$requirements = Join-Path $repoRoot "requirements-free-video.txt"
$SpecPath = [IO.Path]::GetFullPath($SpecPath)
$OutputDir = [IO.Path]::GetFullPath($OutputDir)

try {
  chcp 65001 | Out-Null
  [Console]::InputEncoding = [Text.UTF8Encoding]::new($false)
  [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
  $OutputEncoding = [Console]::OutputEncoding
} catch {}

if (-not $PythonExe -or -not (Test-Path -LiteralPath $PythonExe -PathType Leaf)) {
  throw "A verified Python 3.12 executable path must be supplied. No Python Launcher fallback is permitted."
}
$pythonVersion = (& $PythonExe --version 2>&1 | Out-String).Trim()
if ($LASTEXITCODE -ne 0 -or $pythonVersion -notmatch '^Python 3\.12(?:\.|$)') {
  throw "The supplied Python executable must be Python 3.12. Detected: $pythonVersion"
}

if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue) -or
    -not (Get-Command ffprobe -ErrorAction SilentlyContinue)) {
  throw "FFmpeg and FFprobe must be installed and available on PATH."
}
if ($AutoTopic) {
  $planner = Join-Path $PSScriptRoot "topic_seo_planner.py"
  # Self-heal an incomplete local installation by restoring the planner from
  # the same pinned project branch. Validate UTF-8 and required CLI markers
  # before replacing/creating the local file; never overwrite a valid planner.
  $plannerVersion = "direct-local-scheduling-2026-11-28-1"
  $plannerNeedsRefresh = -not (Test-Path -LiteralPath $planner)
  if (-not $plannerNeedsRefresh) {
    $existingPlannerText = Get-Content -LiteralPath $planner -Raw -Encoding UTF8
    $plannerNeedsRefresh = -not $existingPlannerText.Contains($plannerVersion)
  }
  if ($plannerNeedsRefresh) {
    $plannerUrl = "https://raw.githubusercontent.com/1xnolosser-crypto/merger/feat/vyrox-direct-local-scheduling/scripts/topic_seo_planner.py"
    $plannerTemp = $planner + ".download"
    try {
      Invoke-WebRequest -Uri $plannerUrl -OutFile $plannerTemp -UseBasicParsing -Headers @{ "Cache-Control" = "no-cache" }
      if (-not (Test-Path -LiteralPath $plannerTemp) -or (Get-Item -LiteralPath $plannerTemp).Length -lt 3000) {
        throw "Topic planner download failed size validation."
      }
      $plannerBytes = [IO.File]::ReadAllBytes($plannerTemp)
      $strictUtf8 = New-Object System.Text.UTF8Encoding($false, $true)
      $plannerText = $strictUtf8.GetString($plannerBytes)
      if ($plannerText -notmatch 'CATALOG' -or $plannerText -notmatch 'topic-history.txt' -or
          $plannerText -notmatch 'selectedTopic' -or -not $plannerText.Contains($plannerVersion) -or
          $plannerText -notmatch 'hummingbird-hover') {
        throw "Downloaded topic planner failed version, topic, or content validation."
      }
      $null = & $PythonExe -m py_compile $plannerTemp 2>&1
      if ($LASTEXITCODE -ne 0) { throw "Downloaded topic planner failed Python syntax validation." }
      if (Test-Path -LiteralPath $planner) {
        $plannerBackup = $planner + ".backup-" + (Get-Date -Format "yyyyMMdd-HHmmss")
        Copy-Item -LiteralPath $planner -Destination $plannerBackup -Force
        Write-Host ("Previous topic planner backup: " + $plannerBackup)
      }
      Move-Item -LiteralPath $plannerTemp -Destination $planner -Force
      Write-Host "Installed the validated current topic SEO planner." -ForegroundColor Green
    } finally {
      Remove-Item -LiteralPath $plannerTemp -Force -ErrorAction SilentlyContinue
    }
  }
  $SpecPath = Join-Path $OutputDir "auto-topic-project.json"
  Write-Host "Selecting a fresh Arabic Shorts topic and preparing SEO metadata..." -ForegroundColor Cyan
  $TopicHistoryPath = [IO.Path]::GetFullPath($TopicHistoryPath)
  & $PythonExe $planner --output $SpecPath --category $TopicCategory --history $TopicHistoryPath
  if ($LASTEXITCODE -ne 0) {
    throw "Automatic topic selection failed. No video generation was started."
  }
}
if (-not (Test-Path -LiteralPath $SpecPath)) {
  throw "Video specification not found: $SpecPath"
}

# Second duplicate guard: check prior local output artifacts as well as planner history.
$selectedSpec = Get-Content -LiteralPath $SpecPath -Raw -Encoding UTF8 | ConvertFrom-Json
$selectedTopicId = [string]$selectedSpec.topicId
$selectedTitle = [string]$selectedSpec.title
if (-not $selectedTopicId -or -not $selectedTitle) {
  throw "Selected topic specification is missing topicId or title; refusing to render."
}
$currentConcept = Get-ChildItem -LiteralPath $OutputDir -File -Filter ($selectedTopicId + "-*-concept.txt") -ErrorAction SilentlyContinue |
  Sort-Object LastWriteTime -Descending | Select-Object -First 1
$scanRoots = @(
  $OutputDir,
  (Join-Path $repoRoot "media-output"),
  (Join-Path $repoRoot "media-output-daily"),
  (Join-Path $repoRoot "media-output-local-test")
) | Select-Object -Unique
foreach ($scanRoot in $scanRoots) {
  if (-not (Test-Path -LiteralPath $scanRoot -PathType Container)) { continue }
  $artifacts = Get-ChildItem -LiteralPath $scanRoot -Recurse -File -ErrorAction SilentlyContinue |
    Where-Object { $_.Extension -in @(".mp4", ".json", ".txt") }
  foreach ($artifact in $artifacts) {
    if ($artifact.FullName -eq $SpecPath) { continue }
    if ($currentConcept -and $artifact.FullName -eq $currentConcept.FullName) { continue }
    if ($artifact.Extension -eq ".mp4") {
      $safeTitle = ($selectedTitle -replace "[^\p{L}\p{Nd}]+", "_").Trim([char[]]"_")
      if ($artifact.BaseName -like ("*" + $selectedTopicId + "*") -or $artifact.BaseName -like ("*" + $safeTitle + "*")) {
        throw ("DUPLICATE_TOPIC_ARTIFACT_FOUND: " + $artifact.FullName)
      }
      continue
    }
    $artifactText = Get-Content -LiteralPath $artifact.FullName -Raw -ErrorAction SilentlyContinue
    if ($artifactText -and ($artifactText.IndexOf($selectedTopicId, [StringComparison]::OrdinalIgnoreCase) -ge 0 -or
        $artifactText.IndexOf($selectedTitle, [StringComparison]::OrdinalIgnoreCase) -ge 0)) {
      throw ("DUPLICATE_TOPIC_ARTIFACT_FOUND: " + $artifact.FullName)
    }
  }
}

# Check Edge TTS without installing or modifying Python packages.
$edgeCheckOutput = & $PythonExe -c "import importlib.util; print('EDGE_TTS_PRESENT' if importlib.util.find_spec('edge_tts') else 'EDGE_TTS_MISSING')" 2>&1
$edgeCheckCode = $LASTEXITCODE
$edgeCheckText = ($edgeCheckOutput | Out-String).Trim()
if ($edgeCheckCode -ne 0 -or $edgeCheckText -notmatch "EDGE_TTS_PRESENT") {
  throw "EDGE_TTS_MISSING: Edge TTS is not installed in the selected Python 3.12 environment. No packages were installed and no render was started."
}

New-Item -ItemType Directory -Force -Path $OutputDir | Out-Null
Write-Host "Starting the free local video studio..." -ForegroundColor Green
& $PythonExe $worker --spec $SpecPath --output $OutputDir
if ($LASTEXITCODE -ne 0) {
  throw "Video generation stopped with exit code $LASTEXITCODE."
}

# Keep the rendered MP4 local. No external video hosting or transformation service is used.
$finalVideo = Get-ChildItem -LiteralPath $OutputDir -Recurse -File |
  Where-Object { $_.Name -match '-(shorts|video)\.mp4$' } |
  Sort-Object LastWriteTime -Descending |
  Select-Object -First 1

if (-not $finalVideo) {
  throw "Video was rendered but the final local MP4 could not be located."
}
Write-Host "LOCAL VIDEO READY" -ForegroundColor Green
Write-Host ("Local MP4: " + $finalVideo.FullName)
Write-Host ("File size: " + [math]::Round($finalVideo.Length / 1MB, 2) + " MB")

# Build a deterministic SEO/social handoff package only when explicitly requested.
if ($CreateMetricoolPackage) {
$spec = Get-Content -LiteralPath $SpecPath -Raw -Encoding UTF8 | ConvertFrom-Json
$title = [string]$spec.title
$narration = @($spec.scenes | ForEach-Object { ([string]$_.narration).Trim() }) -join " "
$slug = ($title -replace "[^\p{L}\p{Nd}]+", "_").Trim([char[]]"_")
$seo = $spec.seo
$hashtags = if ($seo -and $seo.hashtags) { @($seo.hashtags) } else { @("#$($slug)", "#Science", "#Facts", "#Shorts", "#VYROX") }
$captionLead = if ($seo -and $seo.descriptionLead) { [string]$seo.descriptionLead } else { $narration }
$caption = "$title`n`n$captionLead`n`n$narration`n`nFollow VYROX for more short videos.`n`n$($hashtags -join " ")"
$seoTitle = if ($seo -and $seo.youtubeTitle) { [string]$seo.youtubeTitle } else { "$title | Short Science Facts #Shorts" }
$seoTags = if ($seo -and $seo.tags) { @($seo.tags) } else { @($title, "Science", "Education", "Nature", "VYROX") }
$attribution = Join-Path $finalVideo.DirectoryName "video-description-and-attribution.txt"
$attributionText = if (Test-Path -LiteralPath $attribution) { Get-Content -LiteralPath $attribution -Raw -Encoding UTF8 } else { "" }
$package = [ordered]@{
  schemaVersion = 1
  status = "ready_for_direct_scheduling"
  generatedAt = (Get-Date).ToString("o")
  title = $title
  youtubeTitle = $seoTitle
  description = ($caption + "`n`n" + $attributionText)
  caption = $caption
  hashtags = $hashtags
  tags = $seoTags
  primaryKeyword = if ($seo) { [string]$seo.primaryKeyword } else { $title }
  relatedKeywords = if ($seo) { @($seo.relatedKeywords) } else { @() }
  topicId = if ($spec.topicId) { [string]$spec.topicId } else { "" }
  editorial = if ($spec.editorial) { $spec.editorial } else { $null }
  localVideoPath = $finalVideo.FullName
  fileSizeBytes = [long]$finalVideo.Length
  attributionFile = $attribution
  platforms = @("youtube_short")
  publication = @{ timezone = "Africa/Cairo"; requiresDirectPlatformScheduling = $true }
}
$packagePath = Join-Path $finalVideo.DirectoryName "metricool-publish-package.json"
$package | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $packagePath -Encoding UTF8
Write-Host "PUBLISH PACKAGE CREATED" -ForegroundColor Green
Write-Host ("Metricool package: " + $packagePath)
Write-Host "The package contains the local MP4 path, SEO title, caption, hashtags, tags and image attribution."
}
