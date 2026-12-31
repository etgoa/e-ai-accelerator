"""Read-only project decision registry, context bootstrap, and deterministic snapshots."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import stat
import subprocess
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .handoff import Worktree, digest
from .lifecycle import _read, check_home, local_worktree, state_home
from .store import Conflict

SCOPES = ("architecture", "api", "data", "ui", "infra", "process", "product")
STATUSES = ("proposed", "approved", "superseded", "deprecated")
DEFAULT_BUDGET_BYTES = 8192
MIN_BUDGET_BYTES = 512
MAX_BUDGET_BYTES = 65536
MAX_REGISTRY_BYTES = 262144
MAX_HANDOFF_BYTES = 1048576
MAX_GOAL_CHARS = 1500
MAX_DECISIONS = 500
MAX_LIST_ITEMS = 32

_ROOT_REQUIRED = frozenset({"schema_version", "updated_at", "decisions"})
_ROOT_ALLOWED = _ROOT_REQUIRED | {"project_id"}
_DECISION_REQUIRED = frozenset(
    {"id", "title", "status", "scope", "decision", "rationale", "constraints", "references"}
)
_DECISION_ALLOWED = _DECISION_REQUIRED | {"approved_by", "approved_at", "supersedes"}
_PROJECT_ID_RE = re.compile(r"^[A-Za-z0-9._-]+$")
_DECISION_ID_RE = re.compile(r"^DEC-[0-9]{3,}$")
_SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")
_UTC_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$")
_UNREADABLE_RUNTIME_WARNINGS = frozenset({"runtime_unavailable", "runtime_changed", "unknown_schema"})
_RECONCILE_ACTIONS: dict[str, str] = {
    "decision_conflict": "Review duplicate or inconsistent supersedes entries in docs/context/decisions.json with a human before updating it.",
    "decision_registry_invalid": "Fix schema or JSON errors in docs/context/decisions.json after human review.",
    "handoff_missing": "Create or restore SESSION-CONTEXT.md in this worktree before resuming automated handoffs.",
    "handoff_revision_drift": "Update Branch / HEAD State in SESSION-CONTEXT.md explicitly after confirming the current Git commit.",
    "pending_handoff_sync": "Confirm no concurrent writer is active, then run orchestrator handoff reconcile explicitly.",
    "roster_mismatch": "Review and align the Active Session Roster between SESSION-CONTEXT.md and local runtime state.",
    "runtime_changed": "Local runtime state changed during inspection; stop concurrent writers and rerun orchestrator context reconcile.",
    "runtime_unavailable": "Close active SQLite/WAL writers or inspect runtime sidecars before rerunning orchestrator context reconcile.",
    "snapshot_stale": "Regenerate a fresh snapshot with orchestrator context snapshot and review changes before continuing.",
    "unfinished_tasks": "Inspect open tasks with orchestrator task list and resolve or hand them off before closing.",
    "unknown_schema": "Verify the accelerator version matches the local orchestrator.db schema before reconciling.",
}
_BACKTICK_RE = re.compile(r"`([^`\n]+)`")
_SENSITIVE_NAME_RE = re.compile(
    r"(?i)(?:^|[/\\])(?:\.env(?:\.[^/\\]+)?|auth\.json|oauth_creds\.json|google_accounts\.json|id_(?:rsa|ed25519|ecdsa))$|\.(?:pem|key|p12|pfx)$"
)
_DRIVE_RE = re.compile(r"^[A-Za-z]:")
_PRIVATE_KEY_RE = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----.*?-----END [A-Z0-9 ]*PRIVATE KEY-----",
    re.DOTALL,
)
_TOKEN_RE = re.compile(
    r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{16,}\b"
    r"|\bgithub_pat_[A-Za-z0-9_]{16,}\b"
    r"|\bsk-[A-Za-z0-9_-]{16,}\b"
    r"|\bAIza[0-9A-Za-z_-]{16,}\b"
    r"|(?i:\bBearer\s+[A-Za-z0-9._~+/=-]{12,})"
)
_ASSIGNMENT_RE = re.compile(
    r"(?i)\b([A-Z0-9_]*(?:API_KEY|SECRET|TOKEN|PASSWORD)[A-Z0-9_]*)\s*=\s*(?:\"[^\"]*\"|'[^']*'|[^\s;,]+)"
)
_REGISTRY_RELPATH = Path("docs") / "context" / "decisions.json"
_HANDOFF_RELPATH = Path("SESSION-CONTEXT.md")


class ContextError(RuntimeError):
    """Structured error carrying a safe diagnostic code."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(detail or code)
        self.code = code
        self.detail = detail or code


@dataclass(frozen=True)
class DecisionRegistryContext:
    present: bool
    decisions_hash: str | None
    decisions: tuple[dict[str, Any], ...]
    warnings: tuple[str, ...]


@dataclass(frozen=True)
class HandoffContext:
    present: bool
    handoff_hash: str | None
    session_id: str | None
    status: str | None
    branch: str | None
    revision: str | None
    roster: dict[str, str]
    active_goal: str
    warnings: tuple[str, ...]
    branch_digest: str | None = None
    roster_digest: str | None = None


