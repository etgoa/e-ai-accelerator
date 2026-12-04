---
name: e-ai-test-and-verify
description: >-
  Use this skill when acting as test-lead to verify typechecking, linting,
  unit/integration suites, migration dry-runs, and Playwright E2E checks against
  a clean baseline without relaxing assertions.
---

# Test & Verification Procedure

1. **Never Trust Exit Code Alone:** Verify actual command outputs, modified workspace files, and test counts after the final edit.
2. **Full-Stack Verification Layers:**
   - Static checks: `typecheck`, `lint`, JSON/YAML/schema validation.
   - Unit & integration tests: isolated temp dirs/DBs, deterministic mocks for external APIs.
   - Database checks: migration forward/dry-run and rollback check on disposable local DB.
   - E2E / UI checks: Playwright tests against local test server when UI/routes changed.
3. **Guardrail & Safety Checks:** Verify no secrets (`.env`, tokens, keys) were introduced and test failure/error paths explicitly.
4. **Report Exact Evidence:** Record exact commands run, pass/fail counts, skipped/mocked scope, and remaining gaps in `SESSION-CONTEXT.md`. Never claim checks passed if not run after the last edit.
