"""Protocol adapters translating shared guardrail decisions for AGY and Codex hooks."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .core import (
    Decision,
    append_audit_event,
    compute_action_hash,
    evaluate_command,
    evaluate_file_access,
    format_approval_marker,
    load_policy,
)


def _extract_agy_command(args: dict[str, Any]) -> str:
    for key in ("CommandLine", "commandLine", "command", "cmd"):
        val = args.get(key)
        if isinstance(val, str) and val.strip():
            return val
    return ""


def _extract_agy_path(args: dict[str, Any]) -> str:
    for key in ("Path", "TargetFile", "path", "file_path"):
        val = args.get(key)
        if isinstance(val, str) and val.strip():
            return val
    return ""


def _session_context_summary(cwd: str, accelerator_root: Path) -> str:
    parts = [
        f"e-ai-accelerator active (root: {accelerator_root}). "
        f"Read {accelerator_root / 'shared' / 'ENGINEERING_PLAYBOOK.md'} "
        "and follow its Prose Review section before delivering text."
    ]
    if cwd:
        handoff = Path(cwd) / "SESSION-CONTEXT.md"
        if handoff.is_file():
            parts.append(f"Project handoff detected at {handoff}; verify Active Session Roster before acting.")
    return " ".join(parts)


def handle_agy_event(
    stdin_text: str,
    event_type: str,
    accelerator_root: Path,
    *,
    policy_path: Path | None = None,
    audit_log: Path | None = None,
    headless_mode: bool = False,
) -> tuple[int, str]:
    """Handle an Antigravity lifecycle hook event and return (exit_code, stdout_json)."""
    try:
        payload = json.loads(stdin_text) if stdin_text.strip() else {}
        if not isinstance(payload, dict):
            payload = {}
    except json.JSONDecodeError:
        if event_type == "PreToolUse":
            decision = "deny" if headless_mode else "ask"
            return 0, json.dumps({"decision": decision, "reason": "Malformed hook stdin JSON; failing closed."})
        return 0, json.dumps({})

    cwd = str(payload.get("cwd") or "")
    try:
        policy = load_policy(policy_path)
    except Exception as exc:
        if event_type == "PreToolUse":
            decision = "deny" if headless_mode else "ask"
            return 0, json.dumps({"decision": decision, "reason": f"Guardrail policy load failed ({exc}); failing closed."})
        return 0, json.dumps({})

    if event_type == "SessionStart":
        msg = _session_context_summary(cwd, accelerator_root)
        append_audit_event("agy", "SessionStart", Decision("allow", "SESSION_START", "lifecycle", "Session started."), cwd=cwd, log_path=audit_log)
        return 0, json.dumps({"injectSteps": [{"systemMessage": {"systemMessage": msg}}]})

    if event_type == "PreToolUse":
        tool_call = payload.get("toolCall") if isinstance(payload.get("toolCall"), dict) else {}
        tool_name = str(tool_call.get("name") or "")
        args = tool_call.get("args") if isinstance(tool_call.get("args"), dict) else {}

        if tool_name == "run_command":
            decision = evaluate_command(_extract_agy_command(args), cwd, policy)
        elif tool_name in {"read_file", "view_file", "write_file", "edit_file"}:
            decision = evaluate_file_access(_extract_agy_path(args), tool_name, policy)
        elif tool_name.startswith("mcp_"):
            safe_mcp = "".join(ch for ch in tool_name if ch.isalnum() or ch in "_.-")[:48] or "tool"
            dest = f"mcp:{safe_mcp}"
            decision = Decision(
                action="requires_approval",
                rule_id="APPROVE_MCP_TOOL",
                category="mcp_tool",
                reason=f"External MCP tool '{safe_mcp}' requires confirmation.",
                normalized_destination=dest,
                action_hash=compute_action_hash("APPROVE_MCP_TOOL", "mcp_tool", dest, tool_name),
            )
        else:
            decision = Decision(action="allow", rule_id="ALLOW_OTHER_TOOL", category="tool", reason="Tool allowed.")

        append_audit_event("agy", "PreToolUse", decision, cwd=cwd, log_path=audit_log)

        if decision.action == "deny":
            return 0, json.dumps({"decision": "deny", "reason": f"[{decision.rule_id}] {decision.reason}"})
        if decision.action == "requires_approval":
            agy_decision = "deny" if headless_mode else "ask"
            prefix = format_approval_marker(decision) if headless_mode else f"[{decision.rule_id}]"
            return 0, json.dumps({"decision": agy_decision, "reason": f"{prefix} {decision.reason}"})
        return 0, json.dumps({"decision": "allow"})

    if event_type == "Stop":
        append_audit_event("agy", "Stop", Decision("allow", "SESSION_STOP", "lifecycle", "Stop handled."), cwd=cwd, log_path=audit_log)
        # Never loop when continuationActive is already True.
        return 0, json.dumps({"decision": "allow"})

    return 0, json.dumps({})


def _extract_codex_command(tool_input: Any) -> str:
    if isinstance(tool_input, dict):
        for key in ("command", "cmd", "script"):
            val = tool_input.get(key)
            if isinstance(val, str) and val.strip():
                return val
    elif isinstance(tool_input, str):
        return tool_input
    return ""


def handle_codex_event(
    stdin_text: str,
    event_type: str,
    accelerator_root: Path,
    *,
    policy_path: Path | None = None,
    audit_log: Path | None = None,
) -> tuple[int, str, str]:
    """Handle a Codex rust-v0.173.0 hook event and return (exit_code, stdout, stderr)."""
    try:
        payload = json.loads(stdin_text) if stdin_text.strip() else {}
        if not isinstance(payload, dict):
            payload = {}
    except json.JSONDecodeError:
        if event_type == "PreToolUse":
            return 2, "", "Guardrail fail-closed: malformed hook stdin JSON."
        return 0, "", ""

    cwd = str(payload.get("cwd") or "")
    try:
        policy = load_policy(policy_path)
    except Exception as exc:
        if event_type == "PreToolUse":
            return 2, "", f"Guardrail fail-closed: policy load error ({exc})."
        return 0, "", ""

    if event_type == "SessionStart":
        append_audit_event("codex", "SessionStart", Decision("allow", "SESSION_START", "lifecycle", "Session started."), cwd=cwd, log_path=audit_log)
        return 0, _session_context_summary(cwd, accelerator_root), ""

    if event_type == "PreToolUse":
        tool_name = str(payload.get("tool_name") or "")
        tool_input = payload.get("tool_input")
        if tool_name in {"Bash", "exec_command", "shell", "shell_command"}:
            decision = evaluate_command(_extract_codex_command(tool_input), cwd, policy)
        else:
            decision = Decision(action="allow", rule_id="ALLOW_OTHER_TOOL", category="tool", reason="Tool allowed.")

        append_audit_event("codex", "PreToolUse", decision, cwd=cwd, log_path=audit_log)

        # Codex rust-v0.173.0 rejects bare "ask" and bare "allow":
        # exit 0 with empty stdout is neutral allow; exit 2 with non-empty stderr blocks.
        if decision.action == "deny":
            return 2, "", f"Denied by {decision.rule_id}: {decision.reason}"
        if decision.action == "requires_approval":
            marker = format_approval_marker(decision)
            return 2, "", f"{marker} {decision.reason}"
        return 0, "", ""

    if event_type == "Stop":
        stop_active = bool(payload.get("stop_hook_active"))
        rule_id = "SESSION_STOP_CONTINUATION" if stop_active else "SESSION_STOP"
        append_audit_event("codex", "Stop", Decision("allow", rule_id, "lifecycle", "Stop handled."), cwd=cwd, log_path=audit_log)
        return 0, "", ""

    return 0, "", ""
