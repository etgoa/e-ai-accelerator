"""Read-only evidence for a human reviewing a registered temporary worktree."""

import json
import os
import sqlite3
import subprocess
import time
from contextlib import closing
from pathlib import Path

from . import archive
from .closure import latest, snapshot, upstream
from .handoff import digest
from .lifecycle import _git, _read, check_home, local_worktree, state_home
from .store import Conflict
from .telemetry import validate

VALID_SECONDS = 300


def fingerprint(parts) -> str:
    return digest(json.dumps(parts, sort_keys=True, separators=(",", ":")).encode())


def incarnation(path: Path) -> tuple:
    info = path.lstat()
    if (not info.st_ino or path.is_symlink() or path.resolve() != path
            or getattr(path, "is_junction", lambda: False)()):
        raise Conflict("ambiguous_identity")
    return info.st_dev, info.st_ino, getattr(info, "st_birthtime_ns", None)


def pair(args):
    primary = local_worktree(args.project)
    if args.project.absolute() != primary.root or primary.private != primary.common:
        raise Conflict("primary_required")
    if args.target.absolute() == primary.root:
        raise Conflict("primary_protected")
    listing = _git(primary.root, "worktree", "list", "--porcelain", "-z")
    roots = [Path(item.split(b"\0")[0][9:].decode()) for item in listing.split(b"\0\0") if item]
    target = args.target.absolute()
    if not roots or roots[0] != primary.root or roots[1:].count(target) != 1:
        raise Conflict("unregistered_worktree")
    if any(p != target and (p.is_relative_to(target) or target.is_relative_to(p)) for p in roots):
        raise Conflict("nested_worktree")
    w = local_worktree(target)
    if (w.root != target or w.common != primary.common or w.private.parent != w.common / "worktrees"
            or w.head.startswith(("detached:", "unborn:")) or w.head == args.base):
        raise Conflict("invalid_target")
    if (w.private / "locked").exists() or (w.private / "index.lock").exists():
        raise Conflict("restricted_worktree")
    if (os.path.lexists(w.private / "modules") or any(
            item.startswith(b"160000 ") for item in _git(target, "ls-files", "--stage", "-z").split(b"\0"))):
        raise Conflict("submodule_state")
    # Require Git's two registration files to agree in both directions.
    link = w.root / ".git"
    back = w.private / "gitdir"
    if (Path(archive.read_single(back).decode().strip()) != link
            or _read(target, "rev-parse", "--absolute-git-dir") != w.private.as_posix()):
        raise Conflict("registration_mismatch")
    _git(primary.root, "check-ref-format", "refs/heads/" + args.base)
    return primary, w


def stable_runtime(path: Path) -> tuple:
    archive.outside(path.parent)
    if not path.is_file() or path.stat().st_nlink != 1:
        raise Conflict("missing_runtime")
    if any(os.path.lexists(str(path) + s) for s in ("-wal", "-shm", "-journal")):
        raise Conflict("runtime_busy")
    info = path.stat()
    return incarnation(path), info.st_size, info.st_mtime_ns


def receipt(db, run, data: bytes) -> None:
    row = db.execute("SELECT * FROM receipts WHERE run_id=?", (run["id"],)).fetchone()
    if (not row or row["generation"] != run["generation"] or row["result"] != "archived"
            or row["size"] != len(data) or row["hash"] != digest(data)
            or row["hash"] != run["source_hash"]):
        raise Conflict("invalid_receipt")
    facts = db.execute("SELECT * FROM facts WHERE run_id=? ORDER BY seq DESC LIMIT 2",
                       (run["id"],)).fetchall()
    if len(facts) != 2 or facts[0]["seq"] != facts[1]["seq"] + 1:
        raise Conflict("missing_terminal_events")
    for item, kind in zip(facts, ("session.archived", "session.completed")):
        event = json.loads(item["json"])
        if (validate(event) != item["json"] or event["type"] != kind
                or event["session_id"] != run["id"] or event["repository"] != run["repository"]
                or event["seq"] != item["seq"] or event["event_id"] != item["event_id"]
                or event.get("commit_sha") != run["head_sha"] or event["actor"] != "human"
                or event["role"] != "release-approver"):
            raise Conflict("invalid_terminal_event")


def tracking(w) -> tuple[str, Path]:
    """Reject missing, ambiguous, relative and network destinations before resolution."""
    try:
        remote = _read(w.root, "config", "--get", f"branch.{w.head}.remote")
        merge = _read(w.root, "config", "--get", f"branch.{w.head}.merge")
        if not remote or remote.startswith("-") or remote == ".":
            raise Conflict("tracking_unavailable")
        url = _read(w.root, "remote", "get-url", "--all", remote)
    except subprocess.CalledProcessError as exc:
        raise Conflict("tracking_unavailable") from exc
    if merge != "refs/heads/" + w.head:
        raise Conflict("base_upstream_mismatch")
    root = Path(url)
    if len(url.splitlines()) != 1 or not root.is_absolute() or url.startswith(("//", "\\\\")):
        raise Conflict("network_proof_unavailable")
    if os.name == "nt":
        import ctypes
        if ctypes.windll.kernel32.GetDriveTypeW(root.anchor) != 3:
            raise Conflict("nonlocal_remote")
    try:
        resolved = root.resolve(strict=True)
    except OSError as exc:
        raise Conflict("tracking_unavailable") from exc
    if root != resolved:
        raise Conflict("ambiguous_remote")
    return remote, resolved


