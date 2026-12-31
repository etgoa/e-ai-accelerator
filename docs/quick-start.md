# Quick start

## Requirements

- Windows PowerShell or a POSIX shell
- Python 3.12
- Git
- A local project checkout

From the accelerator checkout, inspect the available commands:

    python -B -m orchestrator --help

To run from the accelerator checkout:

    python -B -m orchestrator --project "C:\dev\project" --home "C:\private-state" session start
    python -B -m orchestrator --project "C:\dev\project" --home "C:\private-state" session show

Starting a session records responsibility assignments. It does not install
agents, authenticate providers, dispatch commands, or enable telemetry migration.
Use the same project and state paths for subsequent commands.

From another working directory, use the shell wrapper at its full accelerator
path. It sets PYTHONPATH temporarily, so the package does not need to be
installed into the global Python environment:

    $context = @("--project", "C:\Users\you\git\project", "--home", "$env:LOCALAPPDATA\e-ai-accelerator\state")
    & "C:\Users\you\git\e-ai-accelerator\orchestrator\e-orch.ps1" @context session start --preset tri-tool
    & "C:\Users\you\git\e-ai-accelerator\orchestrator\e-orch.ps1" @context session show

See [sessions](sessions.html) for local state and opt-in telemetry. See
[GitHub read qualification](github-read.html) before using github verify.
