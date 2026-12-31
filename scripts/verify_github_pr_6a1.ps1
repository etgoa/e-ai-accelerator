param(
    [string]$ConfigPath = (Join-Path $env:LOCALAPPDATA "e-ai-accelerator\github-6a-config.json")
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
if (-not (Test-Path -LiteralPath $ConfigPath -PathType Leaf)) {
    throw "Private 6A config not found. See scripts/README-github-app-6a1.md"
}
$config = Get-Content -LiteralPath $ConfigPath -Raw | ConvertFrom-Json
Set-Location -LiteralPath $repoRoot

$verifyArgs = @(
    "-B", "-m", "orchestrator",
    "--project", $config.project_path,
    "github", "verify",
    "--repo", $config.repository,
    "--repo-id", [string]$config.repository_id,
    "--pr", [string]$config.pr,
    "--source", $config.source,
    "--base", $config.base,
    "--auth-stdin"
)
node (Join-Path $PSScriptRoot "github_app_6a1_issuer.mjs") $ConfigPath |
    python @verifyArgs

exit $LASTEXITCODE
