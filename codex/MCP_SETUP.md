# Codex Opt-In MCP Setup — `e-ai-accelerator`

`onboarding/installer.py` **never edits `~/.codex/config.toml`**, preserving your Codex Desktop App bundled plugins, `node_repl`, `[features] memories`, trusted projects, and `[hooks.state]` trust entries.

If you want optional interactive MCP servers in Codex CLI, add them explicitly via `codex mcp add` (never commit tokens):

## 1. Read-Only Documentation (`context7`)
```powershell
codex mcp add context7 -- npx -y @upstash/context7-mcp
```

## 2. GitHub (`github` — interactive/assist sessions only)
Set `$env:GITHUB_PERSONAL_ACCESS_TOKEN` in your environment first:
```powershell
codex mcp add github --env GITHUB_PERSONAL_ACCESS_TOKEN -- npx -y @modelcontextprotocol/server-github
```

## 3. Playwright (`playwright` — interactive E2E test sessions only)
```powershell
codex mcp add playwright -- npx -y @playwright/mcp@latest
```

## Headless Orchestrator Note
Managed headless Codex dispatches disable all write-capable / external MCPs and bundled plugins (`browser`, `computer-use`, `unified-computer-use`, `codex-app-tools`, `documents`, `pdf`, `spreadsheets`, `presentations`, `template-creator`, `visualize`) and verify exclusion via thread-pinned `mcpServerStatus/list` before the first turn.
