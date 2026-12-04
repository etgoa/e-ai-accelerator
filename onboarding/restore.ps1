param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$RemainingArgs
)

$RepoRoot = Split-Path -Parent $PSScriptRoot
$hasRoot = $RemainingArgs -contains "--root"
$cmdArgs = @("$PSScriptRoot\installer.py", "restore")
if (-not $hasRoot) {
    $cmdArgs += @("--root", $RepoRoot)
}
$cmdArgs += $RemainingArgs

& python @cmdArgs
exit $LASTEXITCODE
