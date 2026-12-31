---
name: e-ai-session-handoff
description: >-
  Use this skill at the start or end of any working session to read the Active
  Session Roster, verify branch and worktree identity, update SESSION-CONTEXT.md
  with accurate attribution, or archive closed session logs.
---

# Session Handoff Procedure

1. **Verify Context First:** Read `<project>/SESSION-CONTEXT.md` and run `git status --short` plus `git branch --show-current` (or `git rev-parse --short HEAD` if detached).
2. **Confirm Roster & Scope:** Identify your assigned role in the **Active Session Roster** (`architect`, `planner`, `implementer`, `test-lead`, `reviewer`). Do not exceed your role's write scope.
3. **Check Worktree Collision:** Confirm the `Worktree` and `Branch / HEAD State` in `SESSION-CONTEXT.md` match your current workspace before editing.
4. **Update Before Handing Off:**
   - Update `Last Actor` (`agy`, `codex`, `copilot`, `human`), `Last Role`, `Updated At`, and `Status`.
   - Record concise deliverables, exact test/command results, open questions, and the **Next Recommended Action** (`Target Role` + `Target Actor`).
   - Preserve prior review sections verbatim as an audit trail.
5. **Legacy history:** For projects without managed closure, when `SESSION-CONTEXT.md` exceeds ~180 lines or a milestone closes, archive older turns to `docs/session-archive/YYYY-MM/SESSION-<date>-<slug>.md` and link it in the Archive Pointer.

6. **Managed closure:** Preserve previous project history. Follow the accelerator's `orchestrator/README.md` for external archival. Require the matching receipt. A rescue copy does not close the session.
7. **Temporary worktrees:** Have the operator record `worktree identity` while open. After closure, run `worktree eligibility` from the primary checkout against that registration. This report never authorizes removal. Require an external, single-use human decision and fresh recheck within five minutes. Keep the tree on ambiguity, pending writes or failed evidence. No automated removal.
8. **Context recovery and drift checks:** After compaction or an agent switch, run `orchestrator context bootstrap` (or `context snapshot --format markdown`) to recover approved decisions from `<project>/docs/context/decisions.json` and the active handoff without writing files or locks. Before handing off, run `orchestrator context reconcile` to detect revision, roster, registry, task, or snapshot drift observationally; run `orchestrator handoff reconcile` separately only when repairing an interrupted `handoff_sync` after confirming no concurrent writer is active.
