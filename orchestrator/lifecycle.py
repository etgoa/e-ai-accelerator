"""Offline observations only. Never acquire a lease or grant clearance."""

import json
import locale
import os
import re
import sqlite3
import subprocess
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from .handoff import Worktree, digest
from .models import ROLES


def _git(root: Path, *args: str, data: bytes = b"") -> bytes:
    env = dict(os.environ, GIT_OPTIONAL_LOCKS="0", GIT_NO_LAZY_FETCH="1",
               GIT_ALLOW_PROTOCOL="", GIT_TERMINAL_PROMPT="0")
    return subprocess.run(["git", "-C", str(root), *args], input=data, env=env,
                          capture_output=True, check=True, timeout=15).stdout


def _read(root: Path, *args: str) -> str:
    return _git(root, *args).decode().strip()


def state_home(home: Path) -> Path:
    """Expand Windows short names without accepting symlink or junction redirects."""
    original = home.absolute()
    if any(p.is_symlink() or getattr(p, "is_junction", lambda: False)()
           for p in (original, *original.parents)):
        raise ValueError("Redirected state home")
    return original.resolve()


def check_home(w: Worktree, home: Path, *, pin=False) -> None:
    """Bind managed writers to one resolved runtime at the first confirmed closure."""
    from .store import Conflict
    marker = w.common / "e-ai-state-home.sha256"
    expected = digest(os.fsencode(os.path.normcase(str(home.resolve())))).encode()
    if pin:
        try:
            with marker.open("xb") as out:
                out.write(expected)
                out.flush()
                os.fsync(out.fileno())
        except FileExistsError:
            pass
    if os.path.lexists(marker):
        if (marker.resolve() != marker or not marker.is_file() or marker.stat().st_nlink != 1
                or marker.stat().st_size != 64 or marker.read_bytes() != expected):
            raise Conflict("runtime_home_mismatch")


def _runtime(path: Path, key: str, reasons: list[str]) -> dict:
    # Even mode=ro can create WAL sidecars. Never ignore uncheckpointed data.
    def busy() -> bool:
        return any(os.path.lexists(str(path) + suffix)
                   for suffix in ("-wal", "-shm", "-journal"))

    if path.resolve() != path.absolute() or busy():
        reasons.append("runtime_unavailable")
        return {}
    if not path.is_file():
        reasons.append("runtime_missing")
        return {}
    before = path.stat()
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        if db.execute("PRAGMA user_version").fetchone()[0] not in (0, 1, 2):
            reasons.append("unknown_schema")
            return {}
        row = db.execute("SELECT roster FROM sessions WHERE worktree=?", (key,)).fetchone()
        tasks = db.execute("SELECT count(*) FROM tasks WHERE worktree=? AND status!='done'",
                           (key,)).fetchone()[0]
        sync = db.execute("SELECT count(*) FROM handoff_sync WHERE worktree=?", (key,)).fetchone()[0]
    after = path.stat()
    if busy() or (before.st_ino, before.st_mtime_ns, before.st_size) != (
            after.st_ino, after.st_mtime_ns, after.st_size):
        reasons.append("runtime_changed")
        return {}
    if tasks:
        reasons.append("unfinished_tasks")
    if sync:
        reasons.append("unresolved_sync")
    if not row:
        reasons.append("roster_missing")
        return {}
    roster = json.loads(row[0])
    if not isinstance(roster, dict) or set(roster) != set(ROLES):
        raise ValueError
    return roster


def _handoff(w: Worktree, sha: str, roster: dict, reasons: list[str]) -> None:
    path = w.root / "SESSION-CONTEXT.md"
    if not path.is_file() or path.resolve() != path or path.stat().st_nlink != 1:
        reasons.append("handoff_unavailable")
        return
    with path.open(encoding="utf-8-sig") as stream:
        header, _, body = stream.read(32768).partition("## Active Session Roster")
    fields = dict(re.findall(r"^- \*\*(.+?):\*\* `([^`\n]+)`", header, re.M))
    branch = fields.get("Branch / HEAD State", fields.get("Branch"))
    if (Path(fields.get("Worktree", "")) != w.root or branch != w.head
            or not fields.get("Session ID")):
        reasons.append("handoff_identity")
    revision = re.search(
        r"^- \*\*Branch(?: / HEAD State)?:\*\* `[^`\n]+` at `([0-9a-f]{7,64})`[ \t]*$",
        header, re.M)
    if sha and (not revision or not sha.startswith(revision[1])):
        reasons.append("handoff_revision")
    common = digest(w.common.as_posix().lower().encode())[:12]
    if fields.get("Repo Common ID") != common:
        # Legacy init_project decoded Git stdout using the ambient Windows code page.
        legacy = w.common.as_posix().encode().decode(locale.getpreferredencoding(False), "replace")
        if fields.get("Repo Common ID") == digest(legacy.lower().encode())[:12]:
            reasons.append("legacy_common_encoding")
        else:
            reasons.append("common_id_unverified")
    if fields.get("Status") != "done":
        reasons.append("handoff_not_done")
    rows = dict(re.findall(r"^\| `([^\n`]+)` \| `([^\n`]+)` \|", body.split("\n## ")[0], re.M))
    if not roster or rows != roster:
        reasons.append("roster_unverified")


