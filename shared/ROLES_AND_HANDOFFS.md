# Roles and Handoffs — `e-ai-accelerator`

`SESSION-CONTEXT.md` is the shared human/agent handoff inside each project repository. It is **not** a second team-wide knowledge base; durable cross-project standards live in `shared/`.

## 1. Dynamic Session Roster

At the start of every working session (and reassignable mid-session), roles are bound to concrete actors (`agy`, `codex`, `copilot`, `claude`, or `human`):

| Role | Responsibility |
| :--- | :--- |
| `architect` | System design, ADRs, API/DB contracts, cross-cutting risk analysis |
| `planner` | Vertical-slice plan, file targets, verification & rollback plan |
| `implementer` | Code, migrations, scripts, and unit tests within approved scope |
| `test-lead` | Integration/E2E suites, regression checks, and reproducible verification evidence |
| `reviewer` | Diff/plan review, spec conformance, security & guardrail audit (read-only by default) |
| `release-approver` | Mandatory **`human`** gate for `origin` pushes, PR merges, credentials, and prod deploys |

## 2. Canonical Actor Identifiers

Only use these exact values in `Last Actor` / `Assigned Actor` fields:
- `agy` — Google Antigravity IDE / CLI
- `codex` — OpenAI Codex CLI / Desktop App
- `copilot` — GitHub Copilot CLI
- `claude` — Anthropic Claude Code (optional compatibility)
- `human` — Human tech lead / developer

## 3. `SESSION-CONTEXT.md` Required Schema

Every project `SESSION-CONTEXT.md` must maintain:
1. **Handoff Header:** `Session ID`, `Repo Common ID`, `Worktree`, `Branch / HEAD State`, `Last Actor`, `Last Role`, `Updated At`, `Status` (`planning` | `awaiting_review` | `changes_requested` | `review_complete` | `in_progress` | `awaiting_human` | `approved_pending_execution` | `blocked` | `done`).
2. **Active Session Roster:** Table mapping all 6 roles to current actors.
3. **Current Goal & Scope**
4. **Completed in Last Turn** (with exact file links and verified test results)
5. **Open Questions / Blockers**
6. **Next Recommended Action** (explicit `Target Role` + `Target Actor`)
7. **Verification Evidence** & **Archive Pointer**

## 4. Worktree & HEAD State Rules

- **Repo queue identity vs. handoff identity:** Orchestrator task queues key off the canonical **common Git directory** (`git rev-parse --path-format=absolute --git-common-dir`); `SESSION-CONTEXT.md` ownership belongs to the **worktree root & private Git directory** (`--git-dir` + `--show-toplevel`).
- **Detached HEAD:** Record `detached:<short-sha>`.
- **Unborn HEAD (before first commit):** Record `unborn:<branch-name>`.
- **Never overwrite concurrent edits blindly:** Use sidecar locking (`.SESSION-CONTEXT.md.lock`) and SHA-256 revision checks when updating programmatically; surface unmanaged edits as explicit conflicts.

## 5. Archival Rules

For legacy projects using an in-repository history, when `SESSION-CONTEXT.md` exceeds ~180 lines or a major milestone closes:
1. Move closed historical turn logs into `docs/session-archive/YYYY-MM/SESSION-<date>-<slug>.md`.
2. Keep only the Handoff Header, Active Session Roster, Current Goal, latest 1–2 turns, Open Questions, Next Recommended Action, and a link to the archive file in `SESSION-CONTEXT.md`.


For adopted sessions, preserve existing history and templates. Use the
[local closure procedure](../orchestrator/README.md#safe-closure-and-handoff-rescue-increment-4)
to archive the original handoff outside Git. Only a verified closure receipt and
matching archive qualify as evidence. An internal history or rescue copy alone
cannot establish closure.

## 6. Temporary worktree review

The human operator records the temporary identity while the run is open. From
the primary worktree, use the [read-only report](../orchestrator/README.md#temporary-worktree-review)
after closure. Keep the worktree on uncertainty or any unresolved writer.
A report or status message never authorizes removal. Only the human operator
can approve one specific worktree, run, generation, commit, base and archive
digest for one use before expiry. Recheck immediately before a separate manual
action and record the result outside the target. Do not force removal, prune,
delete directories or remove branches as part of this protocol.

## 7. Context recovery and observational reconciliation

After context compaction or when switching agents (`agy`, `codex`, `copilot`),
rebuild the active state with the read-only context commands:

1. Run `python -B -m orchestrator --project <worktree> --home <state-home> context bootstrap`
   (or `context snapshot --format markdown`) to recover the current Git
   identity, active roster, active goal, approved decisions from
   `<project>/docs/context/decisions.json` (when present), and open task
   summaries without raw prompts or lock creation.
2. Run `python -B -m orchestrator --project <worktree> --home <state-home> context reconcile`
   to compare Git, `SESSION-CONTEXT.md`, `docs/context/decisions.json`, and
   local SQLite state observationally. Pass `--expected-snapshot-hash <sha256>`
   when verifying whether a prior snapshot is stale.
3. Keep repairs explicit. `context reconcile` never creates
   `e-ai-handoff.lock`, never calls `handoff.reconcile`, and never edits
   `SESSION-CONTEXT.md` or `decisions.json`. When it reports
   `pending_handoff_sync`, confirm no concurrent writer is active and run
   `orchestrator handoff reconcile` separately. Updates to `SESSION-CONTEXT.md`
   or promotions in `decisions.json` remain human-reviewed actions.
