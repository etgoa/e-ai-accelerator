# Sessions and local state

The orchestrator stores session data locally. A session roster assigns project
roles to agents and a human release approver. It records responsibility and
does not authenticate an agent or prove that a person is present.

## Start or inspect a session

    $context = @("--project", "C:\dev\project", "--home", "C:\private-state")
    python -B -m orchestrator @context session start --preset tri-tool
    python -B -m orchestrator @context session show
    python -B -m orchestrator @context session inspect

Pick one private state home and use it consistently for all clients working in
that repository. Keep it outside the project checkout because local events and
legacy tasks can contain prompts or project details.

## Telemetry adoption

Telemetry migration is separate from starting a session. Before enabling it,
stop all clients sharing the database, resolve pending attempts and handoffs,
and check state directory permissions. The command makes a backup and requires
explicit confirmation:

    python -B -m orchestrator @context telemetry enable --confirm-clients-stopped
    python -B -m orchestrator @context telemetry list

Review [the operational guide](https://github.com/etgoa/e-ai-accelerator/blob/main/orchestrator/README.md#local-telemetry-v1-opt-in)
before adoption. Do not adopt a shared database while clients are active.

## Current limits

AGY and Copilot are assist-only in the orchestrator. The roster does not mean
they can execute unattended. GitHub read verification is a separate command
and does not authorize session closure, worktree removal, or publication.