def integration(primary, w, sha: str, base: str) -> str:
    """Require the named base on the same verified bare upstream as the target."""
    if primary.head != base:
        raise Conflict("base_not_checked_out")
    base_sha = _read(primary.root, "rev-parse", "--verify", "HEAD")
    if tracking(primary) != tracking(w):
        raise Conflict("base_upstream_mismatch")
    try:
        upstream(primary, base_sha)
        cached = _read(primary.root, "rev-parse", "@{upstream}")
    except subprocess.CalledProcessError as exc:
        raise Conflict("tracking_unavailable") from exc
    if (cached != base_sha
            or _read(primary.root, "rev-parse", "--is-shallow-repository") != "false"
            or (w.common / "info" / "grafts").exists()
            or _read(primary.root, "for-each-ref", "refs/replace")):
        raise Conflict("unverified_history")
    try:
        _git(primary.root, "merge-base", "--is-ancestor", sha, base_sha)
    except subprocess.CalledProcessError as exc:
        if exc.returncode == 1:
            raise Conflict("not_integrated") from exc
        raise
    return base_sha


def observe(args) -> dict:
    primary, w = pair(args)
    home = state_home(args.home)
    check_home(w, home)
    repo = digest(os.fsencode(os.path.normcase(str(w.common))))
    path = home / ".e-ai-accelerator" / "runtime" / repo / "orchestrator.db"
    before = stable_runtime(path)
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA trusted_schema=OFF")
        run = latest(db, w.key)
        if run["branch"] != w.head:
            raise Conflict("branch_changed")
        files = [w.root, w.root / ".git", w.private, w.private / "gitdir"]
        identity = fingerprint([repo, w.key, run["id"], w.head, args.base, str(home),
                                [incarnation(p) for p in files]])
        evidence = dict(repository=repo, worktree=w.key, session_id=run["id"],
                        registration=identity, base=args.base)
        if args.action == "identity":
            if run["state"] != "open":
                raise Conflict("registration_window_closed")
        else:
            if args.registration != identity:
                raise Conflict("registration_changed")
            if run["state"] != "archived":
                raise Conflict("not_archived")
            if not (w.common / "e-ai-state-home.sha256").is_file():
                raise Conflict("missing_home_pin")
            tracking(w)
            token, data, sha, counts, folder, proof = snapshot(w, home, db, run, args)
            if counts["ignored"]:
                raise Conflict("ignored_files")
            if sha != run["head_sha"] or proof != run["proof"]:
                raise Conflict("archived_identity_changed")
            receipt(db, run, data)
            archive.verify(folder / (run["source_hash"] + ".md"), data)
            evidence.update(generation=run["generation"], commit_sha=sha,
                            base_sha=integration(primary, w, sha, args.base),
                            archive_sha256=run["source_hash"], snapshot=token,
                            runtime=fingerprint(before))
    if stable_runtime(path) != before:
        raise Conflict("runtime_changed")
    return evidence


def report(args) -> tuple[dict, int]:
    """Issue short-lived evidence, never authorization or a removal instruction."""
    result = dict(authorized=False, next_action="keep_worktree")
    try:
        issued = int(time.time())
        evidence = observe(args)
        if args.action == "identity":
            return dict(result, **evidence, status="identity_only"), 0
        if args.recheck is not None:
            stamp, _, _ = args.recheck.partition(".")
            if not stamp.isdecimal() or len(stamp) > 12:
                raise Conflict("invalid_recheck")
            issued = int(stamp)
        ticket = f"{issued}." + fingerprint([issued, evidence])
        if args.recheck is not None and ticket != args.recheck:
            raise Conflict("evidence_changed")
        if observe(args) != evidence:
            raise Conflict("late_change")
        if not issued <= int(time.time()) < issued + VALID_SECONDS:
            raise Conflict("expired_evidence")
        return dict(result, **evidence, status="eligible_for_human_review",
                    expires_utc_epoch=issued + VALID_SECONDS, recheck=ticket), 0
    except Conflict as error:
        reason = str(error)
        unknown = reason in ("network_proof_unavailable", "confirm_stopped_and_no_pr_required",
                             "tracking_unavailable", "runtime_busy", "missing_runtime", "remote_unverified", "nonlocal_remote")
        return dict(result, status="indeterminate" if unknown else "blocked",
                    reasons=reason.split(",")), 3 if unknown else 2
    except (OSError, sqlite3.Error, subprocess.SubprocessError, ValueError, TypeError,
            KeyError, IndexError, RuntimeError):
        return dict(result, status="inspection_error", reasons=["verification_failed"]), 4
