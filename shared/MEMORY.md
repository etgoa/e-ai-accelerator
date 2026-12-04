# Shared Studio Memory — `e-ai-accelerator`

Durable architectural invariants agreed across all full-stack projects:

1. **Single source of truth for standards:** Shared engineering rules live in `e-ai-accelerator/shared/` and are referenced by resolved path — never duplicated into competing copies inside client configs or target projects.
2. **Dynamic roles, single handoff:** Every session explicitly assigns `architect`, `planner`, `implementer`, `test-lead`, `reviewer`, and `release-approver` (`human`), with all actors reading and updating the worktree's `SESSION-CONTEXT.md`.
3. **Fail-closed safety parity:** Prompt rules alone are not enforcement. Both `agy` and `codex` enforce technical guardrails (`guardrails/`) and respect mandatory human release gates (`origin` pushes, PR merges, prod deploys).
4. **Non-destructive onboarding:** Global installs use isolated plugins (`agy`), delimited managed blocks (`codex` `AGENTS.md`), OS-user skills (`~/.agents/skills/`), and external manifest/backup tracking — never overwriting user-owned MCP configs or `config.toml`.
5. **Verified execution over optimistic exit codes:** Headless agent runs must verify engine-originated enforcement signals, sandbox boundaries, and baseline-relative workspace changes rather than trusting exit code `0` or summary text alone.
