# MCP Registry — `e-ai-accelerator`

Approved Model Context Protocol (MCP) servers, risk tiers, secret-handling rules, and per-client configuration references.

## 1. Security & Registration Rules

- **Per-client registration:** Register servers separately in each client (`~/.gemini/config/mcp_config.json` for AGY; `codex mcp add` / `~/.codex/config.toml` for Codex). Never assume MCP connections or hooks are shared across clients.
- **Zero plaintext secrets in repo:** Pass tokens/DSNs via environment variables or OS secret stores only. Never commit `.env` files, `PAT` tokens, or DSNs, and never disable TLS certificate verification by default.
- **Headless dispatch restriction:** During **unattended headless Codex dispatch**, write-capable external/app MCPs and bundled plugins (`browser`, `computer-use`, `unified-computer-use`, `codex-app-tools`, `documents`, `pdf`, `spreadsheets`, `presentations`, `template-creator`, `visualize`) are **disabled** and verified absent via thread-pinned `mcpServerStatus/list` before turn start.
- **Live config preservation:** `onboarding/installer.py` never modifies your existing `~/.gemini/config/mcp_config.json` or `~/.codex/config.toml`.

## 2. Approved Catalog

| Server | Risk Tier | Purpose | Headless Allowed? | Notes |
| :--- | :--- | :--- | :--- | :--- |
| `github` | `external-write` | Repo, PR, and issue inspection/operations | **No** (read/assist only) | Requires `GITHUB_PERSONAL_ACCESS_TOKEN` in env. Already enabled in local AGY. |
| `playwright` | `workspace-write` / browser | Local E2E browser testing & DOM inspection | **No** (assist/test-run only) | Already enabled in local AGY (`@playwright/mcp@latest`). |
| `context7` | `read-only` | Up-to-date framework/library documentation | Read-only review only | Useful for Next.js, React, FastAPI, Prisma/Drizzle lookups. |
| `sqlite` / `postgres` | `read-only` (default) | Schema inspection and read-only query verification | **Read-only only** | Enforce read-only DB role (`DB_READONLY=true` / read-only Postgres user). Write-capable DB MCP requires separate explicit approval & guardrails. |

## 3. Per-Client Snippets (Opt-In Manual Setup)

### Antigravity (`~/.gemini/config/mcp_config.json`)
```json
{
  "mcpServers": {
    "context7": {
      "command": "npx",
      "args": ["-y", "@upstash/context7-mcp"]
    }
  }
}
```

### Codex CLI (`codex mcp add`)
See [codex/MCP_SETUP.md](../codex/MCP_SETUP.md) for safe opt-in `codex mcp add` commands that preserve existing Codex Desktop App settings.
