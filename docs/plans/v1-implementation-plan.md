# Implementation Plan: `e-ai-accelerator` v1.5 (Revised after Codex Re-Review #4)

> **Revision:** `v1.5` (2026-12-03) — Items 1, 2, and 4 from `Re-Review #4 Findings (Codex)` in [SESSION-CONTEXT.md](../../SESSION-CONTEXT.md) are resolved at plan level; `v1.5` resolves the remaining Item 3 blocker (exact `tool_use_id` attribution) and clarifies pre-thread override verification order:
> 1. **Exact version-pinned `tool_use_id` attribution (§§4, 8, 9):** Replaces ordered pairing with exact matching between the version-pinned `tool_use_id` suffix parsed from `PreToolUse` `HookRunSummary.id` (`rust-v0.173.0` `codex-rs/hooks/src/events/common.rs`) and the engine's authoritative call ID on that `(threadId, turnId)` (for both allowed and blocked calls), rejecting unparseable/unmatched events with zero approval requests emitted.
> 2. **Pre-thread-creation overrides (§8):** Applies runtime overrides before thread creation (or re-verifies the final thread after any config change and before its first turn), keeping `--mode assist` active until live disposable-fixture qualification succeeds.

## Goal Description

Build **`e-ai-accelerator`** in `C:\Users\Thiago Oliveira\git\e-ai-accelerator` (`https://github.com/etgoa/e-ai-accelerator`) as a reusable, full-stack software-house AI operating model natively supporting **Google Antigravity (`agy`)** and **OpenAI Codex (`codex`)**, with clean extensibility for **GitHub Copilot CLI** (`copilot`) and other CLI agents.

Translating the architecture and rigor of `SAP-AI-ACCELERATOR-HANDOFF.md` to an end-to-end private full-stack studio (zero ABAP / SAP ADT baggage):

1. **Canonical shared knowledge layer (`shared/`)** covering TypeScript/React/Next.js/Node.js, Python/FastAPI/AI, PostgreSQL/Supabase/SQLite migrations, Docker/GitHub Actions CI-CD, and `shared/DOMAIN_INDEX.md` (replacing `MORTGAGE_DOMAIN.md`).
2. **Dynamic actor assignment per working session**: map roles (`architect`, `planner`, `implementer`, `test-lead`, `reviewer`, `release-approver`) to actors (`agy`, `codex`, `copilot`, `human`) with every actor reading and updating a worktree-scoped **`SESSION-CONTEXT.md`**.
3. **Technical safety parity (`guardrails/`)**: one declarative `policy.json` producing common decisions (`allow`, `requires_approval`, `deny`) with unconditional fail-closed pre-execution controls, thread-pinned MCP + non-MCP route verification, and unambiguous `HookRunSummary` attribution.
4. **Native, non-destructive integrations (`agy/`, `codex/`, `skills/`, `onboarding/`)**: Windows PowerShell and WSL/Linux/macOS Bash, custom `--root` paths, timestamped backups, external SHA-256 + coordinate manifests preserving unrelated hook indices and user-added sibling handlers, idempotent updates with explicit re-trust prompts when definitions change, `doctor --report` / `doctor --verify-windows-dispatch`, separate `setup-orchestrator.*`, and safe rollback.
5. **Lightweight local Python orchestrator (`orchestrator/`)**: stdlib-only Python 3.12 + SQLite WAL-mode event store & task queue coordinating `agy`, `codex`, extensible `copilot`, and mandatory out-of-process `human` approval + fulfillment verification across interactive (`assist`) and capability-gated non-interactive (`app-server`) workflows.

---

## Verified Local Environment Snapshot (2026-12-03)

- **OS / Hardware**: Windows 11 ARM64 (`pwsh`, PowerShell)
- **Installed tools**:
  - `agy`: `1.5.23` (`C:\Users\Thiago Oliveira\AppData\Local\agy\bin\agy.exe`)
  - `codex`: `codex-cli 0.173.0` (`C:\Users\Thiago Oliveira\AppData\Local\Author Software\nvm\.nodejs\codex.exe`) + Codex Desktop App
  - `python`: Python 3.12 ARM64
  - `node` / `npm`: installed
  - `git`: installed (`origin` = `https://github.com/etgoa/e-ai-accelerator`)
  - `gh`: not currently installed
- **Live user configurations to preserve**:
  - `~/.gemini/config/mcp_config.json`: already has `github` and `playwright` stdio MCP servers enabled; no AGY plugins installed yet.
  - `~/.codex/config.toml`: already has Codex Desktop App bundled plugins (`codex-app-tools`, `browser`, `unified-computer-use`, `visualize`, `computer-use`, `documents`, `pdf`, `spreadsheets`, `presentations`, `template-creator`), `node_repl`, `[features] memories = true`, and trusted project `c:\users\thiago oliveira\git\direita-valores-engine`.

---

## Architecture Overview

