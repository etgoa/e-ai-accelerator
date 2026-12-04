# Onboarding & Operations Guide — `e-ai-accelerator`

## Global vs. Per-Project Assets

| Asset | Scope | Destination | Preserves Existing User Config? |
| :--- | :--- | :--- | :--- |
| AGY Plugin | Global | `~/.gemini/config/plugins/e-ai-accelerator/` | Yes (`mcp_config.json` untouched) |
| Codex Global Rules | Global | `~/.codex/AGENTS.md` (delimited block) | Yes (user rules outside markers preserved) |
| Codex User Skills | Global | `~/.agents/skills/e-ai-*/` | Yes (never touches `~/.codex/config.toml` or user skills) |
| Codex Hooks | Global | `~/.codex/hooks.json` (tail-appended) | Yes (index-safe merge; manifest tracks SHA-256) |
| Project Rules & Handoff | Per-project | `<repo>/AGENTS.md` + `<repo>/SESSION-CONTEXT.md` | Yes (`init_project.py` merges `AGENTS.md` & preserves existing handoff) |

## Quickstart

### Windows (PowerShell)
```powershell
.\onboarding\setup.ps1 --dry-run
.\onboarding\setup.ps1
python onboarding/installer.py doctor --report
```

### WSL / Linux / macOS (Bash)
```bash
bash onboarding/setup.sh --root "$HOME/e-ai-accelerator" --dry-run
bash onboarding/setup.sh --root "$HOME/e-ai-accelerator"
python3 onboarding/installer.py doctor --root "$HOME/e-ai-accelerator" --report
```

*(Pass `--root` explicitly on WSL so the installer uses your Linux checkout rather than a Windows-mounted path.)*

## Codex `/hooks` Trust & Re-Trust Workflow

1. After `setup` (or any `update` that reports `RE-TRUST REQUIRED`), open `codex` and run **`/hooks`** to review and approve the managed `e-ai-accelerator` hook handlers.
2. Codex stores user trust hashes under `[hooks.state]` in `~/.codex/config.toml` (the installer itself never edits `config.toml`).
3. Idempotent `update` runs preserve group/handler indices so prior trust survives when hook definitions have not changed.

## Update & Rollback

- **Update after `git pull`:** `.\onboarding\update.ps1` (or `bash onboarding/update.sh --root ...`)
- **Rollback (`restore`):** `.\onboarding\restore.ps1` removes only manifest-tracked artifacts and preserves user sibling handlers and unrelated hook trust indices (refusing if removing a group would shift trailing user hook indices unless `--force-reindex` is passed).

## Bootstrapping a Full-Stack Project

```powershell
.\scripts\init-project.ps1 -Target "C:\path\to\my-fullstack-app"
```
