$root = Split-Path -Parent $PSScriptRoot
$previous = $env:PYTHONPATH
try {
    $env:PYTHONPATH = if ($previous) { "$root;$previous" } else { $root }
    & python -m orchestrator @args
    $code = $LASTEXITCODE
} finally {
    $env:PYTHONPATH = $previous
}
exit $code
