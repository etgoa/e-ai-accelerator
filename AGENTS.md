# e-ai-accelerator — Repository Agent Instructions

These instructions apply to any AI agent (`agy`, `codex`, `copilot`, or others) working inside `e-ai-accelerator`.

## Session Protocol

1. **Read `SESSION-CONTEXT.md` first.** Identify your assigned role in the **Active Session Roster** and check the current `Branch`, `Worktree`, and `Status`.
2. **Read `docs/plans/v1-implementation-plan.md`** when reviewing, planning, or implementing v1 work.
3. **Stay in scope.** Do not expand scope or start unrequested implementations when acting as `reviewer`.
4. **Update `SESSION-CONTEXT.md` before handing off.** Record accurate attribution (`Actor`, `Role`, `Date`), concise findings/changes, open questions, and the next recommended action.

Before delivering prose, follow the Prose Review section of `shared/ENGINEERING_PLAYBOOK.md`.

## Safety & Environment Boundaries

- **Never** modify `~/.gemini/`, `~/.codex/`, or any global user configuration during planning/review or without explicit human approval.
- **Never** push to `origin`, force-push, or merge PRs autonomously; a human retains release control.
- **Never** read, print, or commit credentials, auth tokens, or `.env` secrets (`~/.codex/auth.json`, `~/.gemini/oauth_creds.json`, `*.pem`, `*.key`).
- Keep `AGENTS.md` files concise (< 4 KB here; always well under AGY's 24 KB and Codex's 32 KiB limits).