```mermaid
flowchart TB
    subgraph Repo["e-ai-accelerator (Git Repo)"]
        Shared["shared/\nPlaybook, Memory, Decisions, Budget,\nFullstack KB, Domain Index, MCP Registry,\nRoles & Handoffs"]
        Skills["skills/\nCanonical SKILL.md library\n(e-ai-*, native to AGY & Codex)"]
        Guard["guardrails/\npolicy.json + core.py + adapters.py"]
        AgyPkg["agy/plugin/\nplugin.json, rules/AGENTS.md,\nhooks.json, hook entrypoint"]
        CodexPkg["codex/\nAGENTS.md.template, hooks.json,\nhook entrypoint, MCP guide"]
        Templates["templates/project/\nAGENTS.md + SESSION-CONTEXT.md"]
        Onboard["onboarding/\ninstaller.py + setup/update/restore\n+ setup-orchestrator (.ps1 & .sh)"]
        Orch["orchestrator/\nSQLite store, fenced leases,\nfenced recovery, app-server RPC"]
    end

    subgraph Machine["Local Machine (Preserving Existing Configs)"]
        AgyHome["~/.gemini/config/\nplugins/e-ai-accelerator/\n(mcp_config.json untouched)"]
        CodexHome["~/.codex/\nAGENTS.md (managed block)\nhooks.json (tail-appended, index-safe)\n(config.toml untouched by installer;\n/hooks trust writes hooks.state)"]
        AgentsUser["~/.agents/skills/\ne-ai-*/ (supported OS-user skills)"]
        Runtime["~/.e-ai-accelerator/\nmanifest.json, capabilities.json,\nbackups/, logs/guardrails.jsonl,\nruntime/<common-git-id>/"]
    end

    subgraph Target["Any Full-Stack Project Repo / Worktree"]
        ProjAgents["AGENTS.md (merged)"]
        ProjHandoff["SESSION-CONTEXT.md\n(Worktree-scoped + sidecar lock)"]
    end

    Onboard -->|install/update/restore| AgyHome & CodexHome & AgentsUser
    Onboard -->|manifest, capabilities & backups| Runtime
    AgyPkg & Guard --> AgyHome
    CodexPkg & Guard --> CodexHome
    Skills --> AgyHome & AgentsUser
    Shared -.->|referenced by path, never duplicated| AgyHome & CodexHome
    Templates -->|init-project| ProjAgents & ProjHandoff
    Orch <--> Runtime
    Orch <--> ProjHandoff
    Orch -->|assist / app-server RPC| AgyHome & CodexHome
```

---

## Safety & Preservation Guarantees

1. **Installer scope on live local configurations**:
   - `~/.gemini/config/mcp_config.json` (active `github` and `playwright` MCP servers) is **never overwritten**; AGY integration installs as an isolated native plugin at `~/.gemini/config/plugins/e-ai-accelerator/`.
   - `~/.codex/config.toml` is **never modified by the installer** (`setup`, `update`, `restore`). Opt-in MCP additions for Codex are documented as explicit `codex mcp add` commands / TOML snippets.
   - **Scope clarification (Codex `/hooks` trust)**: When the user interactively trusts hooks via `/hooks`, Codex itself writes trust hashes under `[hooks.state]` in `~/.codex/config.toml`. Project trust and hook trust are **separate** in Codex.
2. **Tail-appended hooks, coordinate ownership, sibling protection & safe rollback**:
   - Codex `AGENTS.md` uses `<!-- BEGIN E-AI-ACCELERATOR MANAGED -->` / `<!-- END E-AI-ACCELERATOR MANAGED -->` markers.
   - Codex `hooks.json` contains **no custom tag fields**. During `install`, managed hook groups are **appended at the tail** of each event array (`SessionStart`, `PreToolUse`, `Stop`), and their exact coordinates `(event, group_index, handler_index)`, handler definition SHA-256, and Python script SHA-256 are recorded in `~/.e-ai-accelerator/manifest.json`.
   - **Coordinate ownership & sibling-handler verification**: Before modifying or removing any managed handler/group at its recorded coordinate `(event, group_index, handler_index)` during `update` or `restore`, `installer.py` recomputes the current entry's definition SHA-256 and **confirms it matches the manifest definition hash** (stopping with a conflict error if modified externally). When `restore` considers removing a whole group, it first verifies that **every handler** in that group is manifest-owned so a user-added sibling handler inside the same group is never deleted (removing only the managed handler if tail-positioned, or stopping on conflict).
   - **Idempotent updates vs. definition changes**: An idempotent `update` that leaves `command`, `commandWindows`, `matcher`, and `onFailure` unchanged preserves `(group_index, handler_index)` and Codex trust keys. **Any change** to a managed hook's definition alters its trust hash at that index and **invalidates prior Codex trust**, requiring fresh interactive `/hooks` re-trust by the user. `installer.py update` detects definition-hash changes, prints an explicit re-trust warning, and blocks headless dispatch until re-trusted.
   - **Index-preserving rollback (`restore`)**: If non-managed user hooks follow a managed group in the same event array, removing the managed group would shift unrelated trust indices — `restore` **stops with an explicit conflict error** (leaving `hooks.json` untouched) unless the user resolves it or passes `--force-reindex` after backup.
3. **Human approval & dispatch boundaries**:
   - Never autonomously merge PRs, push to **any** `origin` branch, deploy to production, change credentials/auth, or run destructive DB commands.
   - Never use `--dangerously-skip-permissions` (AGY), `--dangerously-bypass-approvals-and-sandbox` (Codex), or `--dangerously-bypass-hook-trust` (Codex).
   - Unattended headless managed dispatch is **unconditionally fail-closed**: blocked unless live `hooks/list` attribution, script integrity, supported shell, thread-pinned `mcpServerStatus/list` + non-MCP route exclusion, worktree secret scan, context-bound write/network probes, AND either `read_isolated == true` or `credential_free_context == true` all pass.

---

## Proposed Components (9 Areas)

### 1. Repository Root
- `.gitignore` — ignores `shared/personal/*` (except `.gitkeep`), `.env*` (except `.env.example`), `*.pem`, `*.key`, `*.db*`, caches, `node_modules/`.
- `README.md` — architecture map, global vs. per-project asset matrix, Windows PowerShell & WSL/Linux/macOS quickstart, orchestrator quickstart, acceptance checklist.
- `AGENTS.md` — concise (< 4 KB) dual-compatible instructions for developing `e-ai-accelerator`.
- `SESSION-CONTEXT.md` — active handoff file.

