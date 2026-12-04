"""Declarative guardrail evaluator and metadata-only audit logger."""

from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

DecisionAction = Literal["allow", "requires_approval", "deny"]

DEFAULT_POLICY_PATH = Path(__file__).resolve().with_name("policy.json")


@dataclass(frozen=True)
class Decision:
    """Result of evaluating a command, path, or tool call against policy.json."""

    action: DecisionAction
    rule_id: str
    category: str
    reason: str
    normalized_destination: str = ""
    action_hash: str = ""


def default_audit_log_path(home_dir: Path | None = None) -> Path:
    """Return the local metadata-only audit log path."""
    base = home_dir or Path.home()
    return base / ".e-ai-accelerator" / "logs" / "guardrails.jsonl"


def load_policy(policy_path: Path | None = None) -> dict[str, Any]:
    """Load and validate guardrails policy JSON."""
    path = policy_path or DEFAULT_POLICY_PATH
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Policy at {path} must be a JSON object")
    for key in ("deny_commands", "requires_approval_commands", "deny_paths"):
        if not isinstance(data.get(key), list):
            raise ValueError(f"Policy at {path} missing list '{key}'")
    return data


SAFE_REMOTE_ALIAS_RE = re.compile(r"^[A-Za-z0-9._-]{1,32}$")
SAFE_MARKER_TOKEN_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,96}$")
FULL_SHA256_RE = re.compile(r"^[a-f0-9]{64}$")


def _normalize_destination(text: str, cwd: str) -> str:
    """Return a coarse, secret-free destination label for approval bindings."""
    lower = text.lower()
    if "git push" in lower:
        parts = text.split()
        try:
            idx = [p.lower() for p in parts].index("push")
            remotes = [p for p in parts[idx + 1 :] if not p.startswith("-")]
            if remotes and SAFE_REMOTE_ALIAS_RE.fullmatch(remotes[0]):
                return f"git:{remotes[0]}"
        except ValueError:
            pass
        return "git:remote"
    if "docker " in lower:
        return "registry:docker"
    if "npm " in lower or "pnpm " in lower or "yarn " in lower or "twine " in lower:
        return "registry:package"
    if "prisma " in lower or "alembic " in lower or "drizzle-kit " in lower:
        return "db:migration"
    if "terraform " in lower or "tofu " in lower or "kubectl " in lower:
        return "infra:cluster"
    return "workspace"


def compute_action_hash(rule_id: str, category: str, dest: str, raw_action: str) -> str:
    payload = f"{rule_id}|{category}|{dest}|{raw_action.strip()}".encode("utf-8", errors="replace")
    return hashlib.sha256(payload).hexdigest()


_compute_action_hash = compute_action_hash


def _repo_identifier(cwd: str) -> str:
    """Return a coarse non-secret repo/workspace identifier for audit logs."""
    if not cwd:
        return "unknown"
    norm = os.path.normpath(cwd)
    digest = hashlib.sha256(norm.lower().encode("utf-8", errors="replace")).hexdigest()[:12]
    return f"{Path(norm).name}:{digest}"


def evaluate_command(command: str, cwd: str, policy: dict[str, Any]) -> Decision:
    """Evaluate a shell command against deny and requires_approval command rules."""
    cmd_text = (command or "").strip()
    if not cmd_text:
        return Decision(action="allow", rule_id="ALLOW_EMPTY", category="shell", reason="Empty command.")

    for rule in policy.get("deny_commands", []):
        if re.search(rule["pattern"], cmd_text):
            dest = _normalize_destination(cmd_text, cwd)
            return Decision(
                action="deny",
                rule_id=str(rule["id"]),
                category=str(rule.get("category", "shell")),
                reason=str(rule["reason"]),
                normalized_destination=dest,
                action_hash=_compute_action_hash(rule["id"], rule.get("category", "shell"), dest, cmd_text),
            )

    for rule in policy.get("requires_approval_commands", []):
        if re.search(rule["pattern"], cmd_text):
            dest = _normalize_destination(cmd_text, cwd)
            return Decision(
                action="requires_approval",
                rule_id=str(rule["id"]),
                category=str(rule.get("category", "shell")),
                reason=str(rule["reason"]),
                normalized_destination=dest,
                action_hash=_compute_action_hash(rule["id"], rule.get("category", "shell"), dest, cmd_text),
            )

    return Decision(
        action="allow",
        rule_id="ALLOW_COMMAND",
        category="shell",
        reason="Command permitted by guardrail policy.",
    )


def evaluate_file_access(path_str: str, operation: str, policy: dict[str, Any]) -> Decision:
    """Evaluate a file read/write/edit path against protected secret path rules."""
    raw = (path_str or "").strip()
    if not raw:
        return Decision(action="allow", rule_id="ALLOW_EMPTY_PATH", category=operation, reason="No path provided.")

    norm = raw.replace("\\", "/")
    for exc_pat in policy.get("allow_path_exceptions", []):
        if re.search(exc_pat, norm, re.IGNORECASE):
            return Decision(
                action="allow",
                rule_id="ALLOW_PATH_EXCEPTION",
                category=operation,
                reason="Template/example file allowed.",
            )

    for rule in policy.get("deny_paths", []):
        if re.search(rule["pattern"], norm, re.IGNORECASE):
            dest = f"file:{Path(norm).name}"
            return Decision(
                action="deny",
                rule_id=str(rule["id"]),
                category=str(rule.get("category", "credential_access")),
                reason=str(rule["reason"]),
                normalized_destination=dest,
                action_hash=_compute_action_hash(rule["id"], rule.get("category", "credential_access"), dest, norm),
            )

    return Decision(
        action="allow",
        rule_id="ALLOW_PATH",
        category=operation,
        reason="Path access permitted by guardrail policy.",
    )


def format_approval_marker(decision: Decision) -> str:
    """Format a validated metadata-only approval marker with full 64-char SHA-256 hash."""
    action_hash = (decision.action_hash or "").strip().lower()
    if not FULL_SHA256_RE.fullmatch(action_hash):
        raise ValueError("Approval marker requires a full 64-character lowercase SHA-256 action_hash.")
    dest = (decision.normalized_destination or "workspace").strip()
    for field_name, val in (
        ("rule_id", decision.rule_id),
        ("category", decision.category),
        ("normalized_destination", dest),
    ):
        if not SAFE_MARKER_TOKEN_RE.fullmatch(val):
            raise ValueError(f"Unsafe or malformed {field_name} for approval marker.")
    return (
        f"[E-AI-APPROVAL-REQUIRED rule={decision.rule_id} "
        f"category={decision.category} dest={dest} hash={action_hash}]"
    )


def append_audit_event(
    client: str,
    event: str,
    decision: Decision,
    cwd: str = "",
    log_path: Path | None = None,
) -> None:
    """Append strictly metadata-only audit event (never raw shell args, tool_input, or transcripts)."""
    target = log_path or default_audit_log_path()
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        record = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "client": client,
            "event": event,
            "rule_id": decision.rule_id,
            "decision": decision.action,
            "category": decision.category,
            "repo_id": _repo_identifier(cwd),
        }
        with target.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record) + "\n")
    except OSError:
        # Audit logging must never crash hook evaluation or silently allow denied actions.
        pass
