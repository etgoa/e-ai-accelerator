---
name: e-ai-fullstack-implement
description: >-
  Use this skill when acting as implementer to deliver scoped vertical slices
  across TypeScript/React/Next.js/Node.js, Python/FastAPI, database migrations,
  or Docker/CI while keeping diffs minimal and tests aligned.
---

# Full-Stack Implementation Procedure

1. **Verify Assignment:** Confirm you are assigned `implementer` in `SESSION-CONTEXT.md` and read the approved plan/spec first.
2. **Stay Scoped:** Implement only the agreed vertical slice. Reuse existing helpers and patterns; do not duplicate logic or refactor unrelated modules.
3. **Stack Rules:**
   - **TypeScript/Next/Node:** Strict types, schema validation at boundaries, clean server/client separation.
   - **Python/FastAPI:** Type hints, Pydantic validation, `shell=False` argv subprocess calls, path-traversal checks.
   - **Databases:** Forward-only migrations only; never edit applied migrations; parameterized queries only.
   - **DevOps/CI:** Non-root Dockerfiles, pinned base images, no secrets in layers or logs.
4. **Document & Test as You Go:** Add concise docstrings for new public functions/classes and update/add unit tests covering edge cases.
5. **Prepare Handoff:** Run targeted checks after your final edit, record exact results in `SESSION-CONTEXT.md`, and hand off to `test-lead` or `reviewer`.
