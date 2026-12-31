# e-ai-accelerator

A reusable, full-stack software-house AI operating model designed natively around **Google Antigravity (`agy`)** and **OpenAI Codex (`codex`)**, with clean extensibility for **GitHub Copilot CLI** (`copilot`) and other agents.

Tailored for end-to-end full-stack software engineering (zero ABAP/SAP ADT dependencies):
- TypeScript / React / Next.js / Node.js
- Python / FastAPI / AI & automation tooling
- Databases (PostgreSQL / Supabase / SQLite / ORM migrations)
- DevOps / Docker / GitHub Actions CI-CD

## Current Status

- **Plan (`v1.5`):** `review_complete` — see [docs/plans/v1-implementation-plan.md](./docs/plans/v1-implementation-plan.md).
- **Phase 1 (Core Accelerator):** Implemented (`shared/`, `skills/`, `guardrails/`, `agy/`, `codex/`, `templates/`, `scripts/`, `onboarding/`, and Phase 1 `tests/`).
- **Phase 2:** [Local orchestration](./orchestrator/README.md) supports assisted tasks, optional telemetry, an offline bridge simulator and verified local session archives. Live dispatch and network publication remain gated.
- **Temporary worktrees:** [Read-only eligibility reports](./orchestrator/README.md#temporary-worktree-review) require a prior registration and an external archive. The operator retains removal authority.
- **GitHub read qualification:** [Local HTTPS tests](./orchestrator/README.md#github-read-qualification-6a) use synthetic data only. No live GitHub access is enabled.

## Repository Layout

- [shared/](./shared/) — Canonical team knowledge (`ENGINEERING_PLAYBOOK.md`, `ROLES_AND_HANDOFFS.md`, `FULLSTACK_KNOWLEDGE_BASE.md`, `DOMAIN_INDEX.md`, `MCP_REGISTRY.md`, `MEMORY.md`, `DECISIONS.md`, `BUDGET.md`, `TEAM_MEMORY.md`).
- [skills/](./skills/) — Cross-tool `SKILL.md` bundles prefixed `e-ai-*`.
- [guardrails/](./guardrails/) — Shared declarative policy (`policy.json`), metadata-only audit logger (`core.py`), AGY/Codex hook adapters (`adapters.py`), and `HookRunSummary` exact `tool_use_id` verifier (`attribution.py`).
- [agy/](./agy/) & [codex/](./codex/) — Native client plugins, hook entrypoints, and opt-in MCP setup guide.
- [templates/](./templates/) & [scripts/](./scripts/) — Project `AGENTS.md` + `SESSION-CONTEXT.md` templates and safe project bootstrapper (`init_project.py`).
- [onboarding/](./onboarding/) — Reversible cross-platform installer (`installer.py`, `setup.*`, `update.*`, `restore.*`, `doctor --report`).
- [tests/](./tests/) — Zero-dependency `unittest` suite.

## Writing skill

Codex and Antigravity use the shared prose review before delivering text in an accelerator workflow. The default is the installed [Humanizer skill](https://github.com/blader/humanizer). Install the skill for each client you use. Accelerator setup leaves third-party skill installation to you.

To configure all projects using this accelerator checkout, create `shared/personal/writing-skill.txt` with one line.

| Value | Behavior |
| --- | --- |
| File absent | Use Humanizer |
| Another installed skill name, such as `my-writing-skill` | Use that skill |
| `off` or an empty file | Skip the writing pass |

This file is ignored by Git. Delete it to restore the default. You can also ask the agent to use a different skill or skip the pass for one task. See the [shared prose review instructions](shared/ENGINEERING_PLAYBOOK.md#2-prose-review).

## Quick Verification & Onboarding

```powershell
# Run Phase 1 automated tests
python -m unittest discover -s tests -v

# Preview global install without modifying ~/.gemini or ~/.codex
.\onboarding\setup.ps1 --dry-run

# Print redacted environment & guardrail readiness report
python onboarding/installer.py doctor --report
```

See [onboarding/README.md](./onboarding/README.md) for Windows/WSL install, `/hooks` trust steps, and project bootstrapping.
