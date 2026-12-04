# Business Domain Index — `e-ai-accelerator`

`e-ai-accelerator` is domain-agnostic by design: **do not store client-specific or project-specific business glossaries inside this shared accelerator repository**.

## Where Domain Knowledge Lives

Each project repository maintains its own business domain documentation locally, for example:
- `<project>/docs/DOMAIN_GLOSSARY.md` — Ubiquitous language, core entities, state transitions, and regulatory/business invariants.
- `<project>/AGENTS.md` — Short pointer instructing `agy` and `codex` to read `<project>/docs/DOMAIN_GLOSSARY.md` before designing schemas or APIs.

## Naming & Mapping Rules

1. Keep accelerator-wide technical rules in `shared/` and project-specific business terms inside the project repo.
2. When bootstrapping a new project with `scripts/init_project.py`, link the project's domain doc from its `AGENTS.md`.
