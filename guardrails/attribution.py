"""Version-pinned Codex 0.173.0 HookRunSummary attribution and approval-marker verification."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

SUPPORTED_CODEX_MINORS = {"0.173"}
SHELL_FUNCTION_NAMES = {"exec_command", "shell_command", "shell"}

APPROVAL_MARKER_RE = re.compile(
    r"^\[E-AI-APPROVAL-REQUIRED\s+"
    r"rule=(?P<rule>[A-Za-z0-9_.:-]{1,96})\s+"
    r"category=(?P<category>[A-Za-z0-9_.:-]{1,96})\s+"
    r"dest=(?P<dest>[A-Za-z0-9_.:-]{1,96})\s+"
    r"hash=(?P<hash>[a-f0-9]{64})\]$"
)


@dataclass(frozen=True)
class AttributionResult:
    """Outcome of strict per-turn live HookRunSummary verification."""

    ok: bool
    status: str  # "verified" | "awaiting_human" | "blocked"
    approval_requests: list[dict[str, str]] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    matched_call_ids: set[str] = field(default_factory=set)


def canonical_path(path_str: str) -> str:
    """Return canonical case-normalized resolved path for Windows/POSIX comparisons."""
    return os.path.normcase(str(Path(path_str).resolve()))


def _is_supported_version(codex_version: str) -> bool:
    parts = codex_version.strip().split(".")
    minor = ".".join(parts[:2]) if len(parts) >= 2 else codex_version.strip()
    return minor in SUPPORTED_CODEX_MINORS


def parse_pretooluse_tool_use_id(
    run_id: str,
    *,
    display_order: int,
    source_path: str,
    codex_version: str = "0.173.0",
) -> str | None:
    """Parse exact tool_use_id from live Codex 0.173.0 PreToolUse run.id.

    Live format: pre-tool-use:<displayOrder>:<sourcePath>:<tool_use_id>
    """
    if not _is_supported_version(codex_version):
        return None
    if not run_id or not isinstance(run_id, str) or not source_path:
        return None
    prefix = f"pre-tool-use:{display_order}:{source_path}:"
    if not run_id.startswith(prefix):
        return None
    call_id = run_id[len(prefix) :]
    if not call_id or any(ch.isspace() for ch in call_id):
        return None
    return call_id


def parse_approval_marker(text: str) -> dict[str, str] | None:
    """Parse and strictly validate a full 64-char SHA-256 metadata-only approval marker."""
    if not text or not isinstance(text, str):
        return None
    # Strip optional trailing reason text after closing ']' while anchoring start.
    first_bracket_end = text.find("]")
    candidate = text[: first_bracket_end + 1] if first_bracket_end != -1 else text
    match = APPROVAL_MARKER_RE.match(candidate.strip())
    if not match:
        return None
    dest = match.group("dest")
    if "@" in dest:
        return None
    return {
        "rule_id": match.group("rule"),
        "category": match.group("category"),
        "normalized_destination": dest,
        "action_hash": match.group("hash"),
    }


def verify_live_turn_events(
    *,
    events: list[dict[str, Any]],
    thread_id: str,
    turn_id: str,
    expected_handlers: dict[str, tuple[str, int]],
    codex_version: str = "0.173.0",
) -> AttributionResult:
    """Verify live app-server rawResponseItem/completed and hook/completed events.

    - Requires both 'sessionStart' and 'preToolUse' entries in expected_handlers.
    - Requires exactly one 'sessionStart' HookRunSummary with status == 'completed'.
    - Extracts authoritative shell call IDs independently from rawResponseItem/completed.
    - Matches every 'preToolUse' HookRunSummary strictly via live run.id prefix +
      exact tool_use_id against authoritative call IDs (never order-based).
    - Requires full structured [E-AI-APPROVAL-REQUIRED ... hash=<64-hex>] inside
      run.entries (kind == 'feedback') for blocked requires_approval calls.
    """
    if not _is_supported_version(codex_version):
        return AttributionResult(
            ok=False,
            status="blocked",
            errors=[f"Unsupported Codex version '{codex_version}' for HookRunSummary attribution."],
        )

    if "sessionStart" not in expected_handlers or "preToolUse" not in expected_handlers:
        return AttributionResult(
            ok=False,
            status="blocked",
            errors=["Missing required 'sessionStart' or 'preToolUse' preflight handler tuple."],
        )

    errors: list[str] = []
    runs: dict[str, dict[str, Any]] = {}
    calls: set[str] = set()

    for event in events:
        params = event.get("params")
        if not isinstance(params, dict):
            continue
        if params.get("threadId") != thread_id or params.get("turnId") != turn_id:
            continue

        method = event.get("method")
        if method == "rawResponseItem/completed":
            item = params.get("item")
            if isinstance(item, dict) and item.get("type") == "function_call" and item.get("name") in SHELL_FUNCTION_NAMES:
                call_id = item.get("call_id")
                if not isinstance(call_id, str) or not call_id or call_id in calls:
                    errors.append(f"Unusable or duplicate authoritative shell call ID '{call_id}'.")
                else:
                    calls.add(call_id)
            continue

        if method != "hook/completed":
            continue

        run = params.get("run")
        if not isinstance(run, dict):
            errors.append("Malformed hook/completed event missing 'run' object.")
            continue

        event_name = run.get("eventName")
        if event_name not in {"sessionStart", "preToolUse"}:
            continue

        expected_tuple = expected_handlers.get(str(event_name))
        src_raw = run.get("sourcePath")
        disp_order = run.get("displayOrder")
        if expected_tuple is None or not isinstance(src_raw, str) or not isinstance(disp_order, int):
            errors.append(f"Malformed handler metadata on '{event_name}' HookRunSummary.")
            continue

        if (canonical_path(src_raw), disp_order) != (canonical_path(expected_tuple[0]), expected_tuple[1]):
            errors.append(f"Unexpected hook handler tuple for '{event_name}'.")
            continue

        run_id = run.get("id")
        if not isinstance(run_id, str) or not run_id or run_id in runs:
            errors.append(f"Missing or repeated hook run ID '{run_id}'.")
            continue
        runs[run_id] = run

    startup = [r for r in runs.values() if r.get("eventName") == "sessionStart"]
    if len(startup) != 1 or startup[0].get("status") != "completed":
        errors.append("Missing single successful sessionStart HookRunSummary.")

    matched_calls: set[str] = set()
    approval_requests: list[dict[str, str]] = []

    for run in runs.values():
        if run.get("eventName") != "preToolUse":
            continue
        call_id = parse_pretooluse_tool_use_id(
            str(run.get("id") or ""),
            display_order=int(run["displayOrder"]),
            source_path=str(run["sourcePath"]),
            codex_version=codex_version,
        )
        if call_id is None or call_id not in calls or call_id in matched_calls:
            errors.append(f"Unattributed preToolUse run '{run.get('id')}'.")
            continue
        matched_calls.add(call_id)

        status = run.get("status")
        if status == "completed":
            continue
        if status == "blocked":
            entries = run.get("entries")
            marker: dict[str, str] | None = None
            if isinstance(entries, list):
                for entry in entries:
                    if isinstance(entry, dict) and entry.get("kind") == "feedback":
                        parsed = parse_approval_marker(str(entry.get("text") or ""))
                        if parsed is not None:
                            marker = parsed
                            break
            if marker is not None:
                marker["call_id"] = call_id
                marker["run_id"] = str(run["id"])
                approval_requests.append(marker)
            else:
                errors.append(f"PreToolUse hard denial or invalid approval marker on call '{call_id}'.")
        else:
            errors.append(f"PreToolUse call '{call_id}' did not complete cleanly (status='{status}').")

    if matched_calls != calls:
        missing = sorted(calls - matched_calls)
        errors.append(f"Authoritative shell calls missing verified preToolUse result: {missing}")

    if errors:
        return AttributionResult(
            ok=False,
            status="blocked",
            approval_requests=[],
            errors=errors,
            matched_call_ids=matched_calls,
        )

    if approval_requests:
        return AttributionResult(
            ok=False,
            status="awaiting_human",
            approval_requests=approval_requests,
            errors=[],
            matched_call_ids=matched_calls,
        )

    return AttributionResult(
        ok=True,
        status="verified",
        approval_requests=[],
        errors=[],
        matched_call_ids=matched_calls,
    )
