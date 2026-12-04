---
name: e-ai-project-bootstrap
description: >-
  Use this skill when onboarding a new or existing full-stack repository to
  e-ai-accelerator safely without overwriting existing AGENTS.md, gitignore,
  or SESSION-CONTEXT.md files.
---

# Project Bootstrap Procedure

1. **Inspect Target Repository First:** Check existing `AGENTS.md`, `SESSION-CONTEXT.md`, `.gitignore`, and `.agents/skills/` before writing anything.
2. **Run Safe Bootstrapper:** Use `scripts/init_project.py` (or `init-project.ps1` / `init-project.sh`) from the accelerator root:
   - Merges `e-ai-accelerator` pointers into `AGENTS.md` using delimited markers without deleting existing project rules.
   - Creates `SESSION-CONTEXT.md` only if missing (unless `--force` is explicitly requested).
   - Audits `.gitignore` for `.env`, `.env.*`, `*.pem`, `*.key`, and `*.db*`.
3. **Avoid Duplicate Global Skills:** Do **not** copy global `e-ai-*` skills into `<project>/.agents/skills/` (Codex loads both user `~/.agents/skills/` and repo `.agents/skills/` without overriding).
4. **Verify Discovery:** Open the target project in `agy` and `codex` and confirm both read the project `AGENTS.md`, `SESSION-CONTEXT.md`, and the accelerator's `shared/` path.