def _changes(root: Path, reasons: list[str]) -> dict:
    config = _git(root, "config", "--name-only", "--list").lower().splitlines()
    if b"core.fsmonitor" in config or b"core.splitindex" in config:
        reasons.append("index_extensions_unverified")
        return {}
    index = _git(root, "ls-files", "-v", "--stage", "-z").split(b"\0")[:-1]
    if any(item[:1].islower() or item.startswith(b"S ") for item in index):
        reasons.append("hidden_index_flags")
    if any(item[2:8] == b"160000" for item in index):
        reasons.append("submodules_unverified")
    # Avoid invoking configured clean filters on tracked data.
    names = b"".join(item.split(b"\t", 1)[1] + b"\0" for item in index)
    attrs = _git(root, "check-attr", "-z", "--stdin", "filter", data=names)
    if any(v not in (b"unspecified", b"unset") for v in attrs.split(b"\0")[2::3]):
        reasons.append("filtered_files")
        return {}
    raw = _git(root, "status", "--porcelain=v2", "-z", "--no-renames",
               "--untracked-files=all", "--ignored=matching", "--ignore-submodules=all")
    counts = dict(staged=0, unstaged=0, conflicts=0, untracked=0, ignored=0)
    for item in raw.split(b"\0"):
        if item.startswith(b"1 "):
            counts["staged"] += item[2:3] != b"."
            counts["unstaged"] += item[3:4] != b"."
        elif item:
            counts[{b"u": "conflicts", b"?": "untracked", b"!": "ignored"}[item[:1]]] += 1
    if any(value for key, value in counts.items() if key != "ignored"):
        reasons.append("local_changes")
    return counts


def local_worktree(project: Path) -> Worktree:
    """Reject Git environment overrides before resolving a local worktree."""
    if any(os.environ.get("GIT_" + name) for name in (
            "DIR", "WORK_TREE", "COMMON_DIR", "INDEX_FILE", "OBJECT_DIRECTORY",
            "ALTERNATE_OBJECT_DIRECTORIES", "CONFIG_PARAMETERS", "CONFIG_COUNT")):
        raise ValueError
    return Worktree.find(project, reader=_read)


def inspect_session(project: Path, home: Path, *, connection=None) -> tuple[dict, int]:
    """Return a redacted local snapshot and an indeterminate or error exit code."""
    reasons = ["remote_unverified", "participants_unverified"]
    report = dict(utc=datetime.now(timezone.utc).isoformat(), reasons=reasons,
                  status="indeterminate", next_action="keep_worktree")
    try:
        w = local_worktree(project)
        repo = digest(os.fsencode(os.path.normcase(str(w.common))))
        sha = _git(w.root, "rev-parse", "--verify", "HEAD").decode().strip() if not (
            w.head.startswith("unborn:")) else ""
        report.update(repository=repo, worktree=w.key, branch=w.head, commit_sha=sha or None)
        entries = _git(w.root, "worktree", "list", "--porcelain", "-z").split(b"\0\0")
        position, fields = next((i, item.split(b"\0")) for i, item in enumerate(entries)
                                if item and Path(item.split(b"\0")[0][9:].decode()).resolve() == w.root)
        report["primary"] = position == 0
        if any(f.startswith((b"locked", b"prunable")) for f in fields):
            reasons.append("restricted_worktree")
        if not sha or w.head.startswith("detached:"):
            reasons.append("unborn" if not sha else "detached")
        elif (b"HEAD " + sha.encode() not in fields or
              b"branch refs/heads/" + w.head.encode() not in fields):
            reasons.append("git_identity")
        elif _git(w.root, "for-each-ref", "--format=%(upstream)", "refs/heads/" + w.head).strip():
            try:
                left, right = _git(w.root, "rev-list", "--left-right", "--count",
                                   "HEAD...@{upstream}").split()
                report.update(ahead=int(left), behind=int(right))
                if int(left) or int(right):
                    reasons.append("out_of_sync")
            except subprocess.CalledProcessError:
                reasons.append("upstream_unavailable")
        else:
            reasons.append("no_upstream")
        if _git(w.root, "rev-parse", "--is-shallow-repository").strip() == b"true":
            reasons.append("shallow")
        if any((w.private / name).exists() for name in (
                "MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-apply",
                "rebase-merge", "sequencer", "BISECT_START", "index.lock")):
            reasons.append("git_operation")
        report["changes"] = _changes(w.root, reasons)
        check_home(w, home)
        path = state_home(home) / ".e-ai-accelerator" / "runtime" / repo / "orchestrator.db"
        if connection is None:
            roster = _runtime(path, w.key, reasons)
        else:
            from .telemetry_db import roster_for
            roster = roster_for(connection, w.key)
        _handoff(w, sha, roster, reasons)
        if Worktree.find(project, reader=_read) != w or (sha and _git(
                w.root, "rev-parse", "HEAD").decode().strip() != sha):
            reasons.append("identity_changed")
        return report, 3
    except (OSError, ValueError, KeyError, IndexError, TypeError, StopIteration,
            RuntimeError, sqlite3.Error, subprocess.SubprocessError):
        report["status"] = "inspection_error"
        return report, 4
