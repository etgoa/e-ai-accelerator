# Quick start

## Requirements

- Windows PowerShell or a POSIX shell
- Python 3.12
- Git
- A local project checkout

From the accelerator checkout, inspect the available commands:

    python -B -m orchestrator --help

Start a local roster for a project and choose a state directory outside that
project's repository:

    python -B -m orchestrator --project "C:\dev\project" --home "C:\private-state" session start
    python -B -m orchestrator --project "C:\dev\project" --home "C:\private-state" session show

Starting a session records responsibility assignments. It does not install
agents, authenticate providers, dispatch commands, or enable telemetry migration.
Use the same project and state paths for subsequent commands.

See [sessions](sessions.html) for local state and opt-in telemetry. See
[GitHub read qualification](github-read.html) before using github verify.
