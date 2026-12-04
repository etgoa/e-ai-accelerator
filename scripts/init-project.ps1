param(
    [Parameter(Mandatory = $true)]
    [string]$Target,
    [string]$Root = (Split-Path -Parent $PSScriptRoot),
    [switch]$Force,
    [switch]$UpdateGitignore
)

$argsList = @("$PSScriptRoot\init_project.py", "--target", $Target, "--root", $Root)
if ($Force) { $argsList += "--force" }
if ($UpdateGitignore) { $argsList += "--update-gitignore" }

& python @argsList
exit $LASTEXITCODE
