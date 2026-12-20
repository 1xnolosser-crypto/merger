[CmdletBinding()]
param([string]$ProjectRoot = (Split-Path -Parent $PSScriptRoot))
$ErrorActionPreference = "Stop"
$ProjectRoot = [IO.Path]::GetFullPath($ProjectRoot)
$requirements = Join-Path $ProjectRoot "requirements-social-publishing.txt"
$secrets = Join-Path $ProjectRoot "secrets"
if (-not (Test-Path -LiteralPath $requirements)) { throw "Social publishing requirements file is missing: $requirements" }
$python = Get-Command python.exe -ErrorAction SilentlyContinue
if (-not $python) { throw "Python 3.12 python.exe must be installed and available on PATH." }
$pythonVersion = (& $python.Source --version 2>&1 | Out-String).Trim()
if ($LASTEXITCODE -ne 0 -or $pythonVersion -notmatch '^Python 3\.12(?:\.|$)') {
  throw "The python.exe on PATH must be Python 3.12. Detected: $pythonVersion"
}
New-Item -ItemType Directory -Force -Path $secrets | Out-Null
Write-Host "Installing the free official API client libraries with $($python.Source)..." -ForegroundColor Cyan
& $python.Source -m pip install --user -r $requirements
if ($LASTEXITCODE -ne 0) { throw "Social publishing dependency installation failed." }
# Restrict local OAuth files to the current Windows account.
$account = [Security.Principal.WindowsIdentity]::GetCurrent().Name
& icacls $secrets /inheritance:r /grant:r "$($account):(OI)(CI)F" "SYSTEM:(OI)(CI)F" | Out-Null
Write-Host "Social publishing libraries installed; local secrets folder created." -ForegroundColor Green
Write-Host "Next: place your Google OAuth Desktop client JSON at:"
Write-Host "  $secrets\youtube-client-secrets.json"
Write-Host "Then run:"
Write-Host "  python scripts\publish_social.py authorize-youtube"
Write-Host "  python scripts\publish_social.py configure-facebook"
Write-Host "Secrets are not written to the Git repository."