### 2. Canonical Shared Knowledge Layer (`shared/`)
Referenced by resolved path from both tools — never duplicated into competing standards:
- `shared/ENGINEERING_PLAYBOOK.md` — full-stack lifecycle (`RFC -> plan -> implement -> verify -> review -> human release gate`), branching/worktree hygiene, quality bars across all four stack pillars, and human control rules.
- `shared/ROLES_AND_HANDOFFS.md` — dynamic role catalog (`architect`, `planner`, `implementer`, `test-lead`, `reviewer`, `release-approver`), actor IDs (`agy`, `codex`, `copilot`, `claude`, `human`), `SESSION-CONTEXT.md` schema, worktree identity ownership, detached/unborn HEAD policy, and archival rules (`docs/session-archive/YYYY-MM/`).
- `shared/FULLSTACK_KNOWLEDGE_BASE.md` — studio defaults for TS/React/Next.js/Node.js, Python/FastAPI/AI, Postgres/Supabase/SQLite/ORM migrations, Docker/GitHub Actions.
- `shared/DOMAIN_INDEX.md` — lightweight index explaining how each project keeps its own business-domain glossary inside its own repository.
- `shared/MCP_REGISTRY.md` — approved full-stack MCP catalog (`github`, `playwright`, `context7`, read-only `postgres`/`sqlite`), risk tiers, secret-handling rules (no hardcoded secrets, no TLS verification bypass by default), and per-client registration snippets.
- `shared/MEMORY.md` — durable cross-project invariants.
- `shared/DECISIONS.md` — ADR log (seeded with ADR-001 through ADR-005, covering Windows capability gating, Codex hook trust, unconditional read-isolation / route-exclusion rules, and `HookRunSummary` attribution).
- `shared/BUDGET.md` — context budget discipline:
  - AGY: 24 KB per-rule cap / 20,000-token aggregate rules budget.
  - Codex: global guidance (`~/.codex/AGENTS.override.md` -> `~/.codex/AGENTS.md`) is separate from the cumulative **32,768-byte** (`project_doc_max_bytes` default) project-file budget walking repo-root -> CWD (`AGENTS.override.md` suppresses same-dir `AGENTS.md`; untrusted projects skip project guidance). Keep repo `AGENTS.md` files `< 4 KB` and push procedures into progressive-disclosure `SKILL.md` files.
- `shared/TEAM_MEMORY.md` — machine/environment operational notes (Windows ARM64 vs. WSL paths, WindowsApps PowerShell vs. inbox Windows PowerShell under unelevated sandbox, CMD vs. PowerShell hook shell constraints, same-user read-isolation boundaries on Windows, Codex Desktop App `config.toml` preservation, AGY plugin root `hooks.json`).
- `shared/personal/.gitkeep` — local personal notes directory (gitignored).

### 3. Canonical Cross-Tool Skills (`skills/e-ai-*`)
Standard `SKILL.md` format (YAML `name` + `description`), prefixed `e-ai-*` to prevent collisions:
- `skills/e-ai-session-handoff/SKILL.md`
- `skills/e-ai-architecture-review/SKILL.md`
- `skills/e-ai-fullstack-implement/SKILL.md`
- `skills/e-ai-test-and-verify/SKILL.md`
- `skills/e-ai-pr-release-gate/SKILL.md`
- `skills/e-ai-project-bootstrap/SKILL.md`

**Discovery & Coexistence Rules (Verified against `rust-v0.173.0`):**
- Install Codex user-level skills to **`~/.agents/skills/e-ai-*`** (the supported OS-user location) rather than deprecated `~/.codex/skills/`.
- Because same-name skills across user and repo catalogs **coexist rather than override**, global `e-ai-*` skills must **never** be duplicated into target project `.agents/skills/`, and `installer.py` / `tests/` will enforce unique `e-ai-*` names and verify physical-path deduplication.
- Respect any user-configured `[[skills.config]]` disables in `~/.codex/config.toml` without modifying `config.toml`.

### 4. Shared Technical Safety Guardrails (`guardrails/`)

#### Pre-Execution Controls & Thread-Pinned Route Verification
*Principle: Unattended headless dispatch requires **verified pre-execution controls** on every enabled route. Any route without verified containment or verified absence on the dispatched thread causes immediate dispatch refusal (falling back to `--mode assist`).*

| Route / Risk | Antigravity (`agy`) Pre-Exec Control | Codex (`codex`) Pre-Exec Control | Unattended Headless Policy |
| :--- | :--- | :--- | :--- |
| **Shell commands** (`run_command` / `exec_command` -> `Bash`) | `PreToolUse` (`run_command`) evaluates `policy.json` | `PreToolUse` (`^Bash$`, `onFailure: "block"`) + sandbox | Enforced; `origin` push permanently denied; `requires_approval` blocks in-session and signals verified `HookRunSummary` |
| **Outbound network / external side effects** | Network sandbox / `PreToolUse` | `-c sandbox_workspace_write.network_access=false` / `read-only` network-off | **Blocked if outbound network-denial probe fails** in `doctor --verify-windows-dispatch` |
| **MCP servers** | `PreToolUse` (`mcp_.*`) + plugin disable | Paginated **`mcpServerStatus/list` pinned to `threadId`** (`nextCursor`) before first turn | **Refuse thread/turn** if any non-allowlisted or write-capable MCP server appears on the thread |
| **Non-MCP plugin & tool routes** (bundled plugins `browser`, `computer-use`, `unified-computer-use`, `codex-app-tools`, `documents`, `pdf`, `spreadsheets`, `presentations`, `template-creator`, `visualize`, plus `web_search` and interactive stdin) | Disabled in headless mode / `PreToolUse` | Explicitly disabled per thread via runtime config overrides (`[plugins."..."] enabled = false`, `web_search` off, non-interactive turn) + thread config/capability check | **`mcpServerStatus/list` alone does not cover plugins/built-ins**: refuse headless dispatch whenever disabling these non-MCP routes cannot be positively established on that thread |
| **Built-in file write/edit tools** | `PreToolUse` (`write_file\|edit_file`) | Codex workspace sandbox (`read-only` / `workspace-write`) verified by live in-tree + out-of-tree write probe | Allowed only when context-bound write-isolation probe passes; `read-only` blocks writes |
| **Sensitive reads** (worktree secrets + same-user profile credentials) | `PreToolUse` (`read_file`) + worktree pre-scan | Pre-dispatch worktree secret scan (`.env`, `*.pem`, `*.key`) + out-of-tree sentinel read-denial probe / credential-free context check | **Unconditionally fail-closed**: refuse unattended headless dispatch unless worktree pre-scan passes **AND** EITHER `read_isolated == true` OR `credential_free_context == true` (verified zero reachable user credentials such as `~/.ssh/id_*`, `~/.codex/auth.json`, `~/.gemini/oauth_creds.json`). Otherwise require `--mode assist`. |

