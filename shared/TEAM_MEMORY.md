# Team & Environment Memory — `e-ai-accelerator`

Known platform behaviors and operational quirks verified on Windows 11 ARM64 (`2026-12-03`):

1. **Antigravity (`agy 1.5.23`):**
   - Native plugins under `~/.gemini/config/plugins/<name>/` must place `hooks.json` directly at the **plugin root** (not inside `hooks/hooks.json`).
   - Statusline scripts have a **5-second timeout** (pauses after 30 consecutive errors); expensive telemetry such as `agy usage --json` (~37s) must run via a detached async cache refresh.
   - `~/.gemini/antigravity-cli/settings.json` is user-managed; configure statusline via `/statusline` inside the TUI rather than automated edits.
2. **OpenAI Codex (`codex-cli 0.173.0` + Desktop App):**
   - `~/.codex/config.toml` holds Desktop App bundled plugins, `node_repl`, `[features] memories`, trusted projects, and user `/hooks` trust state (`[hooks.state]`). The accelerator installer must never edit `config.toml`.
   - `hooks.json` places event arrays under a top-level `"hooks"` key; `PreToolUse` matches `^Bash$` (not raw `exec_command` / `shell`); `Stop` omits `matcher`.
   - User-level skills belong in **`~/.agents/skills/`** (not deprecated `~/.codex/skills/`).
   - Under `[windows] sandbox = "unelevated"`, WindowsApps `pwsh` can fail `CreateProcessAsUserW` (`Access is denied`) and split writable roots can be refused; inbox Windows PowerShell (`%SystemRoot%\System32\WindowsPowerShell\v1.0`) may behave differently and unelevated sandboxes may not isolate same-user profile reads. Always gate headless dispatch on `doctor --verify-windows-dispatch`.
   - `commandWindows` in `hooks.json` uses PowerShell single-quote escaping (`''`) and requires a PowerShell session shell (refuse launch on `cmd.exe`).
