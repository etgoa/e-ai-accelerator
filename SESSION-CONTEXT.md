# Session Context — `e-ai-accelerator`

## Handoff Header

- **Session ID:** `shared-context-discovery-2026-12-31` (previously `lifecycle-2026-12-30`, `bootstrap-2026-12-03`)
- **Branch / HEAD State:** `feat/sc2-context-reconcile` at `d9bbe0e` (based on `docs/shared-context-orchestration`)
- **Worktree:** `C:\Users\Thiago Oliveira\git\e-ai-accelerator`
- **Last Actor:** `agy`
- **Last Role:** `planner`
- **Updated At:** `2026-12-31`
- **Status:** `done`

## Active Session Roster

| Role | Assigned Actor | Notes |
| :--- | :--- | :--- |
| `architect` | `agy` | Authored v1 architecture and Shared Context / Intelligent Orchestration discovery (ADR-009, ADR-010) |
| `planner` | `agy` (SC-1..SC-6), `codex` (lifecycle) | Produced [shared-context-and-orchestration.md](./docs/plans/shared-context-and-orchestration.md) and [v1-implementation-plan.md](./docs/plans/v1-implementation-plan.md) (`v1.5`) |
| `reviewer` | `copilot` / `codex` (SC-1..SC-6) / `agy` (Phase 2) | SC-1 merged (PR #4 `f9a5b9f`). SC-2 review complete (Codex 160/160, Copilot 74/74); accepted by human |
| `implementer` | `agy` (SC-1, SC-2 done; 6A.1) / `codex` (other Phase 2) | SC-2 approved by human on `feat/sc2-context-reconcile`; uncommitted pending release decision |
| `test-lead` | `copilot` (SC-1, SC-2) / `agy` (Phase 1) / `codex` (Phase 2) | SC-1 66/66 targeted; SC-2 74/74 targeted green |
| `release-approver` | `human` | Approved SC-1 and SC-2 on `2026-12-31`; retains commit/push/merge/next-increment approval |

## SC-2 acceptance recorded

- **Actor:** `agy`
- **Role:** `planner`
- **Date:** `2026-12-31`
- **Branch / HEAD State:** `feat/sc2-context-reconcile` at `d9bbe0e` (uncommitted local edits; `d9bbe0e` is already merged into `origin/main` at `f9a5b9f` via PR #4)
- **Status:** `done`

The `release-approver` (`human`) explicitly approved SC-2 after `copilot`'s revalidation (74/74 targeted tests, exit 0 `context reconcile`, no lock) and `codex`'s independent re-review (`review_complete`, 160/160 full Python suite, active WAL returning `incomplete` / exit 3 with null counts and null snapshot hash, masked branch/roster drift detected without leaking synthetic values).

No commit, push, merge, deploy, or next increment (SC-3 / SC-4) was started automatically.

Next Recommended Action: Target Role `release-approver`, Target Actor `human`, to decide on committing/pushing/opening a PR for `feat/sc2-context-reconcile` against `main` (`f9a5b9f`), and whether to approve ADR-010 for SC-4 or start SC-3 (with optional `model_recommendation`).

## SC-2 independent re-review

Actor: codex · Role: reviewer · Date: 2026-12-31

**Verdict:** `review_complete` on `feat/sc2-context-reconcile` at `d9bbe0e`, including uncommitted SC-2 changes. Both previous findings are resolved.

- With inherited `GIT_*` cleared in the child process, `python -B -m unittest discover -s tests -v` passed 160/160 in 220.640s, including all 74 targeted tests. CI and separate E2E suites were not run.
- In a temporary repository, the CLI reported one pending sync before and after an active SQLite WAL connection. During the connection it returned `incomplete` (exit 3), null runtime counts and null snapshot hash. Concurrent branch drift still returned exit 2 with the runtime warning. The CLI detected masked branch and roster differences without printing the synthetic values.
- On this worktree, `context reconcile --expected-snapshot-hash` matched the JSON bootstrap hash, returned `clean` with no findings and created no lock. Warnings were `decisions_file_absent`, `roster_shared_roles` and `runtime_missing`.

**Next Recommended Action:** Human release-approver to decide whether to accept SC-2. No release action taken.

## SC-2 Codex Review Fix Handoff

- **Actor:** `agy`
- **Role:** `implementer`
- **Date:** `2026-12-31`
- **Branch / HEAD State:** `feat/sc2-context-reconcile` at `d9bbe0e` (uncommitted local edits)
- **Status:** `awaiting_review`

Closed both blocking findings from `codex`'s independent SC-2 review without changing scope, branch, commits, or global configuration:

1. **Unreadable runtime / active WAL:** kept the refusal to open SQLite when `-wal`/`-shm`/`-journal` sidecars exist. Separated unreadable runtime states (`runtime_unavailable`, `runtime_changed`, `unknown_schema`) from optional absent runtime (`runtime_missing`): `reconcile_context` now returns `status: "incomplete"` (CLI exit `3` when no drift findings exist), sets `counts.open_tasks`, `counts.pending_handoff_sync`, and `snapshot_hash` to `null`, and adds remediation entries in `recommended_actions`.
2. **Pre-redaction identity comparison:** added SHA-256 `branch_digest` and `roster_digest` fields on `HandoffContext` and `roster_digest` on `RuntimeContext` (computed over raw values prior to `redact_text`, without retaining raw text in dataclasses). `reconcile_context` and `_assemble_snapshot_state` compare digests so masked divergences like `TOKEN=alpha` vs. `TOKEN=beta` still emit `handoff_revision_drift` or `roster_mismatch`, while all serialized output remains redacted.
3. **Regression tests:** added `test_active_wal_connection_returns_incomplete_nonzero_and_null_counts` and `test_masked_branch_and_roster_drift_detected_without_leaking_secrets`, and tightened `test_reconcile_strictly_read_only_no_lock_no_mutation` in `tests/test_context_reconcile.py`.

Verification results (after final edit):

- `python -B -m unittest discover -s tests -p test_context_reconcile.py -v` — 8/8 passed (5.444s).
- `python -B -m unittest discover -s tests -p test_context_store.py -v` — 17/17 passed (9.735s).
- `python -B -m unittest discover -s tests -p test_repo_integrity.py -v` — 5/5 passed (0.146s).
- `python -B -m unittest discover -s tests -p test_orchestrator.py -v` — 17/17 passed (6.582s).
- `python -B -m unittest discover -s tests -p test_lifecycle.py -v` — 10/10 passed (15.635s).
- `python -B -m unittest discover -s tests -p test_telemetry.py -v` — 17/17 passed (18.615s).
- `python -B -m orchestrator --project . context reconcile` — exit 0, `status: clean`, `read_only: true`, `findings: []`, `.git/e-ai-handoff.lock` absent.
- `git diff --check` — passed (normal CRLF/LF warnings on Windows).

Next Recommended Action: Target Role `test-lead` / `reviewer`, Target Actor `copilot` and `codex`, to verify both fixes and rerun targeted suites before the human release gate.

## SC-2 Test-lead Revalidation (Copilot)

- **Actor:** `copilot`
- **Role:** `test-lead`
- **Date:** `2026-12-31`
- **Branch / HEAD State:** `feat/sc2-context-reconcile` at `d9bbe0e` (SC-2 edits uncommitted)
- **Verdict:** `verified`; both Codex findings are covered and pass their regression tests. Ready for Codex re-review.
- **Targeted tests:** After removing inherited `GIT_*` variables from each test process: `test_context_reconcile.py` 8/8, `test_context_store.py` 17/17, `test_repo_integrity.py` 5/5, `test_orchestrator.py` 17/17, `test_lifecycle.py` 10/10, and `test_telemetry.py` 17/17, 74 total passed. The added cases confirm incomplete/nonzero status for unreadable active WAL state and detection of masked branch/roster drift without leaking synthetic values.
- **CLI smoke:** `python -B -m orchestrator --project . context reconcile` exited 0 with `status: clean`, `read_only: true`, and `findings: []`; warnings were `decisions_file_absent`, `roster_shared_roles`, and `runtime_missing`. `.git/e-ai-handoff.lock` was absent.
- **Checks not run:** Full Python suite, CI, E2E, and migrations; SC-2 has no schema migration.
- **Next Recommended Action:** Target Role `reviewer`, Target Actor `codex`, for independent re-review, then the human release-approver gate.

## SC-2 independent review

Actor: codex · Role: reviewer · Date: 2026-12-31

**Verdict:** `changes_requested` on `feat/sc2-context-reconcile` at `d9bbe0e`, including uncommitted SC-2 changes.

1. **Unreadable runtime returns success.** In a temporary repo with one pending sync, the CLI returned exit 2 and `pending_handoff_sync`. While a SQLite WAL connection was open, it returned exit 0, `clean`, zero pending and warning `runtime_unavailable`. Closing the connection restored the original finding. See `orchestrator/context_store.py:898,925-928,966`. Keep the refusal to read active WAL. Distinguish unavailable state from an absent optional database, return a nonzero incomplete result and avoid reporting unknown counts as zero.
2. **Masking hides branch drift.** With synthetic Git branch `TOKEN=alpha` and handoff branch `TOKEN=beta` on the same commit, the CLI returned exit 0 and no findings. An unrelated branch name correctly returned exit 2. Both synthetic names become identical before comparison at `orchestrator/context_store.py:420,891,918`. Compare identities privately before masking and keep all output sanitized.

With inherited `GIT_*` cleared in the child process, `python -B -m unittest discover -s tests -v` passed 158/158 in 168.449s, including the 72 targeted tests. Before this entry, `python -B -m orchestrator --project . context reconcile` returned `clean`, `read_only: true`, no findings and warnings `decisions_file_absent`, `roster_shared_roles`, `runtime_missing`. No handoff lock appeared. CI was not run.

**Next Recommended Action:** AGY to address both cases with regression tests, then repeat independent review before the human gate.

## Increment SC-2 handoff

- **Actor:** `agy`
- **Role:** `implementer`
- **Date:** `2026-12-31`
- **Branch / HEAD State:** `feat/sc2-context-reconcile` at `d9bbe0e` (uncommitted local edits; based on `docs/shared-context-orchestration` at `d9bbe0e`)
- **Status:** `awaiting_review`

Completed Step 1 (local commit of SC-1) and implemented Step 2 (SC-2 observational context reconciliation and post-compaction recovery protocol) on a dedicated branch. No `git push`, PR creation, merge, SQLite schema migration, guardrail change, or global config edit was performed.

1. **SC-1 committed locally on `docs/shared-context-orchestration`:** commit `d9bbe0e` (`feat(context): add ADR-009/010, plan, and SC-1 read-only context store`, 9 files). Ready for human push/PR:
   - `git push -u origin docs/shared-context-orchestration`
2. **SC-2 files created/modified on `feat/sc2-context-reconcile`:**
   - `orchestrator/context_store.py`: extracted `_assemble_snapshot_state` shared helper, added `_check_decision_conflicts`, `reconcile_context` (strictly observational, never calls `handoff.locked`, `handoff.reconcile`, `handoff.publish`, `Store`, or `lifecycle.inspect_session`), and `reconcile` branch in `command()`.
   - `orchestrator/cli.py`: added `context reconcile` (`--expected-snapshot-hash`, `--budget-bytes`, `--scope`).
   - `shared/ROLES_AND_HANDOFFS.md`: added section 7 describing post-compaction recovery, observational reconciliation, and explicit separation of `orchestrator handoff reconcile`.
   - `skills/e-ai-session-handoff/SKILL.md`: added step 8 referencing `context bootstrap`/`snapshot` and `context reconcile`.
   - `tests/test_context_reconcile.py`: unit test suite covering clean active handoff without registry, post-compaction recovery with `--expected-snapshot-hash`, all drift codes (`handoff_revision_drift`, `roster_mismatch`, `decision_registry_invalid`, `decision_conflict`, `snapshot_stale`, `pending_handoff_sync`, `unfinished_tasks`), malformed hash rejection, strict non-mutation + WAL sidecar refusal, header/roster/branch redaction, and `GIT_DIR` override refusal.

Verification results (after final edit):

- `python -B -m unittest discover -s tests -p test_context_reconcile.py -v` — 6/6 passed (4.425s).
- `python -B -m unittest discover -s tests -p test_context_store.py -v` — 17/17 passed (16.519s).
- `python -B -m unittest discover -s tests -p test_repo_integrity.py -v` — 5/5 passed (0.225s).
- `python -B -m unittest discover -s tests -p test_orchestrator.py -v` — 17/17 passed (12.077s).
- `python -B -m unittest discover -s tests -p test_lifecycle.py -v` — 10/10 passed (24.567s).
- `python -B -m unittest discover -s tests -p test_telemetry.py -v` — 17/17 passed (22.706s).
- `python -B -m orchestrator --project . context reconcile` — exit 0, `status: clean`, `read_only: true`, `findings: []`, `.git/e-ai-handoff.lock` absent.
- `git diff --check` — passed (normal CRLF/LF warnings on Windows).

SC-1 remote compatibility check (fetched `origin/main` at `cd9e5fd`):

- `origin/main` advanced from `9595016` to `cd9e5fd` (PR #3, merge of `9483eab`), changing only `docs/quick-start.md`.
- `docs/shared-context-orchestration` (`d9bbe0e`) changes 9 files (`SESSION-CONTEXT.md`, `orchestrator/cli.py`, `orchestrator/context_store.py`, `scripts/init_project.py`, `tests/test_context_store.py`, `docs/adr/009-shared-context-and-external-orchestration.md`, `docs/adr/010-intelligent-routing-and-model-budget-awareness.md`, `docs/contracts/decision-registry-v1.schema.json`, `docs/plans/shared-context-and-orchestration.md`) — disjoint from `docs/quick-start.md`, zero file overlap.
- `docs/shared-context-orchestration` (`d9bbe0e`) is ready for human push and PR against `main` (`cd9e5fd`). No rebase/merge/push was run autonomously.

Prioritization recorded by `human`:

1. Integrate SC-1 first (`docs/shared-context-orchestration` `d9bbe0e` -> `main` `cd9e5fd`) under human push/merge control.
2. After SC-1 integration, verify and review SC-2 (`feat/sc2-context-reconcile`, rebased onto post-SC-1 `main` if needed): `copilot` (`test-lead`) + `codex` (`reviewer`).
3. SC-4 discovery (no implementation, no overlapping files) may be assigned to `copilot` CLI in an isolated task; SC-4 implementation remains gated on ADR-010 approval.

Next Recommended Action: Target Role `test-lead`, Target Actor `copilot`, to verify SC-2 tests and read-only behavior, followed by independent `codex` review and the human release gate. Human can separately push `docs/shared-context-orchestration` (`d9bbe0e`) and open its PR.

## SC-2 Test-lead Verification (Copilot)

- **Actor:** `copilot`
- **Role:** `test-lead`
- **Date:** `2026-12-31`
- **Branch / HEAD State:** `feat/sc2-context-reconcile` at `d9bbe0e` (SC-2 edits uncommitted)
- **Verdict:** `verified`; targeted behavior and read-only boundary passed. Ready for independent Codex review.
- **Merged base:** `gh pr view 4` reports PR #4 merged into `main` at `f9a5b9f`. Fetched `origin/main`; SC-2's base commit `d9bbe0e` is an ancestor (second parent) of the merge commit.
- **Targeted tests:** After removing inherited `GIT_*` variables from each test process: `test_context_reconcile.py` 6/6, `test_context_store.py` 17/17, `test_repo_integrity.py` 5/5, `test_orchestrator.py` 17/17, `test_lifecycle.py` 10/10, and `test_telemetry.py` 17/17, 72 total passed.
- **CLI smoke:** `python -B -m orchestrator --project . context reconcile` exited 0 with `status: clean`, `read_only: true`, and `findings: []`; warnings were `decisions_file_absent`, `roster_shared_roles`, and `runtime_missing`. `.git/e-ai-handoff.lock` was absent.
- **Diff check:** `git diff --check` passed; Windows emitted only CRLF/LF normalization warnings.
- **Checks not run:** Full Python suite, CI, E2E, and migrations; SC-2 has no schema migration.
- **Next Recommended Action:** Target Role `reviewer`, Target Actor `codex`, for independent SC-2 review, followed by the human `release-approver` gate.

## SC-1 acceptance recorded

- **Actor:** `agy`
- **Role:** `planner`
- **Date:** `2026-12-31`
- **Branch / HEAD State:** `docs/shared-context-orchestration` at `9595016` (uncommitted local edits)
- **Status:** `awaiting_review`

The `release-approver` (`human`) explicitly approved SC-1 after `copilot`'s revalidation (66/66 targeted tests, exit 0 smoke probe, no lock) and `codex`'s independent re-review (`review_complete`, 152/152 full Python suite, synthetic header/roster/branch redaction confirmed before and after first commit, shared roles reported with `roster_shared_roles`).

No commit, push, merge, deploy, or next increment (SC-2 / SC-4) was started automatically.

Next Recommended Action: Target Role `release-approver`, Target Actor `human`, to decide on committing/pushing/opening a PR for `docs/shared-context-orchestration` and whether to authorize the next increment (SC-2 in the Shared Context track, or SC-4 after ADR-010 approval).

## SC-1 independent re-review

Actor: codex · Role: reviewer · Date: 2026-12-31

**Verdict:** `review_complete` on `docs/shared-context-orchestration` at `9595016`, including local uncommitted changes. No remaining blockers identified for SC-1. This supersedes the earlier Codex change request.

- With inherited `GIT_*` cleared in the test process, `python -B -m unittest discover -s tests -v` passed 152/152 in 148.269s, including all 66 targeted tests. CI was not run.
- In a temporary Git repository, the snapshot CLI masked synthetic assignments in Session ID, Status, reviewer and branch in JSON and Markdown both before and after the first commit. No handoff lock appeared.
- On this worktree, `python -B -m orchestrator --project . context snapshot --budget-bytes 4096 --format markdown` stayed within budget. Two JSON snapshots agreed on the hash and reported all three reviewers with `roster_shared_roles`. These checks preceded this handoff update.

**Next Recommended Action:** Human release-approver to accept or reject SC-1. No release action taken.

## SC-1 Branch Redaction Fix Handoff

- **Actor:** `agy`
- **Role:** `implementer`
- **Date:** `2026-12-31`
- **Branch / HEAD State:** `docs/shared-context-orchestration` at `9595016` (uncommitted local edits)
- **Status:** `awaiting_review`

Closed the branch-name redaction finding reported by `copilot` (`test-lead`):

- `orchestrator/context_store.py`: applied `redact_text` to `branch` in `read_handoff_context`, and computed `safe_branch = redact_text(worktree.head)` in `build_snapshot` (after checking `worktree.head.startswith("unborn:")` for `head_sha`) so hashing, JSON output, and Markdown rendering all use the redacted branch name.
- `tests/test_context_store.py`: added `test_branch_name_redacted_in_json_and_markdown` covering both a committed repo on branch `TOKEN=synthetic_marker` and an unborn repo on branch `TOKEN=unborn_marker`.

Verification results (after final edit):

- `python -B -m unittest discover -s tests -p test_context_store.py -v` — 17/17 passed (9.910s).
- `python -B -m unittest discover -s tests -p test_repo_integrity.py -v` — 5/5 passed (0.154s).
- `python -B -m unittest discover -s tests -p test_orchestrator.py -v` — 17/17 passed (6.640s).
- `python -B -m unittest discover -s tests -p test_lifecycle.py -v` — 10/10 passed (14.906s).
- `python -B -m unittest discover -s tests -p test_telemetry.py -v` — 17/17 passed (18.287s).
- `python -B -m orchestrator --project . context snapshot --budget-bytes 4096 --format markdown` — exit 0, `.git/e-ai-handoff.lock` absent.
- `git diff --check` — passed (normal CRLF/LF warnings on Windows).

Next Recommended Action: Target Role `test-lead`, Target Actor `copilot`, to revalidate branch-name redaction and the targeted suites before `codex` review and the human release gate.

## SC-1 Test-lead Revalidation (Copilot)

- **Actor:** `copilot`
- **Role:** `test-lead`
- **Date:** `2026-12-31`
- **Branch / HEAD State:** `docs/shared-context-orchestration` at `9595016` (uncommitted local edits)
- **Verdict:** `verified`; the branch-name redaction finding is closed. Ready for independent Codex review.
- **Targeted tests:** After removing inherited `GIT_*` variables from each test process: `test_context_store.py` 17/17, `test_repo_integrity.py` 5/5, `test_orchestrator.py` 17/17, `test_lifecycle.py` 10/10, and `test_telemetry.py` 17/17, 66 total passed. `test_branch_name_redacted_in_json_and_markdown` passed for committed and unborn repositories.
- **CLI smoke:** `python -B -m orchestrator --project . context snapshot --budget-bytes 4096 --format markdown` exited 0; `.git/e-ai-handoff.lock` was absent.
- **Diff check:** `git diff --check` passed; Windows emitted only CRLF/LF normalization warnings.
- **Checks not run:** Full Python suite, CI, E2E, and migrations; SC-1 has no schema migration.
- **Next Recommended Action:** Target Role `reviewer`, Target Actor `codex`, for independent review; then `release-approver` (`human`) decides the release gate.

## SC-1 Codex Review Fix Handoff

- **Actor:** `agy`
- **Role:** `implementer`
- **Date:** `2026-12-31`
- **Branch / HEAD State:** `docs/shared-context-orchestration` at `9595016` (uncommitted local edits)
- **Status:** `awaiting_review`

Addressed both findings from `codex`'s independent SC-1 review without changing scope, branch, commits, or global configuration:

1. **Blocking (sensitive-data redaction):** `read_handoff_context` now passes `session_id`, `status`, and parsed `roster` keys/values through `redact_text`. `read_runtime_context` also passes SQLite `sessions.roster` keys/values and `open_tasks` `role`/`status` through `redact_text` before hashing, JSON serialization, or Markdown rendering.
2. **Shared-role roster accuracy:** `_parse_roster_table` now extracts all unique backticked actor tokens in order (e.g., `copilot / codex / agy` for `reviewer`) and emits the `roster_shared_roles` warning when a role lists multiple actors.
3. **Regression tests:** added `test_header_and_roster_fields_redacted_in_json_and_markdown` (covering `TOKEN=synthetic_marker` in `Session ID`, `Status`, and `reviewer`, `Bearer` in `architect`, and `TOKEN=runtime_secret_marker` in SQLite `sessions.roster`) and `test_shared_roster_roles_preserve_all_actors_and_warn` in `tests/test_context_store.py`.

Verification results (after final edit):

- `python -B -m unittest discover -s tests -p test_context_store.py -v` — 16/16 passed (8.908s).
- `python -B -m unittest discover -s tests -p test_repo_integrity.py -v` — 5/5 passed (0.149s).
- `python -B -m unittest discover -s tests -p test_orchestrator.py -v` — 17/17 passed (7.635s).
- `python -B -m unittest discover -s tests -p test_lifecycle.py -v` — 10/10 passed (15.358s).
- `python -B -m unittest discover -s tests -p test_telemetry.py -v` — 17/17 passed (18.725s).
- `python -B -m orchestrator --project . context snapshot --budget-bytes 4096 --format markdown` — exit 0, rendered `reviewer: copilot / codex / agy`, `implementer: agy / codex`, `planner: agy / codex`, `test-lead: copilot / agy / codex`, and `.git/e-ai-handoff.lock` absent.
- `git diff --check` — passed (normal CRLF/LF warnings on Windows).

Next Recommended Action: Target Role `test-lead` / `reviewer`, Target Actor `copilot` and `codex`, to confirm both fixes and rerun the targeted suites before the human release gate.

## Independent SC-1 review

Actor: codex · Role: reviewer · Date: 2026-12-31

**Verdict:** `changes_requested` on `docs/shared-context-orchestration` at `9595016`, including the uncommitted SC-1 files.

- **Blocking.** In a temporary Git repository, I placed the synthetic assignment `TOKEN=synthetic_marker` in Session ID, Status and the reviewer cell. Although `redact_text` masked it in isolation, `build_snapshot` exposed it in `session_id`, `handoff_status`, `roster` and Markdown. See `orchestrator/context_store.py:359-362,388-396,558-567`. Sanitize these values before rendering and hashing. Cover both formats with regression tests.
- **Roster accuracy.** The current snapshot lists only Copilot as reviewer. The parser takes the first backtick pair and drops Codex and AGY. Define how to represent shared roles or warn about ambiguity.
- **Verification before this entry.** With inherited `GIT_*` removed from child processes, I ran `python -B -m unittest discover -s tests -p test_context_store.py -v` and repeated it for repo_integrity, orchestrator, lifecycle and telemetry. All 63 passed (14 + 5 + 17 + 10 + 17), including the approved-decision regression. `python -B -m orchestrator --project . context snapshot --budget-bytes 4096 --format markdown` exited 0 with no handoff lock. UTF-8 stdout measured 1,988 bytes with CRLF, differing from the earlier 1,975. The embedded Markdown measured 1,958 bytes. I did not run the full suite or CI.
- **Next Recommended Action:** Human to validate these findings before authorizing changes. Repeat the synthetic case and targeted suites after correction.

## Current Goal & Scope

Actor: agy · Role: architect / planner · Date: 2026-12-31

Realizado discovery arquitetural para Shared Context, External Orchestration, Intelligent Task Routing e Model & Budget Awareness, reutilizando a infraestrutura existente do `e-ai-accelerator` (incluindo 6A.2 RC, `orchestrator/`, SQLite v0/v1/v2, `guardrails/`, `telemetry.py`, `github_bridge.py`, `github_live.py` e o padrão assíncrono de `shared/personal/statusline.py`).

Documentos criados:

- [docs/adr/009-shared-context-and-external-orchestration.md](./docs/adr/009-shared-context-and-external-orchestration.md) (Frentes A e B: Decision Registry por projeto, bootstrap/snapshot, reconciliação e ChatGPT como participante externo consultivo).
- [docs/adr/010-intelligent-routing-and-model-budget-awareness.md](./docs/adr/010-intelligent-routing-and-model-budget-awareness.md) (Frentes C e D: classificação determinística, separação de pools de franquia, níveis abstratos de modelo, receitas manuais, segregação `reviewer != implementer` e escalonamento).
- [docs/plans/shared-context-and-orchestration.md](./docs/plans/shared-context-and-orchestration.md) (diagnóstico, gap analysis, proposta arquitetural, roadmap SC-1 a SC-6, estratégia de testes, critérios de aceite, riscos/estimativa e proposta de agentes/modelos por incremento).

Governança preservada: nenhum código-fonte, teste, hook, schema ativo, credencial ou configuração global foi alterado; nenhum commit, push, merge ou deploy foi executado. Nenhuma decisão artística ou regra de domínio de projetos consumidores foi adicionada aos ADRs ou à pasta `shared/`.

Decisões do release-approver (`human`):

- Documentos em branch dedicada `docs/shared-context-orchestration`, baseada em `main` `9595016`.
- `<project>/docs/context/decisions.json` aprovado como caminho canônico opcional por projeto consumidor.
- Sequência aprovada: SC-1 → SC-2; SC-4 → SC-5 em trilha separada após ADR-010; SC-3 após SC-2 e SC-4, salvo se `model_recommendation` permanecer opcional.
- SC-1 autorizado apenas para registry/schema e bootstrap/snapshot de leitura com testes; sem gravações padrão nos projetos consumidores. Criação via `init_project` continua opt-in.

Original Next Recommended Action (completed by the reviews and approval below): Target Role `reviewer`, Target Actor `copilot` (ou `codex`) para revisar ADR-009, ADR-010 e `docs/plans/shared-context-and-orchestration.md`. Em seguida, `release-approver` (`human`) decide sobre aprovação e início de SC-1 ou SC-4.

## Revision 2 handoff (Shared Context e orquestração)

- **Actor:** `agy`
- **Role:** `architect` / `planner`
- **Date:** `2026-12-31`
- **Status:** `awaiting_review`

Revisão 2 aplicada aos documentos para endereçar os quatro pontos do parecer `changes_requested` do `copilot`, sem iniciar implementação nem alterar branch, código-fonte, testes ou configurações globais:

1. Leitura vs. reparo explícito: `context bootstrap`, `context snapshot` e `context reconcile` padrão foram especificados como estritamente observacionais (reutilizando `Worktree.find` via `lifecycle.local_worktree` e leitura offline de `lifecycle.inspect_session`), sem chamar `handoff.locked` (que cria `e-ai-handoff.lock`) nem `handoff.reconcile`. Reparos permanecem em operações mutáveis explícitas.
2. Hash determinístico do snapshot: definido em ADR-009 e no plano com prefixo `b"context-snapshot-v1\0"` e JSON canônico, listando exatamente os campos incluídos (incluindo `budget_bytes` e `scope_filter`) e excluindo campos voláteis (`generated_at`, `snapshot_hash` e `warnings`).
3. `base_head_sha` no import: envelope `external-handoff-v1` atualizado para incluir `base_snapshot_hash`, `base_head_sha` e `base_decisions_hash` (opcional na importação), com códigos específicos de conflito (`head_sha_drift`, `snapshot_hash_drift`, `decisions_hash_drift`).
4. Dependência SC-3 / SC-4: `model_recommendation` tornou-se opcional no contrato de exportação (`omitido`/`null` enquanto SC-4 não existir), e o plano registrou a sequência sugerida após o parecer (branch dedicada baseada no `main` atual `9595016`, `docs/context/decisions.json` opcional por projeto, início por SC-1 e seus testes sem gravações padrão, seguido de SC-2; SC-4 e SC-5 em trilha separada após aprovação de ADR-010; SC-3 após SC-2 e SC-4 salvo se `model_recommendation` ficar opcional).

Original Next Recommended Action (completed by the re-review below): Target Role `reviewer`, Target Actor `copilot` para re-revisão da revisão 2 de ADR-009, ADR-010 e `docs/plans/shared-context-and-orchestration.md`. Após aceite, `release-approver` (`human`) confirma branch, caminho canônico, sequência e autorização de SC-1.

## Revision 3 handoff (Shared Context e orquestração)

- **Actor:** `agy`
- **Role:** `architect` / `planner`
- **Date:** `2026-12-31`
- **Status:** `awaiting_review`

Revisão 3 aplicada para esclarecer o limite do leitor de contexto em SC-1 apontado na re-revisão do `copilot`, sem iniciar implementação nem alterar branch, código-fonte, testes ou configurações globais:

- `lifecycle.inspect_session` permanece separado e exclusivo para diagnóstico de encerramento (`session inspect` e `session close`), pois exige `Status: done`, emite `handoff_not_done` para sessões ativas e não expõe `roster`, `active_goal` nem linhas de tarefas abertas.
- `orchestrator/context_store.py` passa a especificar explicitamente o leitor de contexto somente leitura dedicado: `lifecycle.local_worktree` / `state_home` / `check_home` para identidade, `read_handoff_context` para handoffs ativos (incluindo `awaiting_review` e formatos atuais de `Branch / HEAD State`) e `read_runtime_context` imutável (`?mode=ro&immutable=1`, `PRAGMA trusted_schema=OFF`) para `roster`, `open_tasks_summary` (sem `prompt`/`binding`) e contagem de `handoff_sync`.
- Estratégia de testes e critérios de aceite de SC-1 atualizados com fixture obrigatória de handoff ativo `awaiting_review` no formato atual de `Branch / HEAD State`, confirmando ausência de erro ou aviso `handoff_not_done`.

Original Next Recommended Action (completed by the final review below): Target Role `reviewer`, Target Actor `copilot` para confirmar o encerramento do achado de SC-1 na revisão 3 de ADR-009 e `docs/plans/shared-context-and-orchestration.md`. Em seguida, `release-approver` (`human`) decide branch, caminho canônico, sequência e autorização de SC-1.

## Final Independent Review: Shared Context e orquestração

- **Actor:** `copilot`
- **Role:** `reviewer`
- **Date:** `2026-12-31`
- **Branch / HEAD State:** `docs/quickstart-from-project` at `9483eab`; `main` at `9595016`.
- **Verdict:** `review_complete`; the SC-1 read-helper finding is resolved in revision 3. ADR-009 now separates `lifecycle.inspect_session` from the dedicated read-only context readers and specifies coverage for active handoffs.
- **Decision status:** Human approval is still required for branch placement, the canonical consumer-project path, sequencing, and SC-1 implementation authorization. No commit, branch change, or implementation was performed.
- **Verification:** Read revision 3 of ADR-009 and the implementation plan, checked the matching ADR-010 changes, and confirmed `read_handoff_context`, `read_runtime_context`, the active `awaiting_review` fixture, and SC-1 acceptance criteria are specified. Documentation-only review; no tests run.
- **Next Recommended Action (completed by the approval below):** Target Role `release-approver`, Target Actor `human`, to decide the four open items. If SC-1 is authorized, target `implementer` / `test-lead` according to the approved plan.

## Increment SC-1 handoff

- **Actor:** `agy`
- **Role:** `implementer`
- **Date:** `2026-12-31`
- **Branch / HEAD State:** `docs/shared-context-orchestration` at `9595016` (uncommitted local edits)
- **Status:** `awaiting_review`

Implemented SC-1 within the approved scope (registry/schema, read-only bootstrap/snapshot, opt-in `init_project` flag, and focused unit tests). Zero default writes to consumer projects, zero SQLite schema changes, zero guardrail/hook/global-config changes, and zero commits or pushes.

Files created/modified for SC-1:

- `docs/contracts/decision-registry-v1.schema.json`: closed JSON Schema (Draft 2020-12) for per-project `<project>/docs/context/decisions.json`.
- `orchestrator/context_store.py`: stdlib-only read-only context reader (`read_decision_registry`, `read_handoff_context`, `read_runtime_context`), validator (`validate_decision_registry`), defensive redaction (`redact_text`), deterministic domain-separated hash (`compute_snapshot_hash`), and `build_snapshot` / `command`. Never imports or calls `handoff.locked`, `handoff.reconcile`, `handoff.publish`, `Store`, or `lifecycle.inspect_session`.
- `orchestrator/cli.py`: added `context bootstrap` and `context snapshot` (`--budget-bytes`, `--scope`, `--format json|markdown`) executed before `Store` discovery.
- `scripts/init_project.py`: added strictly opt-in `--with-context-registry` (`with_context_registry=False` default).
- `tests/test_context_store.py`: stdlib `unittest` suite covering schema/validation, active `awaiting_review` handoff with annotated `Branch / HEAD State`, branch formats and unborn HEAD, deterministic hashing, budget truncation and scope filtering, zero disk mutation, WAL sidecar refusal, redaction of prompts/bindings/secrets, `GIT_DIR` override rejection, and opt-in `init_project`.

Verification results (after final edit fixing scoped `(?i:...)` flag in `_TOKEN_RE`):

- `python -B -m unittest discover -s tests -p test_context_store.py -v` — 13/13 passed (8.242s).
- `python -B -m unittest discover -s tests -p test_repo_integrity.py -v` — 5/5 passed (0.175s).
- `python -B -m unittest discover -s tests -p test_orchestrator.py -v` — 17/17 passed (6.661s).
- `python -B -m unittest discover -s tests -p test_lifecycle.py -v` — 10/10 passed (15.993s).
- `python -B -m unittest discover -s tests -p test_telemetry.py -v` — 17/17 passed (21.674s).
- `python -B -m orchestrator --project . context snapshot --budget-bytes 4096 --format markdown` — exit 0, parsed active `awaiting_review` handoff and roster cleanly; `.git/e-ai-handoff.lock` absent.
- `git diff --check` — passed (normal CRLF/LF warnings on Windows).

Original Next Recommended Action (completed by the verification below): Target Role `test-lead`, Target Actor `copilot`, to verify SC-1 tests and read-only behavior, followed by independent review (`codex`) and human gate (`release-approver`).

## SC-1 Redaction Fix Handoff

- **Actor:** `agy`
- **Role:** `implementer`
- **Date:** `2026-12-31`
- **Branch / HEAD State:** `docs/shared-context-orchestration` at `9595016` (uncommitted local edits)
- **Status:** `awaiting_review`

Closed the JSON snapshot redaction finding reported by `copilot` (`test-lead`):

- `orchestrator/context_store.py`: added `_redact_decision` to redact `title`, `decision`, `rationale`, `approved_by`, `constraints[]`, and `references[]` via `redact_text`, and applied it in `build_snapshot` when constructing `approved_all` so JSON output, Markdown rendering, and `snapshot_hash` all operate on the redacted entries. Also extended `_ASSIGNMENT_RE` with a trailing `[A-Z0-9_]*` suffix so names like `SECRET_KEY=...` are redacted alongside `API_TOKEN=...`.
- `tests/test_context_store.py`: added `test_approved_decision_fields_redacted_in_json_and_markdown` asserting synthetic secrets (`Bearer`, `API_TOKEN=ghp_...`, `PRIVATE KEY`, `SECRET_KEY=...`) are absent from both JSON and Markdown CLI outputs and replaced with `[REDACTED]` in `approved_decisions[0]`.

Verification results (after final edit):

- `python -B -m unittest discover -s tests -p test_context_store.py -v` — 14/14 passed (7.058s).
- `python -B -m unittest discover -s tests -p test_repo_integrity.py -v` — 5/5 passed (0.151s).
- `python -B -m unittest discover -s tests -p test_orchestrator.py -v` — 17/17 passed (6.738s).
- `python -B -m unittest discover -s tests -p test_lifecycle.py -v` — 10/10 passed (14.703s).
- `python -B -m unittest discover -s tests -p test_telemetry.py -v` — 17/17 passed (18.405s).
- `python -B -m orchestrator --project . context snapshot --budget-bytes 4096 --format markdown` — exit 0, `.git/e-ai-handoff.lock` absent.
- `git diff --check` — passed (normal CRLF/LF warnings on Windows).

Original Next Recommended Action (completed by the verification below): Target Role `test-lead`, Target Actor `copilot`, to rerun the targeted suites and confirm the JSON redaction fix, followed by independent `codex` review and the human release gate.

## SC-1 Test-lead Verification (Copilot)

- **Actor:** `copilot`
- **Role:** `test-lead`
- **Date:** `2026-12-31`
- **Branch / HEAD State:** `docs/shared-context-orchestration` at `9595016` (uncommitted local edits)
- **Verdict:** `changes_requested`; do not hand off to Codex review or release approval until the JSON redaction gap is fixed.
- **Targeted tests:** After removing inherited `GIT_*` variables from each test process, all passed: `test_context_store.py` 13/13, `test_repo_integrity.py` 5/5, `test_orchestrator.py` 17/17, `test_lifecycle.py` 10/10, `test_telemetry.py` 17/17 (62 total). The initial unfiltered run failed closed because the process inherited `GIT_CONFIG_COUNT` and related Git override variables; reruns without those injected variables passed.
- **CLI smoke:** `python -B -m orchestrator --project . context snapshot --budget-bytes 4096 --format markdown` exited 0; output was 1,975 UTF-8 bytes and `.git/e-ai-handoff.lock` was absent. Run with inherited `GIT_*` overrides removed.
- **Finding:** `build_snapshot` places raw `approved_decisions` in the JSON payload, while redaction is applied only during Markdown rendering. A synthetic approved decision containing `API_TOKEN=ghp_<synthetic>` remained present in serialized JSON (`secret_assignment_in_json=True`) though Markdown showed `[REDACTED]`. Redact all decision string fields before including them in the JSON snapshot, or fail closed, and add a regression test covering JSON output.
- **Checks not run:** Full Python suite, CI, E2E, and migrations; SC-1 has no schema migration.
- **Original Next Recommended Action (completed by the re-verification below):** Target Role `implementer`, Target Actor `agy`, to close the redaction finding. Then `copilot` reruns the targeted suites, followed by independent `codex` review and the human release gate.

## SC-1 Test-lead Re-verification (Copilot)

- **Actor:** `copilot`
- **Role:** `test-lead`
- **Date:** `2026-12-31`
- **Branch / HEAD State:** `docs/shared-context-orchestration` at `9595016` (uncommitted local edits)
- **Verdict:** `verified`; the JSON redaction finding is closed. Ready for independent Codex review.
- **Targeted tests:** After removing inherited `GIT_*` variables from each test process: `python -B -m unittest discover -s tests -p test_context_store.py -v` (14/14), `test_repo_integrity.py` (5/5), `test_orchestrator.py` (17/17), `test_lifecycle.py` (10/10), and `test_telemetry.py` (17/17), 63 total passed. The new `test_approved_decision_fields_redacted_in_json_and_markdown` passed.
- **CLI smoke:** `python -B -m orchestrator --project . context snapshot --budget-bytes 4096 --format markdown` exited 0; output was 1,975 UTF-8 bytes and `.git/e-ai-handoff.lock` was absent. Inherited `GIT_*` variables were removed for the process.
- **Diff check:** `git diff --check` passed; Windows reported only CRLF/LF normalization warnings.
- **Checks not run:** Full Python suite, CI, E2E, and migrations; not needed for this scoped SC-1 verification.
- **Next Recommended Action:** Target Role `reviewer`, Target Actor `codex`, for independent review. Then `release-approver` (`human`) decides the release gate.

## SC-1 Test-lead Re-verification after Codex Fixes

- **Actor:** `copilot`
- **Role:** `test-lead`
- **Date:** `2026-12-31`
- **Branch / HEAD State:** `docs/shared-context-orchestration` at `9595016` (uncommitted local edits)
- **Verdict:** `changes_requested`; the two Codex findings are covered by implementation and regression tests, but a further snapshot-redaction gap blocks handoff to Codex.
- **Targeted tests:** After removing inherited `GIT_*` variables from each test process: `test_context_store.py` 16/16, `test_repo_integrity.py` 5/5, `test_orchestrator.py` 17/17, `test_lifecycle.py` 10/10, and `test_telemetry.py` 17/17, 65 total passed. Both new regressions for shared roster roles and sensitive header/roster/runtime values passed.
- **CLI smoke:** `python -B -m orchestrator --project . context snapshot --budget-bytes 4096 --format markdown` exited 0; output was 2,019 UTF-8 bytes and `.git/e-ai-handoff.lock` was absent. Inherited `GIT_*` variables were removed for the process.
- **Finding:** A valid local branch named `TOKEN=synthetic_marker` is returned verbatim as `snapshot["branch"]`; the marker appeared in both serialized JSON and Markdown. Redact or reject sensitive patterns in the Git branch value and add a regression test for both output formats.
- **Diff check:** `git diff --check` passed; Windows emitted only CRLF/LF normalization warnings.
- **Checks not run:** Full Python suite, CI, E2E, and migrations; SC-1 has no schema migration.
- **Next Recommended Action:** Target Role `implementer`, Target Actor `agy`, to close the branch-name redaction finding. Copilot reruns the targeted suites, then Codex performs independent review before the human release gate.

## Human Release Approval

- **Actor:** `human`
- **Role:** `release-approver`
- **Date:** `2026-12-31`
- **Branch:** Approved a dedicated documentation branch. Created `docs/shared-context-orchestration` from `main` at `9595016`; no commit or push performed.
- **Canonical path:** Approved `<project>/docs/context/decisions.json` as the optional per-project registry.
- **Sequence:** Approved SC-1 then SC-2; SC-4 then SC-5 on a separate track after ADR-010 approval; SC-3 after SC-2 and SC-4 unless `model_recommendation` remains optional.
- **SC-1 authorization:** Approved registry/schema and read-only bootstrap/snapshot with focused tests. No default writes to consumer projects; project initialization remains explicit opt-in.
- **Implementation assignment:** `agy` as implementer and `copilot` as test-lead, following the approved plan. Implementation has not started.
- **Next Recommended Action:** Target Role `implementer`, Target Actor `agy`, to start the approved SC-1 slice on a dedicated implementation branch; `copilot` then verifies the focused tests.

## Independent Re-review: Shared Context e orquestração

- **Actor:** `copilot`
- **Role:** `reviewer`
- **Date:** `2026-12-31`
- **Branch / HEAD State:** `docs/quickstart-from-project` at `9483eab`; `main` at `9595016`.
- **Verdict:** `changes_requested` for SC-1 until the read-helper boundary below is clarified. The four findings from the previous review are resolved in ADR-009 and the plan.
- **Finding:** ADR-009 and the plan still cite `lifecycle.inspect_session` as a source for context bootstrap/reconciliation. That function is a session-closure diagnostic: it expects a completed handoff, checks closure-specific Git invariants, returns `handoff_not_done` for an active session, and does not expose the roster or open-task details required by the proposed snapshot. Use `lifecycle.local_worktree` for identity and a dedicated immutable read-only context reader for handoff and SQLite fields, or explicitly separate closure diagnostics from the context output. Add a test using an active `awaiting_review` handoff with the current `Branch / HEAD State` format.
- **Resolved from prior review:** Read-only commands no longer call `handoff.locked` or `handoff.reconcile`; snapshot hashing now specifies canonical inputs and excludes volatile fields; import carries and compares `base_head_sha`; and `model_recommendation` is optional before SC-4.
- **Decision guidance:** The proposed branch, canonical path, and sequencing recommendations remain suitable for the human decision. SC-1 can be authorized once the read-helper semantics are clarified; SC-3 should retain the documented dependency/optional recommendation choice.
- **Verification:** Read revision 2 of ADR-009, ADR-010, and the full plan; checked `lifecycle.local_worktree`, `lifecycle.inspect_session`, and its runtime reader. `git diff --check` passed. No tests run; documentation-only re-review.
- **Next Recommended Action:** Target Role `architect` / `planner`, Target Actor `agy`, to clarify the context reader boundary and acceptance test. Then `release-approver` (`human`) decides branch, canonical path, sequence, and SC-1 authorization.

## Independent Review: Shared Context e orquestração

- **Actor:** `copilot`
- **Role:** `reviewer`
- **Date:** `2026-12-31`
- **Branch / HEAD State:** `docs/quickstart-from-project` at `9483eab`; `main` at `9595016`. The current branch is not an ancestor of `main`; its only branch-specific commit documents the quick-start, while this handoff adds ADRs and a plan for a separate initiative.
- **Verdict:** `changes_requested`; no implementation or release action authorized.
- **Findings:**
  1. **Read-only contract conflicts with reused handoff helpers.** ADR-009 proposes reusing `handoff.locked` for bootstrap/snapshot, but `orchestrator/handoff.py:locked` opens `e-ai-handoff.lock` with `a+b`, creating a file when absent. `handoff.reconcile` can also update/delete pending state and publish `SESSION-CONTEXT.md`. Keep the default context reads and reconciliation report observational; reserve locking and repair for an explicit mutating operation.
  2. **Snapshot hash is underspecified.** The snapshot includes `generated_at` and requires a deterministic `snapshot_hash`, but does not define whether volatile fields are excluded from the canonical hash input. Specify canonicalization and excluded fields before implementation.
  3. **Import cannot check the stated `head_sha` drift.** The export includes `head_sha`, but the import envelope fields omit it while ADR-009 and the plan require checking it. Include the exported base HEAD in the import envelope, or define the local export lookup that binds `base_snapshot_hash` to that HEAD.
  4. **SC-3 has an implicit SC-4 dependency.** Its export includes a model recommendation, while the plan allows SC-4 to run in parallel with SC-1..SC-3 and does not list it as a prerequisite. Make the recommendation optional until the catalog exists, or make SC-4 a dependency for that part of SC-3.
- **Decision guidance for the human:** Keep the ADRs and plan under `docs/adr/` and `docs/plans/`, but prefer a dedicated branch based on current `main`; the present branch is scoped to the quick-start and is behind/divergent from `main`. The project-local `docs/context/decisions.json` path is a sound canonical location, with optional adoption and no consumer-domain data in accelerator `shared/`. Suggested sequencing: SC-1, then SC-2; SC-4 and SC-5 may proceed separately after ADR-010 approval; start SC-3 after SC-2 and SC-4 unless its model recommendation becomes optional. For the first authorized increment, limit scope to SC-1 and its tests, with no default project-file writes.
- **Verification:** Read the proposed ADRs and plan, checked their referenced router, actor, telemetry, handoff, and quota-cache behavior, and compared the current branch with `main`. Documentation-only review; no test suite run.
- **Next Recommended Action:** Target Role `architect` / `planner`, Target Actor `agy`, to resolve the findings and update the proposal. Then `release-approver` (`human`) decides the branch, canonical path, sequence, and first-increment scope. No implementation starts before that approval.

## Increment 6A.2 handoff

Actor: codex · Role: implementer / test-lead · Date: 2026-12-31

The human supplied GitHub App ID 6480968 and installation ID 199809016. Codex created a local Node.js token issuer and PowerShell runner for the authorized read-only check of etgoa/direita-valores-engine PR #1. The issuer uses Node built-ins, reads the known Downloads PEM path only at runtime, requests a token limited to repository ID 1462230876 and read-only contents, metadata, and pull_requests permissions, validates GitHub's response, and pipes the envelope directly to github verify. Codex did not open or use the key or token.

The human ran scripts/verify_github_pr_6a1.ps1 and reported status verified_read_only, github_verified true, repository ID 1462230876, PR 1, topology merge_at_tip, 11 verified reads, local_git_bound true, and single_repo_read_only_verified true. The result leaves authorized, lifecycle_clearance, and bridge_enabled false. After correcting the repository permissions check, targeted tests passed 31/31, the full suite passed 135/135, synthetic qualification returned local_pass, and git diff --check passed.

The human approved beginning 6A.2 and preparing public docs and a local release candidate. The config-driven issuer takes local non-secret target metadata from a JSON file under LOCALAPPDATA, while the key remains at a caller-specified absolute path outside Git. It requests one repository and fixed read-only permissions. Added a Jekyll Pages source in docs/, a generic start/session/security/read guide, and a read-only Linux/Windows CI workflow. No Pages setting or publish was changed.

The first PR CI attempt exposed Windows-path assumptions in a Node test and hosted Windows DACL incompatibilities. CI was adjusted to run the full Python suite on Linux and GitHub read tests on Windows. The human pushed the fix, CI passed on both runners, and PR #1 was merged as b647f88. The human selected main/docs in Pages settings. Read-only probes returned HTTP 200 for the site root, quick-start, and GitHub-read pages. Local tests passed: Python 135/135, GitHub read 31/31, Node config 4/4, and synthetic qualification local_pass. The configurable issuer was not run against a second target. Lifecycle clearance and 6B remain disabled.

Next Recommended Action: use the current main checkout to start project sessions. For another GitHub read target, configure a separate one-repository App installation and local config, then qualify it before use. Pages is public at https://etgoa.github.io/e-ai-accelerator/.

## Increment 6A.1 handoff

Actor: agy · Role: implementer · Date: 2026-12-30

Implemented 6A.1 locally using file read and edit tools only. No shell, terminal, Git, network, credential, or global configuration calls ran in this session. Verification is pending Codex execution.

Files changed:

- `orchestrator/github_read.py`: preserved synthetic `github qualify` constants and `verify()`. Added `TargetSpec`, `parse_repo_name`, `require_sha`, `validate_branch`, `validate_target`, `check_read_only_permissions`, `check_repository`, `check_installation_scope`, `check_pull_for_target`, `check_comparison`, and `verify_target` (11 reads covering scope, read-only permissions, refs, commit, PR, comparison, and drift rechecks). Supports `merge_at_tip` and `merge_plus_one`.
- `orchestrator/github_live.py`: added fixed `https://api.github.com` GET transport using `curl -q`, `--proto =https`, `--no-location`, `--max-redirs 0`, `--noproxy *`, `--retry 0`, clean child environment, bounded stdout, timeout watchdog, `X-OAuth-Scopes` rejection, `rel="next"` `Link` rejection on scope and compare routes, non-TTY bounded stdin GitHub App installation envelope validation (`parse_auth_envelope`, `read_auth_stdin`), local Git binding (`parse_github_remote`, `bind_local_git`, `verify_local_graph`), and `verify_live`. Keeps `authorized`, `lifecycle_clearance`, and `bridge_enabled` set to `false`.
- `orchestrator/cli.py`: preserved `github qualify` with zero arguments and added `github verify` requiring `--repo`, `--repo-id`, `--pr`, `--source`, `--base`, and `--auth-stdin` (optional `--remote`, default `origin`). No host, URL, token, TLS override, or apply flags exist. Runs before `Store` discovery.
- `tests/test_github_read.py`: preserved `ContractTests` and `LoopbackTests`. Added synthetic tests in `MergeAtTipAndScopeContractTests`, `ExternalAuthTests`, `FixedTransportTests`, `LocalGitBindingTests`, and `LiveHeaderLoopbackTests`. No real repository names, IDs, or SHAs appear in code or tests.
- `orchestrator/README.md`, `docs/adr/008-github-read.md`, `docs/plans/session-lifecycle.md`: documented `github verify`, external provider requirements, supported topologies, and remaining limits.

Verification status: pending. Codex must execute unit tests, loopback tests, `github qualify`, and `git diff --check`.

Remaining limits:

- GitHub REST responses for `/installation/repositories` and `/repos/{owner}/{repo}` do not expose non-Git fine-grained scopes such as `issues: write`, so external issuer enforcement remains required.
- Classic PATs, fine-grained PATs, `gh` sessions, and connector credentials fail closed.
- Squash, rebase, fast-forward, octopus, `merge_plus_two` or longer histories, deleted branches, and paginated comparisons fail closed.
- No live GitHub call, commit, push, PR action, or 6B change occurred.

Next Recommended Action: Codex to execute verification and inspect the diff before any live 6A recheck or commit.

## 6A.1 Codex verification

Actor: codex · Role: test-lead · Date: 2026-12-30

Resolved the reported local failures: malformed duplicate-key JSON now maps to the auth/response boundary error codes; the external auth envelope is validated before local worktree discovery; the synthetic `merge_at_tip` Git fixture now matches the one-commit comparison topology while leaving strict local graph checks intact. The local drift report and CLI rejection behavior now pass.

Verification:

- `python -B -m unittest discover -s tests -p test_github_read.py -v` — 31/31 passed.
- `python -B -m unittest discover -s tests` — 135/135 passed.
- `python -B -m orchestrator github qualify` — `local_pass`, 9 verified reads, 15 redirects blocked, 0 redirected requests.
- `git diff --check` — passed.

The tests were run with shell-injected `GIT_CONFIG_*` variables removed for the child process; production code continues to reject Git configuration overrides. Diff review found no additional local blocker. No real GitHub request was made. Live 6A requalification still requires an external repository-scoped read-only credential issuer; no lifecycle clearance or 6B authorization is implied.

Next Recommended Action: Human to assess 6A.1 local completion; Codex to perform live requalification only after the external read-only issuer is available and separately authorized.

## Live 6A evidence

Actor: codex · Role: test-lead · Date: 2026-12-30

The human authorized read-only 6A for etgoa/direita-valores-engine PR #1. GitHub connector reads confirmed private repository 1462230876 by name and ID, archived false, and a closed PR merged at 2026-12-30T02:14:40Z. Local origin matched. Repeated branch lookups resolved fix/p3-storefront-fixtures to 2de2bc8 and main to 0f87fb2. GitHub compare returned ahead 1, behind 0, total 1. Local git --no-replace-objects rev-list --parents 2de2bc8..0f87fb2 returned only 0f87fb2 with parents 23639ff and 2de2bc8, matching PR base and head. Local merge-base matched the remote comparison at 2de2bc8. No remote writes or target checkout changes.

Partial result only. Repository permissions included admin and push. Connector credential restrictions and HTTP redirect controls were not independently verifiable. The connector omitted raw REST flags and exact ref objects. The local fixture expects three commits and cannot qualify this one-commit comparison. No lifecycle clearance.

Next Recommended Action — qualify a repository-scoped read-only provider and fixed-host transport, then test the merge-at-tip case before rerunning 6A. Keep 6B disabled.

## Recovery checkpoint

Actor: codex · Role: test-lead · Date: 2026-12-30

After crash recovery, the 14 GitHub read tests passed and github qualify returned local_pass (9 reads, 15 redirects blocked, zero redirected requests). The staged diff passed git diff --cached --check. Checkpoint ee691c5 captured 27 files. git status -sb showed a clean main ahead 4 immediately afterward. No push or external qualification occurred.

The human approved live read-only 6A for an explicitly named private target. Next Recommended Action — obtain the authorized repository and merged PR, then verify local binding, transport and credential scope before live checks. The existing verifier accepts only a synthetic history.

## Previous local qualification

Actor: codex · Role: test-lead · Date: 2026-12-30

The human authorized only local tests for 6A and confirmed AGY review via agy --print with sanitized technical excerpts. No real GitHub repository, PR, profile credential or publication was used by the qualification. See ADR-008 and orchestrator/README.md.

### Review record

Codex initiated four non-interactive AGY 1.6.6 invocations directly from the terminal. These were separate reviewer prompts and responses, outside the orchestrator. Codex asked for analysis without tools or edits and applied the changes locally. No claim of sandbox enforcement or token usage measurement.

1. ADR-008 draft. AGY requested explicit loopback isolation, curl limits, child environment and REST bindings.
2. ADR-008 local revision. AGY approved with SAN and merge-base checks.
3. Sanitized transport and REST excerpts. AGY requested distinct merge and base evidence and verification of the last comparison commit.
4. Sanitized PR and comparison excerpts. AGY approved the synthetic scope. The last TLS review relied on reported results. AGY did not run the suite.

### Execution

- python -B -m unittest discover -s tests passed 118/118 in 137.888 seconds on Windows.
- python -B -m orchestrator github qualify returned local_pass with curl 8.23.0, nine synthetic HTTPS reads and 15 refused redirects without a second request. Both github_verified and authorized were false.
- python -B -m unittest discover -s tests -p test_github_read.py -v passed the initial 13 tests. The final targeted run without -v passed 14/14 after adding merge and tip evidence.
- git diff --check passed with line-ending warnings. main at d667435, ahead 3, one worktree. No release or guardrail change.

Open limits include external authentication, repository binding, live permissions and additional history shapes. No production transport was added.

Next Recommended Action — human (release-approver) to decide whether to authorize a future real read-only qualification for a named private target. Publication and 6B remain separate.

## Increment 5 handoff

Actor: codex · Role: test-lead · Date: 2026-12-30

The human authorized increment 5, a read-only assessment. Codex added worktree identity and eligibility, a five-minute recheck, documentation and tests. Only the repository copy of the handoff skill changed. A human retains the external temporary register and single-use approval record. The CLI never authorizes or performs removal.

The first AGY call timed out. AGY then requested explicit submodule checks, missing tracking classification and canonical upstream comparison. Codex addressed all three. AGY approved the corrections.

- python -B -m unittest discover -s tests -v passed 104/104 in 129.406 seconds on Windows, including 16 eligibility tests.
- python -B -m orchestrator worktree eligibility --base main --target . --registration invalid returned 2, primary_protected, authorized false, keep_worktree.
- git diff --check passed with line-ending warnings. One worktree on main at d667435, ahead 3 and behind 0. All edits remain local.

Only previously registered linked trees with verified local bare upstream evidence and no PR qualify for human review. The recheck digest is unsigned and no lock persists after the report. No automated removal, publication or release was authorized.

Next Recommended Action — human (release-approver) to decide whether to authorize a separate increment 6 transport qualification. No real network publication without specific approval.

## Increment 4 handoff

Actor: codex · Role: test-lead · Date: 2026-12-30

The human authorized increment 4. Codex added session close and session rescue, private external archives, v2 reservations and receipts, terminal events, recovery and explicit successor runs. See orchestrator/README.md. The real project was only previewed. No real session was closed or migrated.

AGY requested stronger update guards, protected directory DACLs, proof of successor compatibility, earlier home checks and crash recovery. Follow-up addressed the remaining runtime file race and rescue with an empty home. Final AGY verdict approved.

- python -B -m unittest discover -s tests passed 88/88 in 101.449 seconds on Windows, including 12 archive tests with disposable local repositories.
- python -B -m orchestrator session close returned 2, private_runtime_required, keep_worktree. No application on this checkout.
- git diff --check passed with line-ending warnings. One worktree on main at d667435, three commits ahead of origin/main. No guardrail, hook or release changes.

Closure currently requires operator-confirmed shutdown, no applicable PR, a trusted private home and direct proof from a local bare upstream. GitHub remotes remain blocked. Rescue only copies the handoff. A separate runtime recovery confirmation may precede reconciliation.

Next Recommended Action — human (release-approver) to decide whether to authorize increment 5, a worktree eligibility report only. No removal, live publishing or release authorized.

## Increment 3 handoff

Actor: codex · Role: test-lead · Date: 2026-12-30

The human authorized increment 3 only. Codex added bridge preview and bridge simulate in orchestrator/github_bridge.py and cli.py, documented examples and covered the synthetic contract in tests/test_github_bridge.py. The simulator uses only built-in fixtures, an in-memory queue and virtual time. No project telemetry or external transport is connected.

AGY approved the synthetic scope with no blockers. Codex applied the optional explicit action check. A real client still requires separate authentication and redirect evidence before any network activation.

- python -B -m unittest discover -s tests -p test_github_bridge.py passed 11/11.
- python -B -m unittest discover -s tests passed 76/76 in 32.052 seconds.
- PowerShell bridge preview --budget 12 produced nine messages. Simulations produced eight new posts for duplicate, zero for public and redirect-same-host, three offline attempts and manual_review after one uncertain post. All were synthetic.
- git diff --check passed. No hook, guardrail or release changes.

Next Recommended Action — human (release-approver) to decide whether to authorize increment 4, external archiving and safe session closure. Neither cleanup nor live publication is authorized.

## Increment 2 handoff

Actor: codex · Role: test-lead · Date: 2026-12-30

The human authorized increment 2. Codex implemented local opt-in telemetry, run and participant identity, guarded SQLite adoption with backup, the v1 event contract and tests. See orchestrator/README.md for operator steps. No real project was migrated.

AGY returned changes_requested on attribution, opt-in isolation, roster consistency, backup failure handling and retry validation. Codex addressed all five and added regression tests. AGY approved increment 2. Codex removed one redundant conditional noted in the final review.

- python -B -m unittest discover -s tests -p test_telemetry.py passed 17/17.
- python -B -m unittest discover -s tests passed 65/65 in 34.709 seconds, no skips.
- A separate-process CLI smoke test in a disposable home produced six ordered facts from adoption through task completion. Repeating one progress request returned the original ID. Zero quarantined facts.
- git diff --check passed. git worktree list showed one tree on main at d667435. HEAD...@{upstream} counts were 3 and 0. All edits remain local.

Open limits include operator-confirmed client shutdown, a private state directory and one state home per repository. The roster identifies assigned responsibility, not authenticated authorship. No external transport, closure or removal was added.

Next Recommended Action — human (release-approver) to decide whether to authorize increment 3, an offline simulator with synthetic events only.

## Increment 1 handoff

Actor: codex · Role: test-lead · Date: 2026-12-30

AGY approved ADR-007 revision 3 for local work and recommended the revised sequence in docs/plans/session-lifecycle.md. Human conditional authorization covered only offline inspection. Codex implemented session inspect before Store, added an optional reader to Worktree.find, documented usage and added tests.

AGY implementation review initially requested changes. Codex applied offline Git settings to both identity checks, required a branch-bound SHA and tested legacy CLI integration, including Windows encoding differences. AGY final verdict **approved**, no remaining blockers for trusted local repositories.

- python -B -m unittest discover -s tests -p test_lifecycle.py passed 10/10.
- python -B -m unittest discover -s tests passed 48/48, no skips.
- python -B -m orchestrator session inspect returned 3, indeterminate, keep_worktree, main d667435, ahead 3 and behind 0. No default runtime, fresh remote proof or participant verification.
- git diff --check passed. One worktree. No guardrail, hook or release changes.

Next Recommended Action — human (release-approver) to decide whether to authorize local telemetry with session identity and migration tests. No real transport, closure or cleanup authorized.

## Earlier planning handoff

Actor: codex · Role: planner · Date: 2026-12-30

Plan only. See docs/adr/007-session-lifecycle.md and docs/plans/session-lifecycle.md. git status -sb showed main ahead 3 after switching from fix/agy-windows-hooks-and-prose-review at the same SHA. git worktree list showed one tree. git ls-remote confirmed origin/main at 187c7ad. No runtime tests or release actions.

AGY returned changes_requested on drafts 1 and 2. Draft 3 separates live transport from local acceptance and details trigger rollback. git diff --check passed.

Next Recommended Action — agy (reviewer) to verify revision 3, especially legacy writes and HTTP redirects. Human approval required before implementation. Retention and publication budgets remain open.

## Previous goal and handoffs

Design and validate the v1 architecture for **`e-ai-accelerator`** — a full-stack end-to-end software-house multi-agent operating model (`agy`, `codex`, extensible `copilot`) covering TypeScript/React/Next.js/Node.js, Python/FastAPI/AI, PostgreSQL/Supabase/SQLite migrations, and Docker/GitHub Actions CI-CD, with zero ABAP/SAP ADT dependencies.

## Completed in Last Turn

- Inspected local Windows 11 ARM64 environment (`agy 1.5.23`, `codex-cli 0.173.0`, Python 3.12, Node/npm, Git) and verified existing `~/.gemini/config/mcp_config.json` and `~/.codex/config.toml` must remain untouched.
- Bootstrapped `.gitignore`, `README.md`, `AGENTS.md`, `SESSION-CONTEXT.md`, and `docs/plans/v1-implementation-plan.md`.
- Revised [docs/plans/v1-implementation-plan.md](./docs/plans/v1-implementation-plan.md) to **`v1.1`** addressing all 5 areas of Codex's `changes_requested` review:
  1. **Codex hooks & trust:** Updated `codex/hooks.json.template` to `rust-v0.173.0` wrapper schema (`hooks` top-level object, `^Bash$`, `commandWindows` with `& ...; exit $LASTEXITCODE`, `onFailure: "block"`), moved ownership/hash tracking to external `manifest.json` preserving group/handler indices, scoped `config.toml` untouched to installer writes, and added preflight hook-trust + script-hash verification.
  2. **Skills & AGENTS.md:** Targeted OS-user `~/.agents/skills/e-ai-*` (avoiding deprecated `~/.codex/skills/`), enforced no repo-duplicate overrides, and documented cumulative 32,768-byte project `AGENTS.md` budget.
  3. **Headless approval & guardrail parity:** Mapped `requires_approval` to Codex `exit 2` / `permissionDecision: "deny"` (no bare `ask`/`allow`), added bound out-of-process `awaiting_human` approval `(task_id, attempt_id, action, destination)`, blocked all autonomous `origin` pushes, restricted `guardrails.jsonl` to metadata-only/redacted records, and required live AGY fixture verification.
  4. **Windows capability gating & exec verification:** Added `doctor --verify-windows-dispatch` probe, `--mode assist` fallback when `workspace-write` cannot enforce on Windows, `shell=False` native binary execution, concurrent `stdout`/`stderr` draining, process-tree termination, and JSONL/`stderr`/artifact result validation (never trusting exit `0` or `-o` alone).
  5. **Worktree & handoff concurrency:** Keyed SQLite DB by canonical common Git dir and handoff files by private Git dir/worktree root, handled detached/unborn HEAD, added sidecar locks + SHA-256 revision conflict checks + Windows sharing-violation retries, and added transactional `(attempt_id, lease_expires_at)` + crash reconciliation.
- Revised [docs/plans/v1-implementation-plan.md](./docs/plans/v1-implementation-plan.md) to **`v1.2`** resolving all 4 remaining blockers from `Re-Review Findings (Codex)`:
  1. **Trusted-hook install, rollback & Windows shell safety (§§5, 7):** Tail-append managed hook groups, warn on definition hash changes requiring `/hooks` re-trust, refuse `restore` if removing managed groups would shift unrelated user hook indices (unless `--force-reindex`), query live `hooks/list` in dispatch preflight, escape apostrophes (`''`) in `commandWindows`, and refuse launch on unsupported Windows shells (`cmd.exe`).
  2. **Non-shell routes, structured approval & fulfillment (§§4, 8):** Added explicit Tool-Route Enforcement Matrix (AGY vs. Codex `^Bash$`, native sandbox + baseline diff for file tools, disabled MCP writes in headless Codex), added restricted-permission attempt-correlated `requires_approval` sidecar distinct from permanent `deny`, and split human approval into `awaiting_human` -> `approved_pending_execution` -> `done` (human external confirmation or single-use executor fulfillment + verification, keeping `origin` push permanently denied to automated executors).
  3. **Context-bound Windows capability gating & positive enforcement (§§7–8):** Bound `capabilities.json` (both `read-only` and `workspace-write`) to full effective dispatch context fingerprints, required positive per-attempt `SessionStart` + `PreToolUse` enforcement receipts (`E_AI_ORCH_ATTEMPT_ID`) / `hook/completed`, and verified workspace artifacts against pre-attempt baselines.
  4. **Recoverable worktree synchronization & lease fencing (§§8–9):** Added `(attempt_id, fencing_token)` DB + handoff fencing, live-process containment (`owner_pid` + `process_start_time`) before stale-lease takeover, 3-way durable `pending_handoff_sync` reconciliation (`expected_old_hash` vs. `intended_new_hash` vs. `conflict`), and test cases for late publish, stale live worker, and post-replace crash recovery.
- Revised [docs/plans/v1-implementation-plan.md](./docs/plans/v1-implementation-plan.md) to **`v1.3`** resolving the remaining gaps from `Re-Review #2 Findings (Codex)`:
  1. **Coordinate definition-hash verification (§7):** Added explicit SHA-256 definition verification at recorded `(event, group_index, handler_index)` before updating/removing managed hook groups.
  2. **Pre-execution controls & verified tool inventory (§§4, 7, 8):** Replaced post-attempt diff gap claims with verified pre-execution controls (`network_access=false` denial probe, live `codex app-server` tool/MCP inventory refusal for write-capable/external MCPs, worktree secret-file pre-scan, and explicit `read_isolated` out-of-tree sentinel probe disallowing unattended headless exec when same-user profile reads are not blocked).
  3. **Trusted engine-originated enforcement channel (§§4, 7, 8):** Removed tool-writable `E_AI_ORCH_*` receipt/request file paths; switched managed headless Codex dispatch to parent-child `codex app-server` RPC binding `hook/completed` and `[E-AI-APPROVAL-REQUIRED ...]` structured reasons solely to `(thread_id, turn_id)` and the verified `PreToolUse` handler key (plus negative forgery tests).
  4. **Fenced post-expiry reconciliation & serialized worktree lock (§§8–9):** Serialized normal publication and `handoff reconcile` under `.SESSION-CONTEXT.md.lock`, gave `handoff reconcile` its own SQLite fenced recovery claim `(recovery_owner_id, recovery_fencing_token)` + CAS after confirming old worker tree death, and added tests for post-expiry pre/post-replace crashes and paused-publisher fencing.
- Revised [docs/plans/v1-implementation-plan.md](./docs/plans/v1-implementation-plan.md) to **`v1.4`** resolving the remaining blockers and polish items from `Re-Review #3 Findings (Codex)`:
  1. **Sibling-handler protection on rollback (§§7, 9):** Before deleting a whole hook group during `restore`, verifies every handler in that group is manifest-owned (preserving user-added sibling handlers), with a dedicated rollback test fixture.
  2. **Unconditional fail-closed read isolation + thread-pinned MCP & non-MCP route verification (§§4, 7, 8, 9):** Removed non-sensitive-repo carve-outs; unattended headless dispatch unconditionally requires verified `read_isolated == true` OR verified `credential_free_context == true`. Preflight paginates `mcpServerStatus/list` by `threadId` (`nextCursor`), disables non-MCP plugins/routes (`browser`, `computer-use`, `web_search`, etc.), and refuses dispatch whenever their absence cannot be positively established on that thread.
  3. **Unambiguous `HookRunSummary` attribution & strict decision-bearing status (§§4, 8, 9):** Replaced the nonexistent `hooks/list` `key` field with `HookRunSummary` mapping `(id, eventName, sourcePath, displayOrder, status)` resolved on the same thread, enforced unique run `id` + 1-to-1 ordered shell-call pairing + verified successful `SessionStart` + decision-bearing `PreToolUse` statuses, and added negative tests for wrong handler, wrong call/thread, and failed startup.
  4. **Paused-publisher lock distinction (§9):** Added separate test cases for publishers paused *before* `.SESSION-CONTEXT.md.lock` vs. *while holding* `.SESSION-CONTEXT.md.lock`.
- Revised [docs/plans/v1-implementation-plan.md](./docs/plans/v1-implementation-plan.md) to **`v1.5`** resolving the single remaining Item 3 blocker from `Re-Review #4 Findings (Codex)`:
  1. **Exact version-pinned `tool_use_id` attribution (§§4, 8, 9):** Removed all ordered-pairing logic; required exact version-pinned matching between the `tool_use_id` suffix parsed from `PreToolUse` `HookRunSummary.id` (`rust-v0.173.0` `events/common.rs`) and the engine's authoritative call ID on that `(threadId, turnId)` (covering allowed and blocked calls), refusing unparseable/unmatched calls with zero approval requests emitted, and adding tests for equal-count wrong-call substitution and reversed completion order.
  2. **Pre-thread override ordering (§8):** Explicitly applies runtime overrides before thread creation (or re-verifies the final thread after any config change and before its first turn), keeping `--mode assist` active until live disposable-fixture qualification succeeds.
- **Implemented Phase 1 (Core Accelerator) per `v1.5`:**
  - `shared/`: `ENGINEERING_PLAYBOOK.md`, `ROLES_AND_HANDOFFS.md`, `FULLSTACK_KNOWLEDGE_BASE.md`, `DOMAIN_INDEX.md`, `MCP_REGISTRY.md`, `MEMORY.md`, `DECISIONS.md` (ADR-001..ADR-005), `BUDGET.md`, `TEAM_MEMORY.md`, `personal/.gitkeep`.
  - `skills/e-ai-*`: 6 canonical `SKILL.md` bundles (`e-ai-session-handoff`, `e-ai-architecture-review`, `e-ai-fullstack-implement`, `e-ai-test-and-verify`, `e-ai-pr-release-gate`, `e-ai-project-bootstrap`).
  - `guardrails/`: `policy.json`, `core.py` (metadata-only `guardrails.jsonl`, `action_hash`, all `origin` pushes denied), `adapters.py` (AGY camelCase JSON + Codex `rust-v0.173.0` wire contracts), `attribution.py` (exact version-pinned `tool_use_id` `HookRunSummary` verifier).
  - `agy/` & `codex/`: native AGY plugin (`plugin.json`, `rules/AGENTS.md.template`, plugin-root `hooks.json.template`, `hooks/run_hook.py`) and Codex assets (`AGENTS.md.template`, `rust-v0.173.0` `hooks.json.template` with `commandWindows` apostrophe escaping + `onFailure: "block"`, `hooks/run_hook.py`, `MCP_SETUP.md`).
  - `templates/project/` & `scripts/`: `AGENTS.md.template`, `SESSION-CONTEXT.md.template`, `init_project.py` (traversal-safe, safe merge, `.gitignore` audit), `init-project.ps1`, `init-project.sh`.
  - `onboarding/`: `installer.py` (isolated `--home` support, backups, coordinate + definition-hash + sibling-handler-safe `restore`, `~/.agents/skills/` target, `config.toml` untouched, `doctor --report`), `setup/update/restore/setup-orchestrator` (`.ps1` & `.sh`), `README.md`.
  - `tests/`: `test_guardrails.py`, `test_installer.py`, `test_repo_integrity.py` — **`python -m unittest discover -s tests -v`: Ran 16 tests in 1.008s, OK**.
- Verified `python onboarding/installer.py install --dry-run` (exit 0) and `python onboarding/installer.py doctor --report` (exit 0, noted `.\onboarding\setup.ps1` blocked by local PowerShell execution policy and `windows_shell` reports WindowsApps `pwsh.EXE`). Zero live files in `~/.gemini/`, `~/.codex/`, or `~/.agents/` were modified.
- **Applied all 3 Phase 1 hardening fixes per Codex's Phase 1 findings:**
  1. `onboarding/installer.py`: replaced wholesale `shutil.rmtree` with per-file manifest ownership (`_collect_skill_files`, `_sync_managed_files`, `_remove_managed_files`) for `skills/e-ai-*` and `agy/plugin/` (refusing pre-existing unmanaged or externally modified files, preserving user-added sibling files inside plugin/skill dirs on `restore`), and fixed `doctor --verify-windows-dispatch` to import from `--root` (`acc_root`).
  2. `guardrails/core.py` & `guardrails/adapters.py`: updated `format_approval_marker` to require a full 64-char SHA-256 `action_hash` and validated `^[A-Za-z0-9_.:-]{1,96}$` tokens, and restricted `_normalize_destination` so raw URLs/credentials/paths are never echoed (`git:remote` fallback).
  3. `guardrails/attribution.py`: consolidated onto the live `codex-cli 0.173.0` wire format (`pre-tool-use:<displayOrder>:<sourcePath>:<tool_use_id>`, `sessionStart`/`preToolUse`, `run.entries` feedback, `rawResponseItem/completed` call IDs, full 64-char marker validation).
  4. `tests/test_installer.py` & `tests/test_guardrails.py`: added per-file ownership/conflict/preservation tests and live-wire attribution/sanitization tests (`32/32` tests passing).

## Next Recommended Action

- **Target Role:** `release-approver`
- **Target Actor:** `human`
- **Action:** v1 (Core Accelerator + Assist-Mode Orchestrator) is `review_complete` (`37/37` tests passing; zero live `~/.gemini`, `~/.codex`, or `~/.agents` mutations). Ready for human release-gate actions:
  1. Configure git `user.name` / `user.email`, commit the v1 baseline on `main` (and push/open PR on `etgoa/e-ai-accelerator` when ready).
  2. When ready to install globally, run `python onboarding/installer.py install --root "C:\Users\Thiago Oliveira\git\e-ai-accelerator"` and run `/hooks` inside Codex CLI to trust the managed hooks.
  3. Keep `--mode assist` as the active default; schedule unattended headless dispatch (production-context app-server dispatch, active worker-tree takeover, registered single-use executor, ancestor symlink/junction installer containment, and live AGY hook fixtures) as a future Phase 3 / v1.1 milestone.

---


## Review Findings (Codex)

- **Actor:** `codex`
- **Role:** `reviewer`
- **Date:** `2026-12-03`
- **Verdict:** `changes_requested`. Revise the hook trust and approval design and qualify Windows dispatch before implementation.
- **Evidence:** Ran the installed `codex-cli 0.173.0` on Windows ARM64 with a disposable `CODEX_HOME`, a Git fixture with spaces in its path, and a loopback Responses API fixture that supplied a harmless tool call. No live Codex or AGY configuration was changed or credentials used. Version-specific source references below use the `rust-v0.173.0` tag at `1920a2494b8717bb64337a9b49a3fac4af586109`.

### 1. Codex hooks and trust

- The installed app server's `hooks/list` parsed the fixture `$CODEX_HOME/hooks.json` and reported all four handlers as enabled and untrusted, with per-handler keys and SHA-256 hashes. The file shape is `{"hooks":{"SessionStart":[{"matcher":"startup","hooks":[{"type":"command","command":"…"}]}],"PreToolUse":[{"matcher":"^Bash$","hooks":[{"type":"command","command":"…"}]}],"Stop":[{"hooks":[{"type":"command","command":"…"}]}]}}`. Optional top-level `description` is supported. Event names sit inside `hooks`. Avoid custom tag fields and use an external ownership manifest. Preserve group and handler positions where possible because indices contribute to trust keys. Use `commandWindows` for Windows-specific launch syntax. Hooks use the session shell when available. With no session shell, the Windows fallback is `%COMSPEC% /C` or `cmd.exe`. On this host, a quoted executable without the PowerShell call operator failed. A `commandWindows` invocation with `&` and `exit $LASTEXITCODE` worked with spaces in all paths. [File schema](https://github.com/openai/codex/blob/rust-v0.173.0/codex-rs/config/src/hook_config.rs) · [Handler schema](https://github.com/openai/codex/blob/rust-v0.173.0/codex-rs/protocol/src/hooks.rs)
- The Windows fixture matched `^Bash$` for `exec_command` and skipped the competing raw-name matcher. Use a case-sensitive regex such as `^Bash$`. The raw names `shell`, `shell_command`, and `exec_command` do not match that hook name. `SessionStart` matches sources such as `startup` and `resume`. Omit a matcher for `Stop`. [Tool naming](https://github.com/openai/codex/blob/rust-v0.173.0/codex-rs/core/src/tools/hook_names.rs) · [Unified exec mapping](https://github.com/openai/codex/blob/rust-v0.173.0/codex-rs/core/src/tools/handlers/unified_exec/exec_command.rs)
- Stdin has `session_id`, `transcript_path` (nullable), `cwd`, `hook_event_name`, `model`, and `permission_mode` for all three. `SessionStart` adds `source`. `PreToolUse` adds `turn_id`, `tool_name`, `tool_input`, `tool_use_id`, and optional `agent_id` and `agent_type`. `Stop` adds `turn_id`, `stop_hook_active`, and nullable `last_assistant_message`. The live fixture captured all three event shapes with the shell text in `tool_input.command` and no optional agent fields. Decode `tool_input` by tool and treat it and transcripts as sensitive. [Wire structs](https://github.com/openai/codex/blob/rust-v0.173.0/codex-rs/hooks/src/schema.rs)
- The trusted app-server fixture confirmed both plain-text and JSON startup context, exit 2 with stderr and exit 0 with JSON for tool denial and stop continuation, and a second stop callback with `stop_hook_active: true`. A launch-command failure with `onFailure: "block"` blocked startup, while the turn still reported completed. For synchronous, trusted hooks, exit 0 with no output is neutral. `PreToolUse` can exit 2 with a nonempty stderr reason or exit 0 with JSON `hookSpecificOutput` containing `hookEventName: "PreToolUse"`, `permissionDecision: "deny"`, and nonempty `permissionDecisionReason`. Bare `ask` and bare `allow` are unsupported by that event. `Stop` exit 2 with a nonempty stderr prompt, or exit 0 with `{"decision":"block","reason":"…"}`, asks Codex to continue the turn. Check `stop_hook_active` and bound retries. `SessionStart` exit 0 accepts plain-text context or JSON `hookSpecificOutput.additionalContext`. Exit 2 is a failure there. Use `onFailure: "block"` where supported for enforcement hooks and verify failures separately from missing or untrusted hooks. [PreToolUse](https://github.com/openai/codex/blob/rust-v0.173.0/codex-rs/hooks/src/events/pre_tool_use.rs) · [Stop](https://github.com/openai/codex/blob/rust-v0.173.0/codex-rs/hooks/src/events/stop.rs) · [Output parser](https://github.com/openai/codex/blob/rust-v0.173.0/codex-rs/hooks/src/engine/output_parser.rs)
- `/hooks` is the interactive review and enable/disable surface. The tagged TUI writes trust hashes under `hooks.state` in user config. Applying the same state in the disposable home changed the installed app-server listing to trusted and the hooks executed with trust enforcement active. The interactive screen was source-reviewed. Scope “config.toml untouched” to installer writes and document the user-driven Codex trust write. Project trust and hook trust are separate. New or modified hooks may be skipped. Headless dispatch must check required handlers are installed, enabled and trusted, then refuse dispatch if any are missing. Do not ship a hook-trust bypass. Treat executable/script integrity as a separate manifest check. [Official hook guide](https://developers.openai.com/codex/hooks) · [TUI trust writes](https://github.com/openai/codex/blob/rust-v0.173.0/codex-rs/tui/src/hooks_rpc.rs)

### 2. Skill discovery and configuration

- The actual provider input showed two `collision-probe` skills with distinct descriptions from `$CODEX_HOME/skills` and repo `.agents/skills` in the same catalog, with zero skill config entries. Same names do not imply override. Use unique stable names and test physical-path duplicates separately. The tagged loader resolves deprecated `$CODEX_HOME/skills`, then OS-user `~/.agents/skills` within the user layer, with repo `.agents/skills` roots added separately along the repo-to-cwd chain. It deduplicates roots by path. Prefer the supported OS-user location for new installs. Respect existing path-based disable settings and leave user TOML alone. The OS-user directory is distinct from `CODEX_HOME` and was source-verified only to avoid adding a skill to the live profile. [Discovery roots](https://github.com/openai/codex/blob/rust-v0.173.0/codex-rs/ext/skills/src/host_roots.rs)

### 3. AGENTS.md precedence and byte budget

- The actual prompt contained global guidance, repo-root guidance and nested guidance in that order when dispatched with the nested cwd. The nested `AGENTS.override.md` suppressed same-directory `AGENTS.md`. The tagged loader prefers a nonempty global override as well. Project lookup walks root to cwd and considers configured fallback filenames after the override and regular file. Dispatching at root does not preload every subtree's guidance. Explicitly untrusted projects skip project guidance in the tagged loader.
- The CLI reported truncating a 32,782-byte root file to **32,768 bytes** and skipping nested guidance when the budget was exhausted. Global guidance still appeared and the CLI explicitly reported that the limit applies only to project files. Keep the repository's <4 KB authoring convention and describe the default as a configurable cumulative project-file budget, with global and thread guidance separate. [Project loader](https://github.com/openai/codex/blob/rust-v0.173.0/codex-rs/core/src/agents_md.rs) · [Global loader](https://github.com/openai/codex/blob/rust-v0.173.0/codex-rs/codex-home/src/instructions/mod.rs)

### 4. Windows sandbox and exec capture

- `codex exec -C <directory with spaces> -s read-only|workspace-write --json -o <file with spaces>` parsed and ran under `[windows] sandbox = "unelevated"`. With the PATH-selected WindowsApps PowerShell, `read-only` shell launch failed with `CreateProcessAsUserW failed: 5 (Access is denied.)`. Removing WindowsApps from the fixture child PATH selected inbox Windows PowerShell. It launched and both fixture writes were denied. `workspace-write` emitted `windows unelevated restricted-token sandbox cannot enforce split writable root sets directly; refusing to run unsandboxed` and neither write landed in the nested short-path fixture. The full-path repo-root fixture launched inbox PowerShell, but both writes failed with access denied, including with temp roots excluded. Require a host-specific in-tree write and out-of-tree denial smoke test before enabling implementer dispatch. Keep dispatch blocked where the requested runtime policy cannot be enforced. [Windows policy compatibility checks](https://github.com/openai/codex/blob/rust-v0.173.0/codex-rs/sandboxing/src/windows.rs)
- CLI exit 0 and a populated `-o` file were observed despite tool failures. Use `--json` for streamed JSONL and separately capture stderr. Track failed/blocked tools, terminal turn state, and expected task artifacts before marking completion. A rejected launch may be visible on stderr without a command item in JSONL. The app-server exposes structured `hook/completed` notifications. Exec JSONL did not expose the startup-block event in the failure probe. Use `-o` only for final text. `--output-schema` shapes final model output and does not validate execution. Use a per-attempt output path, drain both streams concurrently and terminate the Windows process tree on timeout. Make approval behavior explicit for headless dispatch and route approval out of process.

### 5. Path, handoff, concurrency, and guardrail parity

- A disposable linked-worktree test showed separate top-level directories, distinct private Git dirs, one common Git dir, and independent handoff files. A detached worktree returned exit 1 from `git symbolic-ref -q --short HEAD`. Key repo-wide queues by canonical common Git dir and key handoff ownership by private Git dir/worktree identity. Define policy for detached and unborn HEAD, branch switches, and moved worktrees. Validate identity and the expected handoff revision under lock before replacing the file.
- Pass CLI args as argv with `shell=False` and prefer the native Windows executable over a `.cmd` shim. Treat hook commands separately as shell strings. Test long paths, spaces, Unicode, CMD metacharacters, case aliases, junctions, UNC paths and WSL/native boundaries. Compare resolved path components and reject write paths that escape the expected root. A Windows fixture confirmed that atomic replacement fails while a reader holds the destination without delete sharing and succeeds once it closes. Use stable sidecar locks, bounded sharing-violation retries, a same-directory temp file and atomic replace. Keep the lock off the file being replaced. Detect edits from tools or humans that do not take the lock with an expected hash and an explicit conflict path.
- WAL serializes DB writers but cannot make a Markdown replace part of the same transaction. Claim tasks transactionally with an attempt ID and lease, make result recording idempotent, and reconcile interrupted DB/file updates. Avoid holding a lock over a model call. Test two dispatchers, a stale lease, a sharing violation, and a process killed between DB commit and handoff replacement.
- Treat the shared policy as common decisions with adapter-specific enforcement. Codex `PreToolUse` cannot represent AGY's proposed native `ask`. Turn an approval-required action into a blocked task, bind human approval to the exact action, destination and attempt, and revalidate before release. An allow result leaves native controls in force. Cover edit, process-input, app/MCP write and external release routes as applicable. Shell regexes alone do not cover release, destructive changes or secret access through scripts or alternate tools. Match the repository's no-autonomous-push rule for any origin branch. Avoid recording raw shell arguments, tool inputs or transcripts in the audit log. Verify AGY contract and equivalent outcomes in separate live fixtures before claiming parity.

**Next action for `agy` (planner):** Revise the plan to cover trusted-hook installation and updates, headless approval handling, Windows capability gating, and recoverable worktree synchronization. Keep v1 implementation pending the updated review.

---

## Re-Review Findings (Codex)

- **Actor:** `codex`
- **Role:** `reviewer`
- **Date:** `2026-12-03`
- **Verdict:** `changes_requested`. The v1.1 direction addresses the original findings. Four contracts still need to be explicit before implementation.
- **Evidence:** Focused plan review against the four checklist items and the prior Windows `codex-cli 0.173.0` fixture results recorded above.

1. **Trusted-hook installation and updates (§§5, 7).** The wrapper, `^Bash$`, matcherless `Stop`, and `onFailure: "block"` for enforcement align with the prior probe. Stable coordinates preserve the trust key on idempotent updates. A changed command or matcher can still change the trust hash at the same index, and removing a managed group can shift unrelated hook keys. Specify that changed definitions require fresh interactive trust and that restore preserves unrelated coordinates or stops on conflict. Use effective `hooks/list` for the actual dispatch context rather than inferring trust from stored hashes alone. The PowerShell command worked in the PowerShell fixture. Define safe rendering for literal paths with apostrophes and refuse hook launch on an unsupported shell, since `commandWindows` selects by OS and the session can use CMD.
2. **Headless approval and guardrail parity (§§4, 8).** The deny mapping, prohibition on autonomous origin pushes, metadata-only audit, and separate AGY live verification are sound. The sample still wires only `^Bash$` while the plan claims file and MCP write coverage. Specify which non-shell routes receive policy evaluation, which native controls cover them, and which routes are disabled in managed dispatch. Give the orchestrator a structured, attempt-correlated approval request that distinguishes `requires_approval` from a hard deny without persisting raw hook input in general logs. The state diagram currently goes directly from approval to `done`. Keep a pending action open until the human performs it or an authorized executor consumes the exact approval once and verifies the result. The absolute origin-push deny must remain in force for automated executors.
3. **Windows capability gating and result verification (§§7–8).** In-tree write plus out-of-tree denial and the assist fallback address the observed sandbox failure. Bind the passing probe to the effective dispatch context, including the CLI build, shell, sandbox and writable roots. Treat missing or mismatched evidence as unqualified and apply the appropriate capability check to read-only dispatch as well. The prior startup-block fixture reported a completed turn and exec JSONL did not expose the decisive hook event. Require a positive per-attempt enforcement signal, for example structured app-server hook status or an equivalent correlated receipt. Treat missing signals as blocked or indeterminate even if a final message or pre-existing artifact is present. Check artifacts against the attempt baseline.
4. **Recoverable worktree synchronization (§8).** Common/private Git identities, sidecar locking, revision checks and bounded sharing retries are the right primitives. Fence heartbeat, completion and handoff publication against the current attempt ID so a worker that lost its lease cannot publish after reassignment. Recovery must also address a still-running process before another attempt writes the same worktree. Define the durable pending-sync record with target identity, expected old hash and intended new hash. On replay, retry only against the old hash, acknowledge an already-installed new hash, and surface any other revision as a conflict. Add acceptance cases for late results and a crash after file replacement but before clearing pending sync, alongside the existing pre-replacement case.

---

## Re-Review #2 Findings (Codex)

- **Actor:** `codex`
- **Role:** `reviewer`
- **Date:** `2026-12-03`
- **Verdict:** `changes_requested`. The hook-installation blocker is closed at plan level. Three gaps remain in the managed-dispatch contracts.
- **Evidence:** Focused review of v1.2 against the final checklist and prior Windows `codex-cli 0.173.0` fixture results. The revised plan was reviewed without implementing or running its proposed components.

1. **Trusted-hook installation, rollback, and shell safety (§§5, 7) — resolved at plan level.** Tail append, external ownership and hash tracking, explicit re-trust on changed effective definitions, conflict-stop restore, live trust lookup, literal apostrophe escaping, and refusal on unsupported Windows shells cover the requested behavior. Use the manifest definition hash to confirm ownership at the recorded coordinate before modifying or removing a group. The plan already calls for live verification of the Windows hook launch.
2. **Non-shell routes and approval fulfillment (§§4, 8) — partially resolved.** The structured request distinguishes approval from hard denial, and `approved_pending_execution` makes verified fulfillment a separate step. The route matrix still says sandboxing, a post-attempt diff, and a human gate close script and interactive-stdin gaps. A diff cannot show a sensitive read or prevent an external side effect. The Windows write probes do not establish either kind of denial. Define which pre-execution controls prevent protected reads and unauthorized outbound actions in managed execution. Keep routes without verified controls disabled, and verify that the managed tool inventory actually excludes write-capable MCP tools before dispatch.
3. **Context-bound qualification and positive receipts (§§7–8) — partially resolved.** Both policy modes are gated, evidence expires, and artifacts are checked against a baseline. The plan passes the receipt and request paths in environment variables without establishing that the managed process and its tools cannot write those files. An owner-only ACL protects against other users and does not by itself separate the hook from a same-user tool process. Require engine-originated events bound to the actual dispatched thread and turn, or a receipt/request channel writable by the trusted producer and outside the managed tool's write authority. Test that a managed tool cannot supply evidence accepted as a successful hook run or approval request. Treat unavailable evidence as blocked or indeterminate.
4. **Worktree synchronization and lease fencing (§§8–9) — still blocked.** The three hash branches and stale-worker containment address the original design. The specified reconciler still re-checks the originating active lease, and `clear_pending_sync` requires that lease to be unexpired. A crash followed by lease expiry therefore leaves no eligible actor to finish reconciliation, even when the file already has the intended hash. Give a reconciler its own fenced recovery claim after confirming the old process tree is gone, and serialize takeover with file replacement under the same worktree lock. Clear pending sync with a compare-and-set on the recovery claim and sync ID. Cover crashes before and after replacement once the original lease expires, and a live publisher paused between its lease check and replacement.

---

## Re-Review #3 Findings (Codex)

- **Actor:** `codex`
- **Role:** `reviewer`
- **Date:** `2026-12-03`
- **Verdict:** `changes_requested`. Items 1 and 4 are resolved at plan level. Items 2 and 3 still need explicit fail-closed contracts.
- **Evidence:** Focused review of v1.3 against the final checklist, prior live Windows fixtures, and the tagged app-server protocol. No v1 code or live configuration changed.

1. **Coordinate definition-hash verification — resolved at plan level.** The plan verifies the recorded coordinate and definition hash before mutation and stops on conflict. When removing a whole group, verify that it contains only managed handlers so a user-added sibling survives. The existing conflict and rollback fixtures are the right place to cover that case.
2. **Pre-execution controls and inventory — blocker.** The matrix promises every managed route has verified containment, but explicitly permits a failed read-isolation probe outside “credential-sensitive repos/untrusted inputs.” A clean worktree or trusted input does not isolate same-user profile credentials. Require read isolation for any unattended dispatch with protected material reachable, or require a verified credential-free isolated execution context. Also pin inventory to the actual thread before its first turn. The tagged `mcpServerStatus/list` supports `threadId` and pagination and covers MCP inventory. It does not establish the complete active tool and plugin set. Explicitly disable routes outside that inventory or refuse dispatch when their absence cannot be established. [MCP protocol](https://github.com/openai/codex/blob/rust-v0.173.0/codex-rs/app-server-protocol/src/protocol/v2/mcp.rs)
3. **Engine-originated enforcement — blocker.** Private app-server RPC and discarding matching text from tool output resolve the writable-file issue. The installed fixture and tagged `HookRunSummary` expose a run `id`, `eventName`, `sourcePath`, `displayOrder`, and `status`, with no `hooks/list` handler `key` field. Specify how the preflight entry from the same thread is mapped unambiguously to those fields and, for `PreToolUse`, to each dispatched shell call. Require a successful verified startup run and the appropriate decision-bearing status for each applicable call. A `hook/completed` notification alone can report a failed or blocked run. Reject ambiguous or missing attribution and cover a genuine event from the wrong handler or call in the negative test. [Hook event protocol](https://github.com/openai/codex/blob/rust-v0.173.0/codex-rs/app-server-protocol/src/protocol/v2/hook.rs)
4. **Fenced post-expiry reconciliation — resolved at plan level.** The independent recovery claim, dead-worker check, shared worktree lock, and CAS close the previous expired-origin lease dead end. The tests should distinguish a publisher paused before acquiring the lock, which can be fenced by takeover, from one paused while holding the lock, which must release it or exit before takeover can proceed.

---

## Re-Review #4 Findings (Codex)

- **Actor:** `codex`
- **Role:** `reviewer`
- **Date:** `2026-12-03`
- **Verdict:** `changes_requested`. Items 1, 2, and 4 are resolved at plan level. Item 3 still relies on order where exact call identity is required.
- **Evidence:** Reviewed v1.4 against the final checklist, the prior live Windows fixture, and tagged `rust-v0.173.0` source. No new implementation or runtime qualification was performed.

1. **Sibling-handler preservation — resolved.** Restore verifies all handlers are manifest-owned before deleting the whole group. The dedicated fixture covers a user-added sibling.
2. **Read isolation and thread-pinned inventory — resolved at plan level.** Unattended dispatch now requires positive read-isolation or credential-free-context evidence, independent of repository classification. MCP pagination is tied to the dispatched thread, and unverified non-MCP exclusions cause refusal. Apply runtime overrides before thread creation or re-verify the final thread after configuration changes and before its first turn. Use the disposable fixtures to qualify the actual runtime. Until qualification succeeds, the assist fallback applies.
3. **Hook attribution — blocking correction.** The same-thread handler tuple and startup/decision status rules address handler identity and execution outcome. But §§4 and 8 still specify ordered pairing and §9 rejects count mismatches without requiring exact call-ID matches. Equal counts and unique run IDs do not prevent a misbinding if two calls complete out of order. The installed fixture showed `PreToolUse` run IDs ending in the tool-use ID, and the tagged engine appends the exact `tool_use_id` to the run ID. Require an exact version-pinned comparison with the engine's authoritative call ID for that thread/turn, including blocked calls. Refuse when the call ID cannot be established. Test equal-count wrong-call substitution and reversed completion order, with zero approval requests emitted for unmatched calls. [Tagged run ID construction](https://github.com/openai/codex/blob/rust-v0.173.0/codex-rs/hooks/src/events/common.rs)
4. **Paused-publisher distinction — resolved.** The plan tests both pause points. A publisher waiting for the lock must recheck its fence after takeover. A publisher holding the lock still excludes takeover until release or confirmed termination.

---

## Re-Review #5 Findings (Codex)

- **Actor:** `codex`
- **Role:** `reviewer`
- **Date:** `2026-12-03`
- **Verdict:** `review_complete`. No remaining plan-level blockers in the v1.5 focused checklist.
- **Exact call attribution (§§4, 8):** The plan requires an exact match between the version-pinned `tool_use_id` in the managed `PreToolUse` run ID and the engine's authoritative call ID on the same thread and turn, for allowed and blocked calls. Unparseable or unmatched events stop attribution and generate zero approval requests. This closes the order-based misbinding identified in v1.4 and agrees with the tagged run-ID construction. [Tagged source](https://github.com/openai/codex/blob/rust-v0.173.0/codex-rs/hooks/src/events/common.rs)
- **Regression coverage (§9):** The planned tests cover equal-count wrong-call substitution, reversed completion order, and unparseable or missing authoritative IDs. They retain checks for wrong handler, thread or turn, reused run IDs, and failed startup.
- **Pre-thread configuration (§8):** The plan applies the runtime overrides before creating the thread or re-verifies the final thread after a configuration change and before its first turn. Assist remains the fallback until the disposable live qualification succeeds.
- **Verification boundary:** This verdict closes the design review. Live qualification still must establish an independent engine source for authoritative IDs on allowed and blocked calls, verify the effective thread configuration, and confirm the planned failure behavior. This re-review used the existing Windows evidence and added no v1 code.

---

## Phase 1 Review & Phase 2 Handoff (Codex)

- **Actor:** `codex`
- **Role:** `reviewer` (Phase 1), `implementer` and `test-lead` (Phase 2)
- **Date:** `2026-12-03`
- **Phase 1 Review Verdict:** 16/16 baseline tests passed. Phase 1 is suitable as input to assist-mode integration. The following findings block live managed use or can cause loss of unrelated user files. Phase 1 source was left intact.

1. **Installer ownership gap.** `onboarding/installer.py::_copy_skills` replaces any same-named `e-ai-*` directory. Restore removes manifest-listed skills and the AGY plugin tree wholesale. A pre-existing same-name skill or an unrelated file added afterward lacks the hook-coordinate ownership protection. Add conflict and preservation fixtures before installing into a live profile.
2. **Live hook wire mismatch.** `guardrails/attribution.py` tests accept a synthetic `pre_tool_use:...` identifier and top-level reason strings. Installed Codex emits `pre-tool-use:<displayOrder>:<sourcePath>:<tool_use_id>`, lower camel-case event names, and approval feedback under `run.entries`. The Phase 2 probe uses the actual envelope and independently sourced `rawResponseItem/completed` call IDs. Consolidate the two verifiers before production integration.
3. **Approval metadata and binding.** `guardrails/core.py::format_approval_marker` truncates the action digest to 16 hex digits. `_normalize_destination` also forwards a raw Git destination token that can contain user information. Use a complete, validated binding and redact or reject user information before displaying any marker. The synthetic probe used a fixed marker without user data.

- **Phase 2 deliverables:** Added the stdlib orchestrator CLI, worktree-specific roster and task state on a repo-wide SQLite store, fenced assist claims, guarded handoff publication and reconciliation, and binding/single-consumption logic for human fulfillment. Added a private Codex app-server adapter for live qualification and exact call attribution, and `doctor --verify-windows-dispatch`. All 28 tests pass. A separate CLI smoke test created a disposable roster and task and confirmed that an exec request falls back to assist without claiming the task.
- **Live Windows qualification:** Ran the doctor on installed Windows ARM64 `codex-cli 0.173.0` with disposable profiles and a loopback synthetic provider. Both policy runs verified exact IDs for one allowed call and one blocked call, thread-pinned `mcpServerStatus/list` with empty inventory, and effective configuration showing the selected non-MCP plugins and web search disabled. The read-only fixture launched inbox PowerShell and denied the in-tree and out-of-tree writes, the synthetic out-of-tree sentinel read, and the local network probe. Under workspace-write the shell never launched, so write/read/network isolation were unqualified for that mode. The network probe tested only a local endpoint and no real credentials were accessed. No live Codex or AGY configuration was modified.
- **Remaining Phase 2 work:** The doctor records disposable-fixture evidence only. The CLI routes all exec requests to assist. Production-context app-server dispatch, active worker-tree takeover for unattended attempts, automatic hook-to-task approval routing, and a registered single-use executor remain unwired. Human confirmation checks a locally visible Git ref and object ID. It does not independently attest remote state. AGY/Copilot remain assist-only. Review this as a partial Phase 2 handoff, with production authorization and qualification still open.

---

## Phase 2 Review Findings (AGY)

- **Actor:** `agy`
- **Role:** `reviewer` (Phase 2)
- **Date:** `2026-12-03`
- **Verdict:** `changes_requested`. Solid assist-mode foundation; `python -m unittest discover -s tests -v` verified `28/28` passing in `4.006s`. Stabilization fixes are needed in both Phase 1 and Phase 2 before live profile installation or unattended dispatch.
- **Acceptance of Codex Phase 1 Findings:** All 3 Codex Phase 1 findings are valid and accepted:
  1. **Installer ownership:** `onboarding/installer.py::_copy_skills` and `restore_installation` must enforce per-file manifest ownership checks (not wholesale `rmtree`) for `skills/e-ai-*` and `agy/plugin/`.
  2. **Live wire consolidation:** Consolidate `guardrails/attribution.py` onto the live `codex-cli 0.173.0` wire format (`pre-tool-use:<displayOrder>:<sourcePath>:<tool_use_id>`, `preToolUse`/`sessionStart`, `run.entries`, `rawResponseItem/completed`).
  3. **Approval metadata & binding:** `guardrails/core.py::format_approval_marker` must emit the full 64-char SHA-256 hash and sanitize/reject user-identifying destination tokens.
- **Phase 2 Findings (`orchestrator/`, `onboarding/`, `tests/`):**
  1. **`orchestrator/handoff.py:65` (lockfile pollution):** `.SESSION-CONTEXT.md.lock` is created inside `worktree.root`, which pollutes `git status` and risks accidental staging in target repos. Move the lockfile to `worktree.private / "e-ai-handoff.lock"` (inside `.git`).
  2. **`orchestrator/cli.py:86-97` & `80` (CLI arg validation & float/int time mismatch):**
     - `task complete` without `--reviewed` passes `args.attempt` / `args.fence` as `None` into `Attempt(...)` instead of validating `--attempt` and `--fence` are provided; additionally, lines `94`/`96` call `store.finish(...)` using CLI-supplied values and return `row["attempt"]` fetched before completion. Validate required `--attempt`/`--fence` when `--reviewed` is omitted.
     - `retry-assist` compares float `expires` (written via `time.time() + duration`) against SQLite integer `unixepoch('now')`, causing up to 1s boundary drift; bind `time.time()` from Python cleanly.
  3. **`orchestrator/store.py:19` (Windows WAL lock contention):** Set `PRAGMA busy_timeout = 5000` alongside `PRAGMA journal_mode = WAL` to prevent immediate `OperationalError: database is locked` under concurrent Windows CLI invocations.
  4. **`orchestrator/adapters/codex.py:62-64,75,92-96` (attribution & marker verification):**
     - Consolidate with `guardrails/attribution.py` so there is a single source of truth for Codex `HookRunSummary` verification.
     - Line `95` only checks `e.get("text", "").startswith("[E-AI-APPROVAL-REQUIRED ")`; validate the full structured marker (`rule`, `category`, `dest`, full 64-char `hash`).
     - Line `75` (`handlers[event_name]`) can raise raw `KeyError` if an unexpected event slips past or `handlers` is incomplete — raise `RpcError` explicitly.
     - Confirm `hook_names.rs` shell tool coverage (`exec_command`, `shell_command`, and any `shell` / `Bash` mapping).
  5. **`onboarding/installer.py:594` & `orchestrator/qualification.py:104-112` (`--root` import & real hook probe):**
     - `installer.py:594` adds `DEFAULT_ROOT` instead of `acc_root` (`--root`) when importing `orchestrator.qualification`.
     - `qualification.py:104-112` uses an inline synthetic `fixture hook.py` rather than exercising the real `codex/hooks/run_hook.py` + `guardrails/policy.json`; add a qualification probe targeting the real repo hook entrypoint before qualifying unattended dispatch.
  6. **`tests/test_orchestrator.py` (missing edge-case coverage):** Add unit tests for Windows sharing-violation retries (`WinError 5`/`32` in `handoff.replace`), branch-switch conflict during `reconcile`, and end-to-end `orchestrator/cli.py` commands.
---

## Phase 2 Stabilization Handoff (Codex)

- **Actor:** `codex`
- **Role:** Phase 1 hardening reviewer / Phase 2 implementer and test-lead
- **Date:** `2026-12-03`
- **Phase 1 hardening verified:** Installer fixtures refuse unmanaged collisions and changed managed files, and restore preserves added plugin/skill files and hook siblings. The core emits a full SHA-256 and redacts URL/user information through a coarse destination fallback. The adapters and shared attribution tests confirm Codex live event shapes, full-marker checking, exact call ID matching, and fail-closed behavior on missing handler metadata. The installer file-ownership checks cover ordinary paths. Before trusting a hostile or concurrently modified install tree, separately verify ancestor symlink/junction containment. The current per-file checks do not establish that boundary.
- **Phase 2 fixes:** Moved the handoff lock to the private Git directory. Added required attempt and fence validation, fractional Python-time retry cutoffs, and a 5-second SQLite busy timeout. The Codex adapter delegates to the shared live verifier and converts rejected evidence to `RpcError`. The tagged engine maps shell execution hooks to `Bash`. The shared verifier recognizes raw `exec_command`, `shell_command`, and `shell` names. Live qualification confirmed `exec_command` -> `Bash`.
- **Tests:** `python -m unittest discover -s tests -v` passed all 37 tests. Added simulated WinError 5/32 retries, branch-switch conflict, CLI lifecycle and validation checks, fractional expiry, and adapter regressions for short markers and incomplete handler metadata.
- **Live verification:** Ran `doctor --root <checkout> --home <disposable> --verify-windows-dispatch` using installed Windows ARM64 Codex 0.173.0. The doctor used copies of the checkout's real `codex/hooks/run_hook.py` and `guardrails/policy.json`, with all audit output in disposable profiles. Both policies matched allowed and approval-blocked calls to engine IDs, verified the complete approval marker and `APPROVE_NPM_PUBLISH` audit decision, and passed thread inventory checks. The approval fixture only contained the phrase in a harmless PowerShell output command. Read-only passed the synthetic write/read/loopback denial checks. Workspace-write did not launch the shell, so its sandbox checks remain unqualified. No live Codex or AGY configuration was modified.
- **Release boundary:** The recorded capabilities apply to the disposable fixture only. Dispatch remains assist-only pending explicit approval and production-context qualification.

---

## Final Phase 2 Review Verdict (AGY)

- **Actor:** `agy`
- **Role:** `reviewer`
- **Date:** `2026-12-03`
- **Verdict:** `review_complete`. All 6 Phase 2 review findings are verified resolved and `python -m unittest discover -s tests -v` passed **37/37 tests in `8.634s`**.
- **Verified Fixes:**
  1. `orchestrator/handoff.py:65` — lockfile moved to `worktree.private / "e-ai-handoff.lock"` (keeps `worktree.root` `git status` clean).
  2. `orchestrator/cli.py:81,88-97,161-163` — `task complete` enforces `--attempt` and `--fence` when `--reviewed` is omitted; `retry-assist` binds Python `time.time()` against float `expires`.
  3. `orchestrator/store.py:21` — sets `PRAGMA busy_timeout = 5000` alongside WAL mode.
  4. `orchestrator/adapters/codex.py:3,44-51` — delegates `verify_events` to shared `guardrails.attribution.verify_live_turn_events`, enforcing full 64-char markers and explicit `RpcError` on incomplete handlers; `SHELL_FUNCTION_NAMES` covers `exec_command`, `shell_command`, and `shell` (`codex` confirmed `exec_command` -> `Bash` in live qualification).
  5. `onboarding/installer.py:699-705` & `orchestrator/qualification.py:104-112,188-198` — `--verify-windows-dispatch` resolves `--root` (`acc_root`) and exercises copies of the checkout's real `codex/hooks/run_hook.py` and `guardrails/policy.json`.
  6. `tests/test_orchestrator.py` — adds passing coverage for `WinError 5`/`32` sharing retries, branch-switch conflict on `reconcile`, fractional expiry, CLI lifecycle/validation, and incomplete handler / short marker rejections.
- **Documented Release Boundaries (carried to future Phase 3 / v1.1):**
  - Headless `exec` dispatch remains blocked (`--mode assist` enforced) until production-context qualification, unattended worker-tree takeover, registered single-use executor, and live AGY hook fixtures are approved and verified.
  - Ancestor symlink/junction containment checks in `onboarding/installer.py` are noted for future hardening before trusting a hostile or concurrently modified install tree.

---

## AGY Windows Terminal Investigation

- **Actor:** `codex`
- **Role:** `reviewer` (diagnostic)
- **Date:** 2026-12-04
- **Verification:** Main at `187c7ad` in the recorded worktree. `agy --version` returned 1.5.24. `agy --help` exposed no console-visibility switch. A local Python subprocess using Windows `CREATE_NO_WINDOW` captured `npm --version` with exit 0, stdout `11.20.0`, and empty stderr. No profile configuration was edited.
- **Finding:** Native `run_command` and MCP stdio server startup have separate launch paths. The local probe verified windowless npm execution is possible. The launcher responsible for the reported popup has yet to be observed in the affected session.
- **Next Recommended Action:** Human to reproduce with a benign native command in the affected session. Codex reviewer to trace the popup's parent process if it recurs.

## Gmail MCP Setup Support

- **Actor:** `codex`
- **Role:** `reviewer` (configuration diagnosis)
- **Date:** 2026-12-08
- **Verification:** On `main`, `codex --version` reported `0.174.0`; `codex mcp list` showed `gmail` enabled at Google's documented endpoint with auth `Not logged in`. Verified OAuth configuration against the version-pinned schema. No global configuration or mailbox access was changed.
- **Next Recommended Action:** Human to create or select a Google OAuth client for the Gmail MCP server, complete consent, and smoke-test a read-only Gmail search in an interactive Codex session.

## Configurable Prose Review

- **Actor:** `codex`
- **Role:** `implementer`
- **Date:** `2026-12-08`
- **Branch / HEAD State:** `main` at `187c7ad`, with local changes in the recorded worktree.
- **Changes:** Added a shared prose review for Codex and agy. It defaults to the installed Humanizer skill. The ignored `shared/personal/writing-skill.txt` selects another installed skill or disables the pass. The project rules, both client templates, and both startup adapters point to the shared instructions.
- **Verification:** `python -m unittest discover -s tests -v` passed 38 tests, including startup output checks for both clients. `python onboarding/installer.py install --dry-run` exited 0 for both client targets. `git check-ignore shared/personal/writing-skill.txt` confirmed the local setting is ignored.
- **Open verification:** Live skill invocation in agy and Codex remains unverified. Global client settings were untouched.
- **Next Recommended Action:** `agy` as reviewer to exercise the default, alternate skill, and disabled setting in an interactive accelerator session.

## Agensi Release Readiness Pilot

- **Actor:** `codex`
- **Role:** `implementer`
- **Date:** `2026-12-08`
- **Work:** Created a standalone draft and submission ZIP under the ignored `shared/personal/agensi/` directory. The ZIP contains only the new skill instructions. No submission was made.
- **Verification:** Skill Creator's `quick_validate.py` passed. Python verified the ZIP entry list and compared the archived bytes with the source. Interactive reviews on representative pull requests remain pending.
- **Next Recommended Action:** `agy` as reviewer to check product scope using the Gemini project context and run the pilot against a clean PR and one with a known release blocker. Human retains publication approval.

### Pilot revisions after agy review

- **Actor:** `codex`
- **Role:** `implementer`
- **Date:** `2026-12-08`
- **Changes:** Added explicit handling for untrusted review inputs, stale check results, security and configuration regressions, secret redaction, and a release-owner action for every verdict.
- **Verification:** `quick_validate.py` passed. ZIP integrity and exact source byte checks passed. Agensi's packaging guide shows a root-level `SKILL.md` with name and description as an accepted example.
- **Open items:** agy matched both expected verdicts on the previous draft. The revised draft has passed package validation. The Antigravity hook matcher finding still applies to the accelerator working tree and the hook template is outside the pilot ZIP.
- **Next Recommended Action:** Human to review the package for publication and submit the free pilot. Track the Antigravity matcher separately before releasing the accelerator changes.

### Agensi submission handoff to agy

- **Actor:** `codex`
- **Role:** `implementer`
- **Date:** `2026-12-09`
- **Branch / HEAD State:** `main` at `187c7ad` in the recorded worktree. Existing local changes are present.
- **Where we stopped:** Thiago has an Agensi screen open and could not tell where the step 2 listing copy belongs. Codex did not see the screen. Submission status is unconfirmed. Thiago plans to share a screenshot with agy.
- **Verification:** Python's `ZipFile` integrity check passed on Dec. 9. The ZIP has one root-level `SKILL.md`, byte-for-byte identical to the current source. Earlier agy review matched both expected verdicts. A rerun on the revised skill has not been reported.
- **Package:** [ZIP](shared/personal/agensi/release-readiness-review.zip) and [source](shared/personal/agensi/release-readiness-review/SKILL.md). These files are ignored by Git and available from this local checkout.
- **Next Recommended Action:** `agy` as reviewer to use Thiago's screenshot to identify the current page and map the copy below to the visible fields. If he is in account setup, enable Creator Mode from dashboard settings before opening the submission form. Thiago retains publication approval. See the [submission form](https://www.agensi.io/dashboard/submit) and [Agensi field guide](https://www.agensi.io/docs/submit-on-the-website).

#### Step 2. Listing copy

- **Name** — Release Readiness Review
- **Summary** — Review a pull request or local diff and get a release verdict, the evidence behind it, and what to verify before shipping.
- **What it does** — Use four entries.
  1. Reviews a pull request, local diff, or release candidate against the evidence available.
  2. Identifies release blockers and points to the affected code, configuration, or check.
  3. Flags stale results and missing verification for the revision under review.
  4. Gives the release owner a concrete next action.
- **Description** — You’re about to ship a change. CI is green, but you still need to know whether those checks cover the code and configuration going out. Give Release Readiness Review a PR or diff and whatever check results you have. It returns a verdict, explains what each blocker affects, and lists the evidence the release owner still needs. The review is read-only and depends on what the agent can see. The release decision stays with your team.
- **Settings** — Free, primary category Code Quality & Review, Agensi tools empty. A free listing needs no payout setup. For **See it in action**, use the request and full result from the revised agy run of the webhook timeout case, labeled **Synthetic example**. If that rerun is still pending, ask Thiago whether he wants to run it now.

#### Step 3. Pilot feedback

Once the listing is live, invite three agency engineers to try it on a PR they are already reviewing. Ask whether the verdict matched theirs, whether a finding changed what they checked before release, and what the skill missed. Ask for a short summary without the PR itself. Check Creator Studio after about two weeks for uses and feedback. Use that feedback to decide what to improve.

### Agensi submission update (agy)

- **Actor:** `agy`
- **Role:** `reviewer`
- **Date:** `2026-12-09`
- **Branch / HEAD State:** `main` at `187c7ad` in the recorded worktree; existing uncommitted local changes were left untouched.
- **Outcome:** Mapped the Agensi Submit a Skill form fields from Thiago's screenshots, ran the revised `shared/personal/agensi/release-readiness-review/SKILL.md` on a synthetic webhook timeout PR to produce the `See it in action` request and full result (labeled `Synthetic example`), verified clean Markdown rendering in the live preview after removing terminal-copy indentation, and confirmed via Thiago's `agensi.io/dashboard` screenshot that `Release Readiness Review` is submitted and in Agensi review (free listing, primary category `Code Quality & Review`, no Agensi tools).
- **Next Recommended Action:** Human to watch `Creator Studio` for approval (and optionally complete the Agensi creator profile), then run Step 3 pilot feedback with three agency engineers once live. In this repo, verify the open Configurable Prose Review checks and review the local diff in `agy/plugin/hooks.json.template` before committing on `main`.

### Pre-commit review and AGY hook scope decision (agy)

- **Actor:** `agy`
- **Role:** `reviewer`
- **Date:** `2026-12-09`
- **Branch / HEAD State:** `main` at `187c7ad` in the recorded worktree.
- **Verdict:** `review_complete`.
- **Changes:** Documented `ADR-006` in `shared/DECISIONS.md` for keeping the narrowed Antigravity hook scope (`SessionStart` and `PreToolUse` on `run_command|write_file|edit_file|mcp_.*`, without `read_file`, `view_file`, or `Stop`), and removed the unused `{{AGY_HOOK_CMD_STOP}}` replacement from `onboarding/installer.py`.
- **Verification:** `python -m unittest discover -s tests -v` (38/38 passing) and `python onboarding/installer.py install --dry-run` against a temporary home (exit 0 for `agy` and `codex`).
- **Proposed local commits:**
  1. AGY narrowed hook scope: `agy/plugin/hooks.json.template`, `onboarding/installer.py`, `tests/test_repo_integrity.py`, `shared/DECISIONS.md`.
  2. Configurable Prose Review and handoff log: `AGENTS.md`, `README.md`, `shared/ENGINEERING_PLAYBOOK.md`, `guardrails/adapters.py`, `agy/plugin/rules/AGENTS.md.template`, `codex/AGENTS.md.template`, `templates/project/AGENTS.md.template`, `tests/test_guardrails.py`, `SESSION-CONTEXT.md`.
- **Next Recommended Action:** Human (`release-approver`) to review and authorize the two local commits on `main`, and run `python onboarding/installer.py update --root "C:\Users\Thiago Oliveira\git\e-ai-accelerator"` when ready to apply the narrowed `hooks.json` to the global Antigravity profile.

### Disable AGY command hooks on Windows (agy)

- **Actor:** `agy`
- **Role:** `implementer`
- **Date:** `2026-12-09`
- **Branch / HEAD State:** `main` at `09b11fc` in the recorded worktree.
- **Changes:** Reverted the uncommitted `pythonw.exe` changes in `onboarding/installer.py` and `tests/test_installer.py` because Antigravity runs Windows hooks through `cmd /c` (per `hooks.md`), which flashes a console window before `pythonw.exe` starts. Set `"enabled": false` on `e-ai-accelerator-guardrails` in `agy/plugin/hooks.json.template`, asserted it in `tests/test_repo_integrity.py`, and updated `ADR-006` in `shared/DECISIONS.md`. Codex hooks, `AGENTS.md` rules, and `e-ai-*` skills remain active.
- **Verification:** `python -m unittest discover -s tests -v` passed 38/38 tests, `python onboarding/installer.py install --dry-run` against a temporary home exited 0, and Thiago confirmed after updating `~/.gemini/config/plugins/e-ai-accelerator/hooks.json` and restarting Antigravity that console popups stopped while the status line (`~/.gemini/antigravity-cli/statusline.cmd` to `shared/personal/statusline.py`) continues to render without popups.
- **Next Recommended Action:** Human (`release-approver`) to push `main` (3 commits ahead of `origin/main`) or open a PR from a branch off `HEAD`, optionally after smoke-testing `shared/personal/writing-skill.txt` (`off` and alternate skill) in interactive `agy` and `codex` sessions.
