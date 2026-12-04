param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$RemainingArgs
)

$RepoRoot = Split-Path -Parent $PSScriptRoot
Write-Host "e-ai-accelerator Orchestrator Setup Check"
& python "$PSScriptRoot\installer.py" doctor --root $RepoRoot --report @RemainingArgs
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Host "Note: Full orchestrator runtime (Phase 2) is scheduled next in SESSION-CONTEXT.md."
exit 0
