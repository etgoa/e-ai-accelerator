---
name: e-ai-pr-release-gate
description: >-
  Use this skill when acting as reviewer or preparing a branch for human release
  approval to audit diffs, security hygiene, migrations, and handoff readiness
  without autonomously merging or pushing to origin.
---

# PR Review & Human Release Gate

1. **Stay Read-Only as Reviewer:** Do not expand scope or make unrequested feature edits when acting as `reviewer`.
2. **Audit Checklist:**
   - Diff matches the approved plan and acceptance criteria.
   - Zero hardcoded credentials, tokens, `.env` leaks, or unsafe bypass flags (`--dangerously-skip-permissions`, `--dangerously-bypass-approvals-and-sandbox`).
   - Database migrations are forward-only and reversible; error handling fails closed.
   - All reported tests ran after the final edit with zero relaxed/skipped assertions.
3. **Mandatory Human Gate:**
   - Never autonomously run `git push` to `origin`, `gh pr merge`, `npm publish`, or production deploys.
   - Record verdict (`review_complete` or `changes_requested`), exact findings, and explicit release-gate summary in `SESSION-CONTEXT.md` for `human` (`release-approver`).
