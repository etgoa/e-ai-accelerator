# Architecture Decision Records — `e-ai-accelerator`

## ADR-001: Single-Source `shared/` + Native `AGENTS.md` / `SKILL.md` Convergence
- **Date:** 2026-12-03
- **Status:** Accepted
- **Decision:** Keep canonical engineering standards in `shared/` referenced by path, and ship cross-tool procedures as standard `SKILL.md` bundles prefixed `e-ai-*`.
- **Rationale:** Both Antigravity (`agy`) and OpenAI Codex (`codex`) natively discover `AGENTS.md` and `SKILL.md`. Prefixing `e-ai-*` avoids collisions, and installing Codex user skills under `~/.agents/skills/` avoids deprecated `~/.codex/skills/` while preventing duplicate-skill coexistence in target repos.

## ADR-002: Shared Python Guardrail Core + Thin Client Adapters
- **Date:** 2026-12-03
- **Status:** Accepted
- **Decision:** Centralize policy evaluation (`guardrails/policy.json`, `guardrails/core.py`) and translate per-client wire contracts in `guardrails/adapters.py`.
- **Rationale:** Ensures consistent decisions (`allow`, `requires_approval`, `deny`) across AGY camelCase JSON hooks and Codex `rust-v0.173.0` hooks (`hooks` wrapper, `^Bash$`, `exit 2` / `permissionDecision: "deny"`, metadata-only `guardrails.jsonl`).

## ADR-003: Dynamic Session Roster + Worktree-Scoped `SESSION-CONTEXT.md`
- **Date:** 2026-12-03
- **Status:** Accepted
- **Decision:** Allow any session to bind roles (`architect`, `planner`, `implementer`, `test-lead`, `reviewer`) to `agy`, `codex`, `copilot`, or `human`, with repo-wide queues keyed by `--git-common-dir` and `SESSION-CONTEXT.md` keyed by private `--git-dir`/worktree root.
- **Rationale:** Enables flexible pair programming across tools and parallel linked worktrees without silent handoff clobbering.

## ADR-004: Codex `rust-v0.173.0` Hook Trust Preservation & Windows Capability Gating
- **Date:** 2026-12-03
- **Status:** Accepted
- **Decision:** Track Codex hook handler coordinates `(event, group_index, handler_index)` and definition hashes externally in `manifest.json` (tail-appended, zero custom tags in `hooks.json`), escape apostrophes in `commandWindows`, refuse unsupported Windows shells (`cmd.exe`), and gate headless dispatch on context-bound capability probes (`read_isolated` or `credential_free_context`, `network_isolated`, `write_isolated`) plus live `hooks/list` + thread-pinned `mcpServerStatus/list` + non-MCP route verification.
- **Rationale:** Codex `0.173.0` hashes hook definitions by index into `[hooks.state]` in `config.toml` and unelevated Windows sandboxes may not enforce split writable roots or same-user read isolation.

## ADR-005: Exact Version-Pinned `tool_use_id` Attribution via `codex app-server`
- **Date:** 2026-12-03
- **Status:** Accepted
- **Decision:** Remove tool-writable receipt/approval env-var paths and order-based call pairing; dispatch managed headless Codex runs through parent-child `codex app-server` RPC matching `HookRunSummary` events (`id`, `eventName`, `sourcePath`, `displayOrder`, `status`) and exact `tool_use_id` suffixes (`rust-v0.173.0` `codex-rs/hooks/src/events/common.rs`) on `(threadId, turnId)`.
- **Rationale:** Prevents managed tools from forging approval markers or receipts and prevents out-of-order tool completion from misbinding hook decisions.

## ADR-006: Narrowed Antigravity Hook Scope on Windows
- **Date:** 2026-12-09
- **Status:** Accepted
- **Decision:** Narrow `agy/plugin/hooks.json.template` to `SessionStart` and `PreToolUse` matching `run_command|write_file|edit_file|mcp_.*` (omitting `read_file`, `view_file`, and `Stop`), remove the unused `{{AGY_HOOK_CMD_STOP}}` substitution from `onboarding/installer.py`, and set `"enabled": false` on `e-ai-accelerator-guardrails` in `agy/plugin/hooks.json.template` on Windows until Antigravity executes hooks without spawning a console window.
- **Rationale:** Per Antigravity's `hooks.md`, Windows hook commands run through `cmd /c`, which flashes a console window before `pythonw.exe` even starts. Setting `"enabled": false` stops the popups immediately while keeping `AGENTS.md` rules, `e-ai-*` skills, and Codex hooks active, and flipping `"enabled"` back to `true` (or removing it) restores AGY hook enforcement once windowless Windows hook execution is supported.
- **Trade-off:** Antigravity `SessionStart` and `PreToolUse` hooks do not run while `"enabled": false` is set. Command, file-mutation, secret-read, and MCP safety in Antigravity rely on `AGENTS.md` rules and Antigravity's built-in sandbox and approvals until hooks are re-enabled.