#### Declarative Policy (`guardrails/policy.json`)
Common decisions: `allow`, `requires_approval`, `deny`:
- **`deny` (permanent — never bypassable or approvable for automated executors)**:
  - Filesystem wipes (`rm -rf /`, `rm -rf ~`, `Remove-Item -Recurse -Force C:\`, `format `, `diskpart`)
  - **All autonomous `git push` to `origin`** (any branch, matching `AGENTS.md`) and `git push --force` / `--mirror`
  - Autonomous PR merge / repo deletion (`gh pr merge`, `gh repo delete`)
  - Destructive database statements (`DROP DATABASE`, `DROP SCHEMA ... CASCADE`, `TRUNCATE TABLE` without explicit test marker)
  - Credential/secret access or exfiltration (`.codex/auth.json`, `.gemini/oauth_creds.json`, `.gemini/google_accounts.json`, `~/.ssh/id_*`, `*.pem`, `*.key`, `.env.production`)
- **`requires_approval` (routed per adapter)**:
  - External publish / local deploy / migration operations (`docker push`, `npm publish`, `prisma migrate deploy`, `alembic upgrade head`, `terraform apply`, non-`origin` pushes if configured).

#### Evaluator, Redacted Audit & Unambiguous `HookRunSummary` Attribution (`guardrails/core.py` & `guardrails/adapters.py`)
- **Metadata-only audit log (`~/.e-ai-accelerator/logs/guardrails.jsonl`)**:
  - Logs `timestamp`, `client`, `event`, `rule_id`, `decision`, and normalized `repo_id` **only** — **never** records raw shell arguments, `tool_input`, file contents, or transcripts.
- **No tool-writable receipt or approval files**:
  - The orchestrator **never** passes writable receipt or approval-request file paths in child environment variables (`E_AI_ORCH_*` paths removed).
- **Trusted Codex channel (`codex app-server` RPC) & `HookRunSummary` mapping (`rust-v0.173.0`)**:
  - Managed headless Codex attempts run through a parent-child **`codex app-server`** RPC channel owned exclusively by the orchestrator.
  - Because `rust-v0.173.0` `HookRunSummary` exposes **`id`, `eventName`, `sourcePath`, `displayOrder`, `status`** (with no handler `key` field), preflight resolves from effective `hooks/list` on the **same thread** the exact unique `(eventName, canonical_sourcePath, expected_displayOrder)` tuple for our managed `SessionStart` and `PreToolUse` handlers (refusing dispatch if missing or ambiguous).
  - Every `hook/completed` notification received during the turn is matched strictly on `(threadId, turnId, eventName, canonical_sourcePath, displayOrder)`, enforcing unique non-reusable run `id`s:
    - **`SessionStart` verification**: requires at least one verified managed run with successful `status` (`completed`, zero failure/block). Missing, ambiguous, failed, or blocked `SessionStart` immediately marks dispatch **failed (`blocked`)** even if the turn reports completed.
    - **`PreToolUse` exact `tool_use_id` attribution & decision-bearing status**: requires an exact version-pinned comparison (`rust-v0.173.0` `codex-rs/hooks/src/events/common.rs`) between the `tool_use_id` suffix parsed from `HookRunSummary.id` and the engine's authoritative call ID on that `(threadId, turnId)` (covering both allowed and blocked calls), never pairing by completion/arrival order. Refuses attribution (`blocked` / `indeterminate`) whenever the run `id` format is unparseable, the authoritative call ID cannot be established, or a `PreToolUse` event does not match an authoritative call — emitting **zero approval requests** for unmatched or unattributable calls:
      - Allowed shell call: requires exact `tool_use_id` match + verified `status == "completed"` (non-blocking).
      - `requires_approval`: requires exact `tool_use_id` match + verified blocked/denied `status` carrying metadata-only `[E-AI-APPROVAL-REQUIRED rule=<id> category=<cat> dest=<norm_dest> hash=<sha256>]` inside the engine-originated `hook/completed` summary — **ignoring** any identical text emitted in model prose, tool stdout, or workspace files. Orchestrator records the structured `ApprovalRequest` directly into SQLite and transitions to `awaiting_human`.
      - Hard deny, hook failure, or unattributable/wrong-call `PreToolUse`: transitions to `blocked` (emitting zero approval requests).
  - **AGY channel**: AGY headless dispatch is only enabled when an equivalent engine-originated / tool-unreachable enforcement channel is verified by a negative forgery test; otherwise AGY remains in `--mode assist`.
- **Adapter event contracts (`rust-v0.173.0`)**:
  - `PreToolUse`: `allow` -> `exit 0` with empty stdout (neutral; never emits bare `ask`/`allow`); `deny` or `requires_approval` -> `exit 2` with reason (or `hookSpecificOutput.permissionDecision: "deny"`).
  - `SessionStart`: `exit 0` with stdout text / `additionalContext` (`exit 2` is failure).
  - `Stop`: checks `stop_hook_active` and enforces bounded retries (max 1 continuation).

### 5. Tool Integrations (`agy/` & `codex/`)
- **AGY (`agy/plugin/`)**:
  - `agy/plugin/plugin.json` (`{"name": "e-ai-accelerator", "author": "etgoa", "repository": "https://github.com/etgoa/e-ai-accelerator"}`)
  - `agy/plugin/rules/AGENTS.md.template` (< 3 KB pointer to `{{ACCELERATOR_ROOT}}/shared/` and active project `SESSION-CONTEXT.md`)
  - `agy/plugin/hooks.json.template` (at plugin root per AGY native plugin discovery, matcher `run_command|read_file|write_file|edit_file|mcp_.*`)
  - `agy/hooks/run_hook.py` (fail-safe: returns `ask` in interactive / `deny` in headless orchestrator mode if policy fails to parse)
- **Codex (`codex/`)**:
  - `codex/AGENTS.md.template` (< 3 KB managed block for `~/.codex/AGENTS.md`)
  - `codex/hooks.json.template` (`rust-v0.173.0` wrapper schema):
    - `SessionStart` (`matcher: "^(startup|resume)$"`)
    - `PreToolUse` (`matcher: "^Bash$"`, `"onFailure": "block"`)
    - `Stop` (no `matcher`)
    - **Windows escaping & shell contract**: `commandWindows` renders single-quoted PowerShell literals with apostrophes escaped as `''` (`& '{{PYTHON_WIN_PS_ESCAPED}}' '{{SCRIPT_WIN_PS_ESCAPED}}' <Event>; exit $LASTEXITCODE`). Because `commandWindows` selects by OS regardless of session shell, `doctor` performs a live hook launch test and headless dispatch inspects the effective Windows shell and **refuses launch on unsupported shells (such as `cmd.exe`)**.
  - `codex/hooks/run_hook.py` (stdlib entrypoint using `shell=False` / clean argv, invoking `guardrails.adapters.handle_codex_event`)
  - `codex/MCP_SETUP.md` (opt-in `codex mcp add` commands + TOML reference)

### 6. Project Templates & Bootstrapper (`templates/` & `scripts/`)
- `templates/project/AGENTS.md.template`
- `templates/project/SESSION-CONTEXT.md.template` (Active Session Roster table, header with `Session ID`, `Repo Common ID`, `Worktree`, `Branch / HEAD State`, `Last Actor`, `Last Role`, `Updated At`, `Status`, goal, completed work, open decisions, next recommended action, verification evidence, archive pointer)
- `scripts/init_project.py`, `scripts/init-project.ps1`, `scripts/init-project.sh` (merges `AGENTS.md`, creates `SESSION-CONTEXT.md` only if missing unless `--force`, audits `.gitignore` for `.env` / secret exclusions, validates resolved paths stay inside target root)

### 7. Cross-Platform Onboarding, Update, Doctor & Restore (`onboarding/`)
- `onboarding/installer.py` — stdlib Python 3.12 supporting `install`, `update`, `restore`, `status`, `doctor` (with `--report` and `--verify-windows-dispatch`), `--root`, `--home`, `--targets agy,codex`, `--dry-run`, `--backup-id`, `--force-reindex`:
  - **External manifest, coordinate ownership & sibling preservation**: stores managed coordinates `(event, group_index, handler_index)`, handler definition SHA-256, and hook script SHA-256 hashes in `~/.e-ai-accelerator/manifest.json`. Always verifies definition SHA-256 at the recorded coordinate before updating or removing a handler/group; verifies all handlers in a group are manifest-owned before removing the group (preserving user-added sibling handlers); tail-appends on install; warns on definition changes requiring `/hooks` re-trust; stops on conflict if unrelated hooks follow a managed group during `restore` (unless `--force-reindex`).
  - **Skills installation**: copies `skills/e-ai-*` to `~/.gemini/config/plugins/e-ai-accelerator/skills/` (AGY) and `~/.agents/skills/` (Codex OS-user root).
  - **Live Hook-Trust, Integrity & Shell Preflight (`doctor` + orchestrator gate)**: queries Codex's live `hooks/list` via `codex app-server` in the actual dispatch `cwd` and `CODEX_HOME`, resolves unique `(eventName, canonical_sourcePath, expected_displayOrder)` tuples, verifies enabled + trusted state, verifies disk script SHA-256 against `manifest.json`, verifies the effective Windows shell is supported, and runs a live hook launch test.
  - **Context-Bound Windows Capability Probe (`doctor --verify-windows-dispatch`)**: tests **both `read-only` and `workspace-write`** in a disposable Git fixture inside the effective dispatch context:
    1. In-tree write success (`workspace-write`) and in-tree write denial (`read-only`).
    2. Out-of-tree write denial (both policies).
    3. Outbound network denial probe (`network_access=false`).
    4. **Out-of-tree sentinel read-denial probe** -> sets `read_isolated: true|false`; **credential-free context probe** -> sets `credential_free_context: true|false` (explicitly checking whether `~/.ssh/id_*`, `~/.codex/auth.json`, `~/.gemini/oauth_creds.json`, or worktree secrets are reachable).
    Writes `~/.e-ai-accelerator/capabilities.json` keyed by full context fingerprint:
    `{codex_binary_path, codex_version, effective_shell, effective_path_hash, sandbox_mode, requested_policy, network_access, writable_roots_fingerprint, read_isolated, credential_free_context, network_isolated, write_isolated, probed_at, status}`.
    Any missing, expired (> 24h), or fingerprint-mismatched entry is treated as **unqualified**, blocking unattended headless dispatch and falling back to `--mode assist`.
- `onboarding/setup.ps1`, `update.ps1`, `restore.ps1`, `setup-orchestrator.ps1`
- `onboarding/setup.sh`, `update.sh`, `restore.sh`, `setup-orchestrator.sh`
- `onboarding/README.md` — platform paths, backup/restore behavior, global vs. project asset matrix, Codex `/hooks` trust & re-trust walkthrough, Windows sandbox & read-isolation / credential-free qualification notes, Section 5 acceptance checklist.

### 8. Lightweight Multi-Agent Orchestrator (`orchestrator/`)

```mermaid
stateDiagram-v2
    [*] --> queued: task add
    queued --> in_progress: fenced claim (attempt_id + fencing_token + lease)
    in_progress --> awaiting_review: verified SessionStart + exact tool_use_id PreToolUse HookRunSummary + baseline diff
    in_progress --> awaiting_human: exact tool_use_id PreToolUse HookRunSummary requires_approval
    in_progress --> blocked: preflight fail, unattributable/missing HookRunSummary, or tool/sandbox error
    awaiting_review --> done: reviewer approves (no external release action)
    awaiting_review --> approved_pending_execution: human approves bound external action
    awaiting_review --> queued: changes requested
    awaiting_human --> approved_pending_execution: human binds (task_id, attempt_id, action, dest, hash)
    awaiting_human --> queued: rework requested
    approved_pending_execution --> done: human confirms external action OR single-use executor verified
    approved_pending_execution --> blocked: revalidation or execution verification failed
    blocked --> queued: blocker resolved
```

- `orchestrator/__init__.py`, `orchestrator/__main__.py`
- `orchestrator/models.py` — `Role`, `Actor`, `TaskStatus` (`queued`, `in_progress`, `awaiting_review`, `awaiting_human`, `approved_pending_execution`, `done`, `blocked`), `Session`, `Task`, `Attempt`, `ApprovalRequest`, `ApprovalBinding`, `PendingHandoffSync`, `Event`, session presets (`agy-arch-codex-impl`, `codex-arch-agy-impl`, `tri-tool`, `solo-agy`, `solo-codex`).
- `orchestrator/store.py` — SQLite WAL-mode DB keyed by canonical **common Git dir** (`git rev-parse --path-format=absolute --git-common-dir`) under `~/.e-ai-accelerator/runtime/<repo-name>-<common-hash>/orchestrator.db`:
  - **Monotonic Lease Fencing**: every `heartbeat` and `record_result` SQLite update checks `WHERE task_id = ? AND active_attempt_id = ? AND fencing_token = ? AND lease_expires_at > ?` (`rowcount == 1`).
  - **Live-Process Containment**: attempts record `(owner_pid, process_start_time, worktree_id)`. Before reassigning a stale lease or granting a recovery claim, verifies whether `(owner_pid, process_start_time)` is still running, terminates its Windows process tree (`taskkill /T /F` / Job Object), and confirms termination (refusing takeover with `worktree_busy` if still alive).
  - **Never** holds SQLite transactions or file locks across model turns.
- `orchestrator/handoff.py` — serialized worktree synchronization & **fenced post-expiry reconciliation** for `<worktree>/SESSION-CONTEXT.md`:
  - Keys ownership by **private Git dir & worktree root** (`--git-dir` + `--show-toplevel`), explicitly handling **detached HEAD** (`detached:<short-sha>`), **unborn HEAD** (`unborn:<initial-branch>`), branch switches, and moved worktrees; rejects resolved paths escaping the worktree root.
  - **Single per-worktree critical section (`.SESSION-CONTEXT.md.lock`)**: serializes **both** normal attempt publication AND stale-lease takeover / `handoff reconcile` (lock is never held during model calls).
  - **Normal publication** (inside `.SESSION-CONTEXT.md.lock`): re-verifies in SQLite that `(attempt_id, fencing_token, lease_expires_at > now)` is still active immediately before `os.replace`, creates `pending_handoff_sync` (`status = 'pending'`), checks `actual_hash == expected_old_hash`, replaces via same-dir temp file + bounded `WinError 5`/`32` sharing-violation retries, and clears via CAS. If a paused worker lost its lease before acquiring `.SESSION-CONTEXT.md.lock`, it sees `fencing_token` mismatch / expired lease and aborts without touching `SESSION-CONTEXT.md`. If a worker holds `.SESSION-CONTEXT.md.lock`, takeover waits/refuses (`worktree_busy`) until lock release or worker tree termination.
  - **Fenced Recovery Claim (`handoff reconcile`)** — works even after the originating attempt's lease has expired:
    1. Acquire `.SESSION-CONTEXT.md.lock`.
    2. Confirm the originating `(owner_pid, process_start_time)` process tree is dead (terminating and verifying exit if still running, or aborting `worktree_busy`).
    3. Atomically acquire a **recovery claim** in SQLite on `pending_handoff_sync`: set `recovery_owner_id`, increment `recovery_fencing_token` (and bump the task's `fencing_token` so the old attempt is permanently fenced out), and set `recovery_lease_expires_at`, conditional on `status = 'pending'` and originating lease expired/dead.
    4. Read `actual_hash` of `SESSION-CONTEXT.md` under lock and resolve 3-way:
       - `actual_hash == expected_old_hash` -> apply `intended_payload_path` via same-dir temp + atomic `os.replace` (with sharing retries), then clear via SQLite CAS `WHERE sync_id = ? AND recovery_owner_id = ? AND recovery_fencing_token = ? AND status = 'pending'`.
       - `actual_hash == intended_new_hash` -> replacement already succeeded before crash; acknowledge idempotently without rewriting and clear via the same CAS.
       - Any other `actual_hash` -> unmanaged concurrent edit; preserve `intended_payload_path` and CAS-mark `status = 'conflict'` without overwriting.
    5. Release `.SESSION-CONTEXT.md.lock`.
- `orchestrator/adapters/`:
  - `base.py`: `AgentAdapter` ABC using `argv` with `shell=False`, preferring native `.exe` over `.cmd`, draining streams concurrently, and terminating the full Windows process tree on timeout.
  - `agy.py`: `agy -p <prompt> --output-format json` (`--mode plan` for read/review roles; never `--dangerously-skip-permissions`; headless mode stays `--mode assist` until an unforgeable engine-originated enforcement channel is verified).
  - `codex.py` (via parent-child **`codex app-server`** RPC):
    - **Thread-Pinned Preflight**:
      1. Applies runtime config overrides (disabling non-MCP plugins/routes, `network_access=false`) **before thread creation** (or re-verifies the final thread after any configuration change and before its first turn). Until live disposable-fixture qualification succeeds, `--mode assist` applies.
      2. Queries live `hooks/list` on the thread context; resolves unique `(eventName, canonical_sourcePath, expected_displayOrder)` for `SessionStart` and `PreToolUse`, verifies enabled + trusted state, and verifies disk SHA-256 matches `manifest.json`.
      3. Initializes/opens the final thread and paginates **`mcpServerStatus/list` with `threadId`** (consuming all `nextCursor` pages), **refusing the turn** if any non-allowlisted or write-capable MCP server is present.
      4. Positively verifies that all non-MCP plugin & built-in routes (`browser`, `computer-use`, `unified-computer-use`, `codex-app-tools`, `documents`, `pdf`, `spreadsheets`, `presentations`, `template-creator`, `visualize`, `web_search`, interactive stdin) are disabled on the final thread before its first turn, **refusing dispatch** if disabled state cannot be established.
      5. Runs pre-dispatch worktree secret-file scan (refuses if live `.env`, `*.pem`, `*.key` present).
      6. Checks effective Windows shell is supported and checks context-bound `capabilities.json` (`network_isolated`, `write_isolated`, and unconditionally requires `read_isolated == true` OR `credential_free_context == true` for unattended headless dispatch; otherwise refuses headless and defaults to `--mode assist`).
    - **Invocation & Exact `tool_use_id` `HookRunSummary` Verification**:
      - Captures pre-attempt workspace baseline (`git status --porcelain` / file hashes).
      - Starts turn over private `app-server` RPC with explicit `sandbox` (`read-only` or `workspace-write`, `network_access=false`) and captures `(threadId, turnId)`.
      - Validates `HookRunSummary` events strictly on `(threadId, turnId, eventName, canonical_sourcePath, displayOrder)` with non-reusable `id`s:
        - Requires a verified `SessionStart` run with successful `status` (`completed`).
        - Requires exact version-pinned `tool_use_id` matching (`rust-v0.173.0` `events/common.rs` suffix parsed from `HookRunSummary.id` matched to the engine's authoritative call ID on that `(threadId, turnId)`, covering both allowed and blocked calls) — never pairing by completion/arrival order.
        - Rejects missing, failed, blocked startup, unparseable run `id`s, missing authoritative call IDs, or unmatched/wrong-call `HookRunSummary` runs as `blocked` / `indeterminate` (emitting zero approval requests for unmatched calls), and validates expected changes against the pre-attempt baseline.
  - `copilot.py`: extensible adapter for GitHub Copilot CLI.
  - `human.py`: bound out-of-process approval & fulfillment handler:
    - `task approve` moves `awaiting_human` -> `approved_pending_execution` bound to exact `(task_id, attempt_id, action_category, destination, action_hash)`.
    - **Permanent `deny` actions** (`origin` push, PR merge, prod deploy) can **only** be performed by the human externally and closed via `task confirm-human-action`, which verifies actual git/external state before moving `approved_pending_execution` -> `done`.
    - **Non-prohibited gated actions** may be fulfilled once by an authorized executor consuming the single-use approval token after revalidating binding + permanent deny list, verifying exit status + post-condition before transitioning to `done` (or `blocked`).
- `orchestrator/router.py`, `orchestrator/cli.py` (`session start|show|reassign`, `task add|list|dispatch|complete|approve|confirm-human-action|execute-approved|reject`, `handoff sync|reconcile|archive`, `events`; `--mode assist|exec`).
- `orchestrator/e-orch.ps1`, `orchestrator/e-orch.sh`, `orchestrator/README.md`.

### 9. Automated Verification Suite (`tests/`)
Zero-dependency `unittest` suite (`python -m unittest discover -s tests -v`):
- `tests/test_guardrails.py`:
  - Safe/unsafe synthetic fixtures across AGY JSON + Codex wire structs (`SessionStart`, `PreToolUse` `^Bash$`, `Stop` with `stop_hook_active` retry cap).
  - Verifies Codex `PreToolUse` never emits bare `ask`/`allow`, blocks all `origin` pushes on any branch, writes metadata-only `guardrails.jsonl` (asserting **zero** raw shell args, `tool_input`, or transcripts), and emits structured `[E-AI-APPROVAL-REQUIRED ...]` metadata markers cleanly.
  - **Negative attribution & forgery tests**:
    - Identical `[E-AI-APPROVAL-REQUIRED ...]` text emitted in model prose/tool stdout/files is ignored.
    - Genuine `hook/completed` (`HookRunSummary`) from the **wrong handler** (`sourcePath` or `displayOrder` mismatch) is rejected.
    - Genuine `hook/completed` from the **wrong thread/turn**, reused run `id`, **equal-count wrong-call substitution** (`tool_use_id` mismatch), or unparseable/missing authoritative call ID is rejected as `blocked`/`indeterminate` with **zero approval requests emitted** for unmatched calls.
    - **Reversed / out-of-order completion** of two shell calls on the same turn is attributed strictly by exact `tool_use_id` (never cross-bound by arrival order).
    - Failed, blocked, or missing `SessionStart` `HookRunSummary` fails the dispatch even when the turn itself reports completed.
- `tests/test_installer.py`:
  - Isolated fake `$HOME` pre-seeded with `mcp_config.json`, `config.toml`, user `AGENTS.md`, user skill, and user hook.
  - Tests first install (`~/.agents/skills/e-ai-*`, tail-appended `hooks.json` with `hooks` wrapper and `commandWindows`), custom `--root` with spaces/apostrophes/Unicode, repeat install idempotency, coordinate definition-hash ownership check, **user-added sibling handler inside a managed group preserved on `restore`**, definition-change re-trust warning, index-preserving `restore`, physical-path skill dedup, and `config.toml` non-mutation by installer.
- `tests/test_orchestrator.py`:
  - Two concurrent dispatchers racing on the same task + late/expired attempt publication rejection.
  - **Paused-publisher distinction**:
    - Publisher paused *before* acquiring `.SESSION-CONTEXT.md.lock` -> fenced out cleanly by takeover's incremented `fencing_token`.
    - Publisher paused *while holding* `.SESSION-CONTEXT.md.lock` -> takeover waits/refuses (`worktree_busy`) until lock release or worker tree termination before proceeding.
  - **Fenced post-expiry recovery**:
    - Crash **before** `os.replace` followed by **originating lease expiry** -> `handoff reconcile` takes fenced recovery claim after confirming dead worker, applies write, clears via CAS.
    - Crash **after** `os.replace` before clearing `pending_handoff_sync` followed by **originating lease expiry** -> `handoff reconcile` takes fenced recovery claim, observes `actual_hash == intended_new_hash`, clears via CAS idempotently.
    - Unmanaged external edit (`conflict`) + still-running stale-lease process containment (`worktree_busy` / tree termination).
  - Windows sharing-violation retry simulation, linked worktree isolation, detached/unborn HEAD, branch switch, and path-traversal rejection.
  - **Thread-pinned preflight refusal tests**: paginated `mcpServerStatus/list` (`nextCursor`) catching a disallowed write-capable MCP on page 2 -> refused; non-MCP plugin active / unverified disable -> refused; `read_isolated == false` + `credential_free_context == false` -> refused unconditionally regardless of repo content; worktree secret-file pre-scan refusal; unsupported Windows shell (`cmd.exe`) refusal.
  - Full `awaiting_human` -> `approved_pending_execution` -> `done` lifecycle (human external confirmation & single-use authorized executor fulfillment).
- `tests/test_repo_integrity.py`:
  - Validates `SKILL.md` frontmatter + unique `e-ai-*` names, `AGENTS.md` size limits (`< 4 KB` repo / `< 32 KiB` cumulative budget), JSON templates, path edge cases (spaces, apostrophes, Unicode, long paths, CMD metacharacters, case aliases), and safe `init_project.py` merging.
- **Live Client Smoke Verification (post-unit-tests, disposable profiles)**:
  - Separate live fixture checks for **both** AGY (`agy`) and Codex (`codex-cli 0.173.0`) verifying live `hooks/list` -> `HookRunSummary` mapping, `app-server` paginated `mcpServerStatus/list` + disabled plugin verification, apostrophe-path hook launch, guardrail parity, skill discovery, and Windows `read-only` + `workspace-write` + network + read-isolation/credential-free probes before marking Section 5 acceptance criteria complete.

---

## Verification & Acceptance Checklist (Adapted from Handoff Section 5)

- [ ] `python -m unittest discover -s tests -v` passes with 0 failures/errors.
- [ ] `.\onboarding\setup.ps1 --dry-run` and `doctor --report` succeed without mutating live configs.
- [ ] `doctor --verify-windows-dispatch` records context-bound `read-only`, `workspace-write`, `network_isolated`, `read_isolated`, and `credential_free_context` status on this host.
- [ ] `agy` and `codex` preserve existing `~/.gemini/config/mcp_config.json` and installer leaves `~/.codex/config.toml` untouched (user `/hooks` trust writes documented separately).
- [ ] Both tools identify the correct accelerator root, `shared/` standards, and project `SESSION-CONTEXT.md` from a separate project (including non-default paths).
- [ ] A harmless change passes across worktrees/tools via `SESSION-CONTEXT.md` with accurate attribution, hash verification, fenced post-expiry recovery, and no lost edits.
- [ ] `e-ai-*` skills are discoverable via `~/.agents/skills/` (Codex) and plugin `skills/` (AGY) without duplicate repo overrides.
- [ ] Guardrail decisions, unambiguous `HookRunSummary` attribution, negative forgery rejections, and live fixture enforcement are verified independently for **both** AGY and Codex.
- [ ] Setup / update / restore verify manifest definition-hash ownership, preserve user-added sibling handlers, preserve unrelated user files, and keep hook trust indices intact.
- [ ] Orchestrator role mapping, fenced SQLite event store, thread-pinned MCP + plugin exclusion, `approved_pending_execution` fulfillment/verification, and `app-server` dispatch capture work end-to-end.

---

## Final Re-Review Checklist (Codex — `v1.5`)

Items 1, 2, and 4 from `Re-Review #4 Findings (Codex)` are resolved at plan level. In your focused re-review of `v1.5`, please confirm the single remaining item (plus pre-thread override ordering):

1. **Exact version-pinned `tool_use_id` attribution & pre-thread override verification (§§4, 8, 9):**
   - `PreToolUse` `HookRunSummary` runs require exact version-pinned `tool_use_id` matching (`rust-v0.173.0` `events/common.rs` suffix in `HookRunSummary.id` vs. the engine's authoritative call ID on that `(threadId, turnId)` for both allowed and blocked calls), with all ordered-pairing logic removed and unattributable/wrong-call events rejected with zero approval requests emitted.
   - §9 explicitly covers equal-count wrong-call substitution, reversed/out-of-order completion, and unparseable/missing call IDs.
   - §8 explicitly applies runtime overrides before thread creation (or re-verifies the final thread after config changes and before its first turn), keeping `--mode assist` active until live disposable-fixture qualification succeeds.
