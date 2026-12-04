---
name: e-ai-architecture-review
description: >-
  Use this skill when acting as architect or planner to inspect a full-stack
  codebase, design API/DB contracts, document ADR trade-offs, and produce an
  approved implementation and verification plan before coding.
---

# Architecture & Planning Procedure

1. **Inspect Before Proposing:** Read `SESSION-CONTEXT.md`, `AGENTS.md`, relevant source modules, database schemas/migrations, and existing tests.
2. **Enforce Full-Stack Standards:** Follow `shared/ENGINEERING_PLAYBOOK.md` and `shared/FULLSTACK_KNOWLEDGE_BASE.md` across TypeScript/Next.js/Node, Python/FastAPI, SQL/ORM migrations, and Docker/CI.
3. **Specify Concrete Contracts:**
   - Define exact data models, API/RPC schemas, error handling, and backward-compatible migration paths.
   - Identify security boundaries (auth, RLS, secret handling, input validation, human approval gates).
4. **Produce Verifiable Plan:**
   - List exact files to create/modify/delete, ordered by dependency.
   - Include concrete automated test commands, dry-run checks, and rollback instructions.
   - Record significant architectural choices as ADRs in `shared/DECISIONS.md` or project `docs/adr/`.
5. **Handoff for Review:** Update `SESSION-CONTEXT.md` with `Status: awaiting_review` targeting `reviewer` before implementation starts.