@dataclass(frozen=True)
class RuntimeContext:
    available: bool
    roster: dict[str, str]
    open_tasks: tuple[dict[str, Any], ...]
    pending_handoff_sync: int
    warnings: tuple[str, ...]
    roster_digest: str | None = None


def _roster_digest(raw_roster: dict[str, str]) -> str | None:
    if not raw_roster:
        return None
    encoded = json.dumps(raw_roster, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return digest(encoded)


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj: dict[str, Any] = {}
    for key, value in pairs:
        if key in obj:
            raise ContextError("duplicate_json_key", f"Duplicate JSON key: {key}")
        obj[key] = value
    return obj


def _is_link(path: Path) -> bool:
    return path.is_symlink() or getattr(path, "is_junction", lambda: False)()


def _parse_utc(value: object, field_name: str) -> str:
    if not isinstance(value, str) or not _UTC_RE.fullmatch(value):
        raise ContextError("decision_registry_invalid", f"Invalid UTC timestamp for {field_name}")
    try:
        datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError as exc:
        raise ContextError("decision_registry_invalid", f"Invalid calendar date for {field_name}") from exc
    return value


def _check_string(value: object, field_name: str, min_len: int, max_len: int) -> str:
    if not isinstance(value, str) or not (min_len <= len(value) <= max_len):
        raise ContextError("decision_registry_invalid", f"Invalid string field: {field_name}")
    return value


def _safe_reference(ref: object) -> str:
    text = _check_string(ref, "references[]", 1, 260)
    if "\n" in text or "\r" in text or "\0" in text:
        raise ContextError("decision_registry_invalid", "Reference contains control characters")
    if text.startswith(("/", "\\")) or _DRIVE_RE.match(text):
        raise ContextError("decision_registry_invalid", "Reference must be relative")
    normalized = text.replace("\\", "/")
    if any(segment == ".." for segment in normalized.split("/")):
        raise ContextError("decision_registry_invalid", "Reference escapes repository root")
    if _SENSITIVE_NAME_RE.search(text):
        raise ContextError("decision_registry_invalid", "Reference names a sensitive file")
    return text


def validate_decision_registry(data: object) -> dict[str, Any]:
    """Validate a decoded decision-registry-v1 document without external dependencies."""
    if not isinstance(data, dict):
        raise ContextError("decision_registry_invalid", "Registry root must be an object")
    keys = set(data.keys())
    if not (_ROOT_REQUIRED <= keys <= _ROOT_ALLOWED):
        raise ContextError("decision_registry_invalid", "Unexpected or missing root keys")
    if type(data["schema_version"]) is not int or data["schema_version"] != 1:
        raise ContextError("decision_registry_invalid", "Unsupported schema_version")
    if "project_id" in data:
        pid = _check_string(data["project_id"], "project_id", 1, 128)
        if not _PROJECT_ID_RE.fullmatch(pid):
            raise ContextError("decision_registry_invalid", "Invalid project_id format")
    _parse_utc(data["updated_at"], "updated_at")
    raw_decisions = data["decisions"]
    if not isinstance(raw_decisions, list) or len(raw_decisions) > MAX_DECISIONS:
        raise ContextError("decision_registry_invalid", "Invalid decisions array")

    seen_ids: set[str] = set()
    for item in raw_decisions:
        if not isinstance(item, dict):
            raise ContextError("decision_registry_invalid", "Decision entry must be an object")
        item_keys = set(item.keys())
        if not (_DECISION_REQUIRED <= item_keys <= _DECISION_ALLOWED):
            raise ContextError("decision_registry_invalid", "Unexpected or missing decision keys")
        dec_id = _check_string(item["id"], "id", 7, 32)
        if not _DECISION_ID_RE.fullmatch(dec_id):
            raise ContextError("decision_registry_invalid", "Invalid decision id")
        if dec_id in seen_ids:
            raise ContextError("decision_registry_invalid", f"Duplicate decision id: {dec_id}")
        seen_ids.add(dec_id)

        _check_string(item["title"], "title", 1, 160)
        status = item["status"]
        if status not in STATUSES:
            raise ContextError("decision_registry_invalid", "Invalid decision status")
        if item["scope"] not in SCOPES:
            raise ContextError("decision_registry_invalid", "Invalid decision scope")
        _check_string(item["decision"], "decision", 1, 1000)
        _check_string(item["rationale"], "rationale", 1, 1000)

        constraints = item["constraints"]
        if not isinstance(constraints, list) or len(constraints) > MAX_LIST_ITEMS:
            raise ContextError("decision_registry_invalid", "Invalid constraints array")
        for entry in constraints:
            _check_string(entry, "constraints[]", 1, 300)

        references = item["references"]
        if not isinstance(references, list) or len(references) > MAX_LIST_ITEMS:
            raise ContextError("decision_registry_invalid", "Invalid references array")
        for ref in references:
            _safe_reference(ref)

        if "approved_by" in item:
            _check_string(item["approved_by"], "approved_by", 1, 64)
        if status == "proposed":
            if "approved_at" in item:
                raise ContextError("decision_registry_invalid", "Proposed decision cannot set approved_at")
        else:
            if "approved_by" not in item or "approved_at" not in item:
                raise ContextError("decision_registry_invalid", "Decision status requires approved_by and approved_at")
            _parse_utc(item["approved_at"], "approved_at")

        if "supersedes" in item:
            supersedes = _check_string(item["supersedes"], "supersedes", 7, 32)
            if not _DECISION_ID_RE.fullmatch(supersedes) or supersedes == dec_id:
                raise ContextError("decision_registry_invalid", "Invalid supersedes reference")

    return data


def _read_regular_file(root: Path, relative: Path, max_bytes: int) -> bytes | None:
    root_resolved = root.resolve()
    current = root_resolved
    parts = relative.parts
    for index, part in enumerate(parts):
        current = current / part
        if not os.path.lexists(current):
            return None
        if _is_link(current):
            raise ContextError("unsafe_context_path", f"Redirected path: {relative.as_posix()}")
        if index < len(parts) - 1 and not current.is_dir():
            raise ContextError("unsafe_context_path", f"Invalid directory segment: {relative.as_posix()}")

    info = current.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ContextError("unsafe_context_path", f"Unsafe file entry: {relative.as_posix()}")
    if info.st_size > max_bytes:
        raise ContextError("context_file_too_large", f"File exceeds limit: {relative.as_posix()}")
    resolved = current.resolve()
    if not resolved.is_relative_to(root_resolved):
        raise ContextError("unsafe_context_path", f"Path escapes worktree: {relative.as_posix()}")
    with current.open("rb") as handle:
        if not os.path.samestat(info, os.fstat(handle.fileno())):
            raise ContextError("context_file_changed", f"File changed during read: {relative.as_posix()}")
        data = handle.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ContextError("context_file_too_large", f"File exceeds limit: {relative.as_posix()}")
    if not os.path.samestat(info, current.lstat()):
        raise ContextError("context_file_changed", f"File changed during read: {relative.as_posix()}")
    return data


def redact_text(text: str) -> str:
    """Redact private key blocks, known token shapes, and secret assignments."""
    redacted = _PRIVATE_KEY_RE.sub("[REDACTED]", text)
    redacted = _TOKEN_RE.sub("[REDACTED]", redacted)
    redacted = _ASSIGNMENT_RE.sub(lambda m: f"{m.group(1)}=[REDACTED]", redacted)
    return redacted


def _redact_decision(entry: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of a decision entry with all text fields redacted."""
    redacted = dict(entry)
    for field in ("title", "decision", "rationale", "approved_by"):
        if field in redacted and isinstance(redacted[field], str):
            redacted[field] = redact_text(redacted[field])
    for list_field in ("constraints", "references"):
        if list_field in redacted and isinstance(redacted[list_field], list):
            redacted[list_field] = [
                redact_text(item) if isinstance(item, str) else item
                for item in redacted[list_field]
            ]
    return redacted


def read_decision_registry(worktree: Worktree) -> DecisionRegistryContext:
    """Read and validate <worktree>/docs/context/decisions.json without modifying disk."""
    raw = _read_regular_file(worktree.root, _REGISTRY_RELPATH, MAX_REGISTRY_BYTES)
    if raw is None:
        return DecisionRegistryContext(
            present=False,
            decisions_hash=None,
            decisions=(),
            warnings=("decisions_file_absent",),
        )
    try:
        decoded = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object)
    except ContextError:
        raise
    except (UnicodeDecodeError, ValueError, RecursionError) as exc:
        raise ContextError("decision_registry_invalid", "Malformed decisions.json") from exc
    validated = validate_decision_registry(decoded)
    return DecisionRegistryContext(
        present=True,
        decisions_hash=digest(raw),
        decisions=tuple(validated["decisions"]),
        warnings=(),
    )


def _split_sections(markdown: str) -> tuple[str, dict[str, str]]:
    header_lines: list[str] = []
    sections: dict[str, list[str]] = {}
    current_heading: str | None = None
    for line in markdown.splitlines():
        if line.startswith("## "):
            current_heading = line[3:].strip()
            sections.setdefault(current_heading, [])
            continue
        if current_heading is None:
            header_lines.append(line)
        else:
            sections[current_heading].append(line)
    return "\n".join(header_lines), {k: "\n".join(v) for k, v in sections.items()}


def _parse_branch_value(raw_value: str) -> tuple[str | None, str | None]:
    tokens = _BACKTICK_RE.findall(raw_value)
    if not tokens:
        cleaned = raw_value.strip()
        return (cleaned or None), None
    first = tokens[0].strip()
    if first.startswith("detached:"):
        sha = first.split(":", 1)[1].strip() or None
        return first, sha
    if first.startswith("unborn:"):
        return first, None
    revision = None
    if re.search(r"`[^`\n]+`\s+at\s+`[0-9a-f]{7,64}`", raw_value):
        if len(tokens) >= 2 and re.fullmatch(r"[0-9a-f]{7,64}", tokens[1].strip()):
            revision = tokens[1].strip()
    return first, revision


def _parse_header_fields(text: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    for line in text.splitlines():
        match = re.match(r"^- \*\*([^:*]+):\*\*\s*(.+?)\s*$", line)
        if match:
            fields[match.group(1).strip()] = match.group(2).strip()
    return fields


def _first_token(cell: str) -> str:
    match = _BACKTICK_RE.search(cell)
    if match:
        return match.group(1).strip()
    return cell.strip()


def _parse_roster_table(section_text: str) -> tuple[dict[str, str], str | None, tuple[str, ...]]:
    roster: dict[str, str] = {}
    raw_roster: dict[str, str] = {}
    warnings: set[str] = set()
    for line in section_text.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|") or not stripped.endswith("|"):
            continue
        cells = [part.strip() for part in stripped[1:-1].split("|")]
        if len(cells) < 2:
            continue
        if cells[0].lower() in ("role", "") or re.fullmatch(r":?-+:?", cells[0]):
            continue
        raw_role = _first_token(cells[0])
        role = redact_text(raw_role)
        tokens = _BACKTICK_RE.findall(cells[1])
        if tokens:
            raw_unique: list[str] = []
            for raw_tok in tokens:
                stripped_tok = raw_tok.strip()
                if stripped_tok and stripped_tok not in raw_unique:
                    raw_unique.append(stripped_tok)
            if len(raw_unique) == 1:
                raw_actor = raw_unique[0]
                actor = redact_text(raw_unique[0])
            elif len(raw_unique) > 1:
                raw_actor = " / ".join(raw_unique)
                actor = " / ".join(redact_text(tok) for tok in raw_unique)
                warnings.add("roster_shared_roles")
            else:
                raw_actor = ""
                actor = ""
        else:
            raw_actor = cells[1].strip()
            actor = redact_text(raw_actor)
        if role and actor:
            roster[role] = actor
            raw_roster[raw_role] = raw_actor
    return roster, _roster_digest(raw_roster), tuple(sorted(warnings))


def read_handoff_context(worktree: Worktree) -> HandoffContext:
    """Read an active SESSION-CONTEXT.md without requiring Status: done."""
    raw = _read_regular_file(worktree.root, _HANDOFF_RELPATH, MAX_HANDOFF_BYTES)
    if raw is None:
        return HandoffContext(
            present=False,
            handoff_hash=None,
            session_id=None,
            status=None,
            branch=None,
            revision=None,
            roster={},
            active_goal="",
            warnings=("handoff_missing",),
        )
    text = raw.decode("utf-8-sig").replace("\r\n", "\n")
    preamble, sections = _split_sections(text)
    header_fields = _parse_header_fields(preamble)
    if "Handoff Header" in sections:
        header_fields.update(_parse_header_fields(sections["Handoff Header"]))

    session_raw = header_fields.get("Session ID", "")
    session_id = redact_text(_first_token(session_raw)) if session_raw else None
    status_raw = header_fields.get("Status", "")
    status = redact_text(_first_token(status_raw)) if status_raw else None
    branch_raw = header_fields.get("Branch / HEAD State", header_fields.get("Branch", ""))
    parsed_branch, revision = _parse_branch_value(branch_raw) if branch_raw else (None, None)
    branch_digest = digest(parsed_branch.encode("utf-8")) if parsed_branch is not None else None
    branch = redact_text(parsed_branch) if parsed_branch is not None else None

    roster, roster_digest, roster_warnings = _parse_roster_table(sections.get("Active Session Roster", ""))
    raw_goal = sections.get("Current Goal & Scope", "").strip()
    redacted_goal = redact_text(raw_goal)
    if len(redacted_goal) > MAX_GOAL_CHARS:
        active_goal = redacted_goal[: MAX_GOAL_CHARS - 3].rstrip() + "..."
    else:
        active_goal = redacted_goal

    return HandoffContext(
        present=True,
        handoff_hash=digest(raw),
        session_id=session_id,
        status=status,
        branch=branch,
        revision=revision,
        roster=roster,
        active_goal=active_goal,
        warnings=roster_warnings,
        branch_digest=branch_digest,
        roster_digest=roster_digest,
    )


def _has_sidecars(db_path: Path) -> bool:
    return any(os.path.lexists(str(db_path) + suffix) for suffix in ("-wal", "-shm", "-journal"))


def read_runtime_context(worktree: Worktree, home: Path, repo_key: str) -> RuntimeContext:
    """Read session roster, open task summaries, and sync count from an immutable SQLite view."""
    resolved_home = state_home(home)
    check_home(worktree, resolved_home)
    db_path = resolved_home / ".e-ai-accelerator" / "runtime" / repo_key / "orchestrator.db"
    if not os.path.lexists(db_path):
        return RuntimeContext(
            available=False,
            roster={},
            open_tasks=(),
            pending_handoff_sync=0,
            warnings=("runtime_missing",),
        )
    if (
        _is_link(db_path)
        or not db_path.is_file()
        or db_path.resolve() != db_path.absolute()
        or db_path.stat().st_nlink != 1
        or _has_sidecars(db_path)
    ):
        return RuntimeContext(
            available=False,
            roster={},
            open_tasks=(),
            pending_handoff_sync=0,
            warnings=("runtime_unavailable",),
        )
    before = db_path.stat()
    try:
        with closing(sqlite3.connect(db_path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            user_version = db.execute("PRAGMA user_version").fetchone()[0]
            if user_version not in (0, 1, 2):
                return RuntimeContext(
                    available=False,
                    roster={},
                    open_tasks=(),
                    pending_handoff_sync=0,
                    warnings=("unknown_schema",),
                )
            row = db.execute("SELECT roster FROM sessions WHERE worktree=?", (worktree.key,)).fetchone()
            roster: dict[str, str] = {}
            roster_digest: str | None = None
            if row and row[0]:
                parsed = json.loads(row[0])
                if isinstance(parsed, dict) and all(
                    isinstance(k, str) and isinstance(v, str) for k, v in parsed.items()
                ):
                    roster_digest = _roster_digest(parsed)
                    roster = {redact_text(k): redact_text(v) for k, v in parsed.items()}
            task_rows = db.execute(
                "SELECT id, role, status FROM tasks WHERE worktree=? AND status!='done' ORDER BY id",
                (worktree.key,),
            ).fetchall()
            open_tasks = tuple(
                {
                    "id": int(task_id),
                    "role": redact_text(str(role)),
                    "status": redact_text(str(status)),
                }
                for task_id, role, status in task_rows
            )
            pending_sync = int(
                db.execute(
                    "SELECT count(*) FROM handoff_sync WHERE worktree=?",
                    (worktree.key,),
                ).fetchone()[0]
            )
    except (sqlite3.Error, ValueError, TypeError):
        return RuntimeContext(
            available=False,
            roster={},
            open_tasks=(),
            pending_handoff_sync=0,
            warnings=("runtime_unavailable",),
        )

    after = db_path.stat()
    if _has_sidecars(db_path) or (before.st_ino, before.st_mtime_ns, before.st_size) != (
        after.st_ino,
        after.st_mtime_ns,
        after.st_size,
    ):
        return RuntimeContext(
            available=False,
            roster={},
            open_tasks=(),
            pending_handoff_sync=0,
            warnings=("runtime_changed",),
        )
    return RuntimeContext(
        available=True,
        roster=roster,
        open_tasks=open_tasks,
        pending_handoff_sync=pending_sync,
        warnings=(),
        roster_digest=roster_digest,
    )


def compute_snapshot_hash(canonical_payload: dict[str, Any]) -> str:
    """Compute the deterministic domain-separated SHA-256 hash for a snapshot payload."""
    encoded = json.dumps(
        canonical_payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(b"context-snapshot-v1\0" + encoded).hexdigest()


def _truncate_utf8(text: str, max_bytes: int) -> str:
    if max_bytes <= 0:
        return ""
    encoded = text.encode("utf-8")
    if len(encoded) <= max_bytes:
        return text
    if max_bytes <= 3:
        return encoded[:max_bytes].decode("utf-8", errors="ignore")
    clipped = encoded[: max_bytes - 3].decode("utf-8", errors="ignore").rstrip()
    return clipped + "..."


def _render_snapshot(
    *,
    repo_key: str,
    worktree_key: str,
    branch: str,
    head_sha: str | None,
    handoff_status: str | None,
    session_id: str | None,
    roster: dict[str, str],
    active_goal: str,
    approved_candidates: list[dict[str, Any]],
    open_tasks: list[dict[str, Any]],
    non_approved_count: int,
    budget_bytes: int,
    scope_filter: str | None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, int], str]:
    header_lines = [
        "# Context snapshot",
        f"- Repository: `{repo_key[:12]}`",
        f"- Worktree: `{worktree_key[:12]}`",
        f"- Branch: `{branch}`",
        f"- HEAD: `{head_sha or 'unborn'}`",
        f"- Session ID: `{session_id or 'none'}`",
        f"- Status: `{handoff_status or 'unknown'}`",
    ]
    if scope_filter:
        header_lines.append(f"- Scope filter: `{scope_filter}`")
    if roster:
        header_lines.append("")
        header_lines.append("## Active roster")
        for role in sorted(roster):
            header_lines.append(f"- `{role}`: `{roster[role]}`")

    def _assemble(
        goal_text: str,
        inc_decisions: list[dict[str, Any]],
        inc_tasks: list[dict[str, Any]],
        omitted_dec: int,
        omitted_tsk: int,
    ) -> str:
        lines = list(header_lines)
        if goal_text:
            lines.append("")
            lines.append("## Active goal")
            lines.append(goal_text)
        if inc_decisions or omitted_dec:
            lines.append("")
            lines.append("## Approved decisions")
            for dec in inc_decisions:
                lines.append(
                    f"- `{dec['id']}` ({dec['scope']}): {redact_text(dec['title'])} - {redact_text(dec['decision'])}"
                )
            if omitted_dec:
                lines.append(
                    f"- ... {omitted_dec} more approved decisions in docs/context/decisions.json"
                )
        if inc_tasks or omitted_tsk:
            lines.append("")
            lines.append("## Open tasks")
            for task in inc_tasks:
                lines.append(f"- #{task['id']} `{task['role']}`: `{task['status']}`")
            if omitted_tsk:
                lines.append(f"- ... {omitted_tsk} more open tasks in local runtime")
        return "\n".join(lines) + "\n"

    # Keep a conservative reservation for omission pointers when packing decisions and tasks.
    dec_pointer = f"\n- ... {len(approved_candidates)} more approved decisions in docs/context/decisions.json"
    task_pointer = f"\n- ... {len(open_tasks)} more open tasks in local runtime"

    goal_text = active_goal
    base_no_goal = _assemble("", [], [], 0, 0)
    if len(base_no_goal.encode("utf-8")) > budget_bytes:
        # Shrink header gracefully only for very tight budgets.
        compact = _truncate_utf8(base_no_goal, budget_bytes)
        omitted = {
            "approved_decisions": len(approved_candidates),
            "open_tasks": len(open_tasks),
            "non_approved_decisions": non_approved_count,
        }
        return [], [], omitted, compact

    if goal_text:
        reserved = (
            (len("\n\n## Approved decisions".encode("utf-8")) + len(dec_pointer.encode("utf-8")))
            if approved_candidates
            else 0
        ) + (
            (len("\n\n## Open tasks".encode("utf-8")) + len(task_pointer.encode("utf-8")))
            if open_tasks
            else 0
        )
        available_for_goal = budget_bytes - len(_assemble("", [], [], 0, 0).encode("utf-8")) - reserved
        available_for_goal -= len("\n\n## Active goal\n".encode("utf-8"))
        if available_for_goal <= 20:
            goal_text = ""
        else:
            goal_text = _truncate_utf8(goal_text, available_for_goal)

    included_decisions: list[dict[str, Any]] = []
    for idx, dec in enumerate(approved_candidates):
        candidate = included_decisions + [dec]
        omitted_after = len(approved_candidates) - (idx + 1)
        rendered = _assemble(
            goal_text,
            candidate,
            [],
            omitted_after,
            len(open_tasks),
        )
        if len(rendered.encode("utf-8")) <= budget_bytes:
            included_decisions.append(dec)
        else:
            break

    included_tasks: list[dict[str, Any]] = []
    omitted_decisions = len(approved_candidates) - len(included_decisions)
    for idx, task in enumerate(open_tasks):
        candidate_tasks = included_tasks + [task]
        omitted_tasks_after = len(open_tasks) - (idx + 1)
        rendered = _assemble(
            goal_text,
            included_decisions,
            candidate_tasks,
            omitted_decisions,
            omitted_tasks_after,
        )
        if len(rendered.encode("utf-8")) <= budget_bytes:
            included_tasks.append(task)
        else:
            break

    omitted_tasks = len(open_tasks) - len(included_tasks)
    markdown = _assemble(
        goal_text,
        included_decisions,
        included_tasks,
        omitted_decisions,
        omitted_tasks,
    )
    if len(markdown.encode("utf-8")) > budget_bytes:
        markdown = _truncate_utf8(markdown, budget_bytes)

    omitted_counts = {
        "approved_decisions": omitted_decisions,
        "open_tasks": omitted_tasks,
        "non_approved_decisions": non_approved_count,
    }
    return included_decisions, included_tasks, omitted_counts, markdown


def _assemble_snapshot_state(
    *,
    worktree: Worktree,
    repo_key: str,
    head_sha: str | None,
    handoff: HandoffContext,
    registry: DecisionRegistryContext,
    runtime: RuntimeContext,
    budget_bytes: int,
    scope_filter: str | None,
) -> tuple[dict[str, Any], str, str, list[str]]:
    warnings: set[str] = set()
    warnings.update(handoff.warnings)
    warnings.update(registry.warnings)
    warnings.update(runtime.warnings)

    if runtime.roster:
        effective_roster = dict(runtime.roster)
        if handoff.roster_digest is not None and runtime.roster_digest is not None:
            if handoff.roster_digest != runtime.roster_digest:
                warnings.add("roster_mismatch")
        elif handoff.roster and handoff.roster != runtime.roster:
            warnings.add("roster_mismatch")
    else:
        effective_roster = dict(handoff.roster)

    if runtime.pending_handoff_sync:
        warnings.add("pending_handoff_sync")

    approved_all = sorted(
        (_redact_decision(d) for d in registry.decisions if d["status"] == "approved"),
        key=lambda item: item["id"],
    )
    if scope_filter is not None:
        approved_candidates = [d for d in approved_all if d["scope"] == scope_filter]
    else:
        approved_candidates = approved_all
    non_approved_count = len(registry.decisions) - len(approved_all)

    safe_branch = redact_text(worktree.head)
    open_tasks_sorted = sorted(runtime.open_tasks, key=lambda item: item["id"])
    included_decisions, included_tasks, omitted_counts, markdown = _render_snapshot(
        repo_key=repo_key,
        worktree_key=worktree.key,
        branch=safe_branch,
        head_sha=head_sha,
        handoff_status=handoff.status,
        session_id=handoff.session_id,
        roster=effective_roster,
        active_goal=handoff.active_goal,
        approved_candidates=approved_candidates,
        open_tasks=open_tasks_sorted,
        non_approved_count=non_approved_count,
        budget_bytes=budget_bytes,
        scope_filter=scope_filter,
    )

    canonical_payload: dict[str, Any] = {
        "schema_version": 1,
        "repository": repo_key,
        "worktree": worktree.key,
        "branch": safe_branch,
        "head_sha": head_sha,
        "handoff_hash": handoff.handoff_hash,
        "decisions_hash": registry.decisions_hash,
        "roster": effective_roster,
        "active_goal": handoff.active_goal,
        "budget_bytes": budget_bytes,
        "scope_filter": scope_filter,
        "approved_decisions": included_decisions,
        "open_tasks_summary": included_tasks,
        "omitted_counts": omitted_counts,
    }
    return canonical_payload, compute_snapshot_hash(canonical_payload), markdown, sorted(warnings)


def _check_decision_conflicts(decisions: tuple[dict[str, Any], ...]) -> bool:
    by_id = {item["id"]: item for item in decisions}
    for item in decisions:
        target_id = item.get("supersedes")
        if not target_id:
            continue
        target = by_id.get(target_id)
        if target is None:
            return True
        if item["status"] == "approved" and target["status"] == "approved":
            return True
    return False


def build_snapshot(
    project: Path,
    home: Path,
    *,
    budget_bytes: int = DEFAULT_BUDGET_BYTES,
    scope_filter: str | None = None,
    mode: str = "snapshot",
    generated_at: str | None = None,
) -> dict[str, Any]:
    """Build a read-only bootstrap or snapshot payload with a deterministic canonical hash."""
    if type(budget_bytes) is not int or not (MIN_BUDGET_BYTES <= budget_bytes <= MAX_BUDGET_BYTES):
        raise ContextError(
            "invalid_budget_bytes",
            f"budget_bytes must be between {MIN_BUDGET_BYTES} and {MAX_BUDGET_BYTES}",
        )
    if scope_filter is not None and scope_filter not in SCOPES:
        raise ContextError("invalid_scope_filter", f"Unsupported scope filter: {scope_filter}")

    worktree = local_worktree(project)
    repo_key = digest(os.fsencode(os.path.normcase(str(worktree.common))))
    head_sha = (
        None
        if worktree.head.startswith("unborn:")
        else _read(worktree.root, "rev-parse", "--verify", "HEAD")
    )

    handoff = read_handoff_context(worktree)
    registry = read_decision_registry(worktree)
    runtime = read_runtime_context(worktree, home, repo_key)

    canonical_payload, snapshot_hash, markdown, warnings = _assemble_snapshot_state(
        worktree=worktree,
        repo_key=repo_key,
        head_sha=head_sha,
        handoff=handoff,
        registry=registry,
        runtime=runtime,
        budget_bytes=budget_bytes,
        scope_filter=scope_filter,
    )
    timestamp = generated_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    result = dict(canonical_payload)
    result.update(
        {
            "snapshot_hash": snapshot_hash,
            "generated_at": timestamp,
            "warnings": warnings,
            "mode": mode,
            "handoff_status": handoff.status,
            "session_id": handoff.session_id,
            "markdown": markdown,
        }
    )
    return result


def reconcile_context(
    project: Path,
    home: Path,
    *,
    expected_snapshot_hash: str | None = None,
    budget_bytes: int = DEFAULT_BUDGET_BYTES,
    scope_filter: str | None = None,
) -> dict[str, Any]:
    """Compare Git, handoff, decision registry, and immutable runtime state without mutating disk."""
    if type(budget_bytes) is not int or not (MIN_BUDGET_BYTES <= budget_bytes <= MAX_BUDGET_BYTES):
        raise ContextError(
            "invalid_budget_bytes",
            f"budget_bytes must be between {MIN_BUDGET_BYTES} and {MAX_BUDGET_BYTES}",
        )
    if scope_filter is not None and scope_filter not in SCOPES:
        raise ContextError("invalid_scope_filter", f"Unsupported scope filter: {scope_filter}")
    if expected_snapshot_hash is not None and (
        not isinstance(expected_snapshot_hash, str)
        or not _SHA256_HEX_RE.fullmatch(expected_snapshot_hash)
    ):
        raise ContextError("invalid_snapshot_hash", "expected_snapshot_hash must be a 64-char hex SHA-256")

    worktree = local_worktree(project)
    repo_key = digest(os.fsencode(os.path.normcase(str(worktree.common))))
    head_sha = (
        None
        if worktree.head.startswith("unborn:")
        else _read(worktree.root, "rev-parse", "--verify", "HEAD")
    )
    safe_branch = redact_text(worktree.head)

    handoff = read_handoff_context(worktree)
    runtime = read_runtime_context(worktree, home, repo_key)

    findings: set[str] = set()
    warnings: set[str] = set()
    warnings.update(runtime.warnings)
    warnings.update(handoff.warnings)

    registry: DecisionRegistryContext | None
    try:
        registry = read_decision_registry(worktree)
    except ContextError as exc:
        registry = None
        if "Duplicate decision id" in exc.detail:
            findings.add("decision_conflict")
        else:
            findings.add("decision_registry_invalid")
    else:
        warnings.update(registry.warnings)
        if _check_decision_conflicts(registry.decisions):
            findings.add("decision_conflict")

    if not handoff.present:
        findings.add("handoff_missing")
    else:
        actual_branch_digest = digest(worktree.head.encode("utf-8"))
        if handoff.branch_digest is not None and handoff.branch_digest != actual_branch_digest:
            findings.add("handoff_revision_drift")
        elif handoff.branch_digest is None and handoff.branch and handoff.branch != safe_branch:
            findings.add("handoff_revision_drift")
        if handoff.revision and head_sha and not head_sha.startswith(handoff.revision):
            findings.add("handoff_revision_drift")

    if handoff.roster_digest is not None and runtime.roster_digest is not None:
        if handoff.roster_digest != runtime.roster_digest:
            findings.add("roster_mismatch")
    elif runtime.roster and handoff.roster and runtime.roster != handoff.roster:
        findings.add("roster_mismatch")

    unreadable_runtime = sorted(set(runtime.warnings) & _UNREADABLE_RUNTIME_WARNINGS)
    if not unreadable_runtime:
        if runtime.pending_handoff_sync > 0:
            findings.add("pending_handoff_sync")
        if runtime.open_tasks:
            findings.add("unfinished_tasks")

    current_snapshot_hash: str | None = None
    decisions_hash: str | None = None
    approved_count = 0
    total_decisions = 0
    if registry is not None:
        decisions_hash = registry.decisions_hash
        total_decisions = len(registry.decisions)
        approved_count = sum(1 for item in registry.decisions if item["status"] == "approved")
        if not unreadable_runtime:
            _, current_snapshot_hash, _, state_warnings = _assemble_snapshot_state(
                worktree=worktree,
                repo_key=repo_key,
                head_sha=head_sha,
                handoff=handoff,
                registry=registry,
                runtime=runtime,
                budget_bytes=budget_bytes,
                scope_filter=scope_filter,
            )
            warnings.update(state_warnings)

    if expected_snapshot_hash is not None and not unreadable_runtime and (
        current_snapshot_hash is None or current_snapshot_hash != expected_snapshot_hash
    ):
        findings.add("snapshot_stale")

    # Report non-blocking warnings separately from actionable drift findings.
    warnings.difference_update({"handoff_missing", "roster_mismatch", "pending_handoff_sync"})
    ordered_findings = sorted(findings)
    if ordered_findings:
        status = "drift_detected"
    elif unreadable_runtime:
        status = "incomplete"
    else:
        status = "clean"
    action_codes = ordered_findings + [code for code in unreadable_runtime if code not in findings]
    recommended_actions = [
        {"code": code, "action": _RECONCILE_ACTIONS[code]}
        for code in action_codes
    ]
    return {
        "schema_version": 1,
        "mode": "reconcile",
        "read_only": True,
        "status": status,
        "repository": repo_key,
        "worktree": worktree.key,
        "branch": safe_branch,
        "head_sha": head_sha,
        "handoff_hash": handoff.handoff_hash,
        "decisions_hash": decisions_hash,
        "snapshot_hash": current_snapshot_hash,
        "expected_snapshot_hash": expected_snapshot_hash,
        "handoff_status": handoff.status,
        "session_id": handoff.session_id,
        "findings": ordered_findings,
        "warnings": sorted(warnings),
        "counts": {
            "open_tasks": None if unreadable_runtime else len(runtime.open_tasks),
            "pending_handoff_sync": None if unreadable_runtime else runtime.pending_handoff_sync,
            "approved_decisions": approved_count,
            "total_decisions": total_decisions,
        },
        "recommended_actions": recommended_actions,
    }


def command(args: Any) -> tuple[dict[str, Any] | str, int]:
    """Execute read-only context bootstrap, snapshot, or reconcile CLI subcommands."""
    try:
        if args.action == "reconcile":
            report = reconcile_context(
                args.project,
                args.home,
                expected_snapshot_hash=args.expected_snapshot_hash,
                budget_bytes=args.budget_bytes,
                scope_filter=args.scope,
            )
            if report["status"] == "clean":
                return report, 0
            if report["status"] == "incomplete":
                return report, 3
            return report, 2
        snapshot = build_snapshot(
            args.project,
            args.home,
            budget_bytes=args.budget_bytes,
            scope_filter=args.scope,
            mode=args.action,
        )
        if args.format == "markdown":
            return snapshot["markdown"], 0
        return snapshot, 0
    except ContextError as exc:
        return {"status": "blocked", "reason": exc.code}, 2
    except (OSError, ValueError, TypeError, sqlite3.Error, subprocess.SubprocessError, Conflict):
        return {"status": "error", "reason": "context_read_failed"}, 4
