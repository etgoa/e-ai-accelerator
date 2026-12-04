# Full-Stack Knowledge Base — `e-ai-accelerator`

Default studio patterns across our four primary full-stack pillars. Individual projects may override specifics in their own `AGENTS.md` or ADR files.

## 1. TypeScript / React / Next.js / Node.js

- **Package & Runtime Hygiene:** Commit lockfiles (`pnpm-lock.yaml` / `package-lock.json`); run `npm ci` / `pnpm install --frozen-lockfile` in CI.
- **Type Safety:** `tsconfig.json` with `"strict": true`, `"noUncheckedIndexedAccess": true` where practical. Never silence type errors with `@ts-ignore` without a justification comment.
- **API & Validation:** Validate all inbound HTTP/webhook/form payloads with Zod (or Valibot) at the boundary; return consistent typed error envelopes without leaking stack traces.
- **Testing:** Unit/integration via Vitest or Jest; E2E critical user journeys via Playwright.

## 2. Python / FastAPI / AI & Automation Tooling

- **Typing & Contracts:** Type-hint public functions and use Pydantic v2 schemas for APIs, configs, and structured tool/LLM outputs.
- **CLI & Subprocess Safety:** Always pass command arguments as `argv` lists with `shell=False`; validate resolved filesystem paths stay within expected roots; set explicit timeouts and drain `stdout`/`stderr` cleanly.
- **AI / LLM Workflows:** Keep prompts versioned, enforce structured output validation + fallback handling, and mock LLM/API transport in deterministic unit tests.

## 3. Databases (PostgreSQL / Supabase / SQLite / ORM Migrations)

- **Migrations:** Forward-only migrations generated/reviewed cleanly (Prisma, Drizzle, Alembic, or SQL migrations). Never modify an already-applied migration.
- **Security:** Use parameterized queries exclusively; enable Row-Level Security (RLS) on multi-tenant Supabase/Postgres tables; run app connections with least-privilege roles.
- **SQLite Concurrency:** Enable `WAL` mode + `busy_timeout` for local tools; keep write transactions short and never hold DB locks across network/LLM calls.

## 4. DevOps / Docker / GitHub Actions CI-CD

- **Docker:** Multi-stage `Dockerfile`, explicit non-root `USER`, `.dockerignore` excluding `.git`, `.env*`, and `node_modules/`.
- **CI Pipelines:** Run `lint`, `typecheck`, `test`, and `build` in CI on PRs; never echo secrets in workflow logs; use minimal `GITHUB_TOKEN` permissions (`contents: read` by default).
