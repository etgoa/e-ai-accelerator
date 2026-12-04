# Context & Quota Budget Discipline — `e-ai-accelerator`

Respect both tools' instruction size caps so critical rules are never truncated or demoted.

## 1. Hard Platform Limits

- **Antigravity (`agy`):**
  - **24,000 bytes** per rule file (`AGENTS.md` / `GEMINI.md`).
  - **20,000 tokens** aggregate always-on rules budget across global + workspace rules (over-budget rules are demoted to pointers).
- **OpenAI Codex (`codex`):**
  - **32,768 bytes (`project_doc_max_bytes` default)** cumulative budget across project `AGENTS.md` / `AGENTS.override.md` files walking from repo root down to CWD. When exhausted, nested directory instructions are skipped.
  - Global guidance (`~/.codex/AGENTS.override.md` -> `~/.codex/AGENTS.md`) is loaded separately from the project-file cap. Untrusted projects skip project instructions.

## 2. Studio Authoring Rules

1. Keep every `AGENTS.md` and `AGENTS.md.template` **strictly under 4 KB** (target `< 2.5 KB`).
2. Put step-by-step runbooks and checklists in **`skills/e-ai-*/SKILL.md`** so both tools load them progressively on demand rather than paying token overhead every turn.
3. Keep `SESSION-CONTEXT.md` concise by archiving completed turn history per `shared/ROLES_AND_HANDOFFS.md`.
4. Do not duplicate global `e-ai-*` skills inside target project `.agents/skills/` (Codex loads both catalogs simultaneously without overriding).
