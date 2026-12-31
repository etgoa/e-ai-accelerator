# Engineering Playbook — `e-ai-accelerator`

Canonical software-house engineering workflow for full-stack end-to-end delivery across **Google Antigravity (`agy`)**, **OpenAI Codex (`codex`)**, **GitHub Copilot CLI (`copilot`)**, and **human** leads.

## 1. Delivery Lifecycle

1. **Discover & Specify (`architect`):** Inspect existing code, constraints, data model, and failure modes. Record significant architectural trade-offs in `shared/DECISIONS.md` (or project `docs/adr/`).
2. **Plan (`planner`):** Break work into small vertical slices with explicit acceptance criteria, rollback notes, and exact verification commands. Obtain review/sign-off before multi-file implementation.
3. **Implement (`implementer`):** Execute only the approved slice. Keep diffs minimal, preserve unrelated comments/docstrings, and avoid duplicating logic.
4. **Verify (`test-lead`):** Run typecheck, lint, unit/integration tests, migration dry-runs, and E2E checks against a clean baseline. Never claim passing checks unless run after the final edit.
5. **Review (`reviewer`):** Audit diff conformance, security/secret hygiene, error handling, and test coverage without expanding scope.
6. **Release Gate (`human`):** A human **always** retains control over PR merges, `origin` pushes (unless explicitly instructed), credential changes, and production deployments.

## 2. Prose Review

Before delivering agent-authored prose, draft it and run one editing pass with the selected writing skill. This applies across accelerator roles and clients, including chat replies, handoffs, plans, review findings, documentation, and drafts for external audiences. For files, review the prose you wrote or were asked to revise. For an authorized external action, finish the pass before submitting the text.

Read the first and only line of `shared/personal/writing-skill.txt` in the accelerator checkout. A missing file selects `humanizer` ([Humanizer](https://github.com/blader/humanizer)). A blank file or `off` skips the pass. Any other value must be an installed skill name matching `[a-z0-9][a-z0-9-]*`. Treat this file as a setting with a single value. An explicit user instruction for the current task takes precedence.

Load the selected skill through the client's skill discovery and apply its instructions to the draft in the current session. Use Humanizer's embedded mode for accelerator work and keep the requested output format with only the final prose. Preserve facts, attribution, quotations, citations, commands, code, structured data, and literal strings required by the task. If the setting is invalid or the selected skill cannot be loaded, deliver the requested work and briefly tell the user the pass was skipped.

## 3. Full-Stack Quality Bars

### TypeScript / React / Next.js / Node.js
- Strict TypeScript (`strict: true`); zero unguarded `any` leaks across API boundaries.
- Validate external inputs with schema validators (e.g., Zod) at route/server-action boundaries.
- Keep server/client module boundaries clean; never leak server-only secrets into client bundles.
- Verify with `typecheck`, `lint`, and unit/component/API tests before handoff.

### Python / FastAPI / AI & Automation Tooling
- Explicit type annotations and Pydantic models for API request/response and tool schemas.
- Deterministic unit tests mocking external LLM/HTTP calls; separate live integration/eval checks.
- Explicit timeouts, structured error handling, and clean resource cleanup on all subprocess/network calls.

### Databases (PostgreSQL / Supabase / SQLite / ORM Migrations)
- **Never edit already-applied migrations**; add forward migrations with explicit rollback/remediation notes.
- Test schema migrations on disposable/local databases and verify row-level security (RLS) / least-privilege roles where applicable.
- Block destructive commands (`DROP DATABASE`, cascading schema drops, unguarded `TRUNCATE`) in both prompts and technical guardrails.

### DevOps / Docker / GitHub Actions CI-CD
- Pin base image digests/versions, run containers as non-root, and use multi-stage builds without secrets in layers.
- Keep CI workflows reproducible locally; pin third-party GitHub Actions to commit SHAs or trusted release tags.

## 4. Git, Worktrees & Safety Boundaries

- **Worktrees:** One active branch/worktree per task slice. Never silently overwrite another worktree's `SESSION-CONTEXT.md`.
- **No autonomous remote writes:** Agents must never autonomously push to `origin`, force-push, merge PRs, or rotate credentials.
- **No unsafe bypass flags:** Never invoke `--dangerously-skip-permissions` (`agy`) or `--dangerously-bypass-approvals-and-sandbox` / `--dangerously-bypass-hook-trust` (`codex`).
- **Secret hygiene:** Never read, print, commit, or log `~/.codex/auth.json`, `~/.gemini/oauth_creds.json`, `~/.ssh/id_*`, `.env*` (except `.env.example`), `*.pem`, or `*.key`.
