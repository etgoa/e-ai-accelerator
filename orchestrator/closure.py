"""Human-confirmed session closure with independently verified local upstream evidence."""

import json
import os
import re
import sqlite3
import subprocess
import uuid
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from . import archive
from .handoff import Worktree, digest, locked
from .lifecycle import _git, _read, check_home, inspect_session, local_worktree, state_home
from .store import Conflict, Store
from .telemetry import append
from .telemetry_db import backup, guards, roster_for, version


def migrate(store: Store) -> None:
    """Extend v1 without replacing its run IDs, tasks, events or participant rows."""
    db = store.db
    if version(db) == 2:
        return
    if version(db) != 1:
        raise Conflict("telemetry_required")
    if (db.execute("SELECT 1 FROM tasks WHERE status!='done' LIMIT 1").fetchone()
            or db.execute("SELECT 1 FROM handoff_sync LIMIT 1").fetchone()
            or db.execute("SELECT 1 FROM participants WHERE stopped_at IS NULL LIMIT 1").fetchone()):
        raise Conflict("migration_busy")
    backup(store.path, "pre-closure")
    db.execute("ALTER TABLE runs RENAME COLUMN state TO legacy_state")
    db.execute("ALTER TABLE runs ADD COLUMN state TEXT NOT NULL DEFAULT 'open' "
               "CHECK(state IN ('open','closing','archived'))")
    db.execute("ALTER TABLE runs ADD COLUMN proof TEXT")
    db.execute("DROP INDEX one_open")
    db.execute("CREATE UNIQUE INDEX one_open ON runs(worktree) WHERE state!='archived'")
    db.execute("""CREATE TABLE receipts(
        run_id TEXT PRIMARY KEY REFERENCES runs(id), generation INTEGER NOT NULL,
        checks TEXT NOT NULL, result TEXT NOT NULL, hash TEXT NOT NULL,
        size INTEGER NOT NULL, utc TEXT NOT NULL)""")
    for name, definition in guards(2).items():
        db.execute("DROP TRIGGER " + name)
        db.execute(definition)
    db.execute("PRAGMA user_version=2")
    version(db)


def upstream(w: Worktree, sha: str) -> str:
    """Only trusted local bare remotes can be checked without network authorization."""
    remote = _read(w.root, "config", "--get", f"branch.{w.head}.remote")
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", remote):
        raise Conflict("remote_unverified")
    ref = _read(w.root, "config", "--get", f"branch.{w.head}.merge")
    if not ref.startswith("refs/heads/"):
        raise Conflict("upstream_unknown")
    _git(w.root, "check-ref-format", ref)
    url = _read(w.root, "remote", "get-url", remote)
    root = Path(url)
    if not root.is_absolute() or url.startswith(("//", "\\\\")):
        raise Conflict("network_proof_unavailable")
    if os.name == "nt":
        import ctypes
        if ctypes.windll.kernel32.GetDriveTypeW(root.anchor) != 3:
            raise Conflict("nonlocal_remote")
    if (root.resolve() != root or root == w.common or
            _read(root, "rev-parse", "--is-bare-repository") != "true" or
            Path(_read(root, "rev-parse", "--absolute-git-dir")).resolve() != root
            or _read(root, "show-ref", "--hash", "--verify", ref) != sha):
        raise Conflict("upstream_changed")
    return digest((str(root) + "\0" + ref).encode())


def latest(db, key):
    if not version(db):
        raise Conflict("telemetry_required")
    run = db.execute("SELECT * FROM runs WHERE worktree=? ORDER BY rowid DESC LIMIT 1", (key,)).fetchone()
    if not run:
        raise Conflict("session_missing")
    uuid.UUID(run["id"])
    uuid.UUID(run["repository"])
    return run


def idle(db, run):
    key = run["worktree"]
    if (db.execute("SELECT 1 FROM tasks WHERE worktree=? AND status!='done'", (key,)).fetchone()
            or db.execute("SELECT 1 FROM handoff_sync WHERE worktree=?", (key,)).fetchone()
            or db.execute("SELECT 1 FROM participants WHERE run_id=? AND stopped_at IS NULL",
                          (run["id"],)).fetchone()
            or roster_for(db, key) != json.loads(run["roster"])):
        raise Conflict("session_busy")


def snapshot(w, home, db, run, args):
    idle(db, run)
    report, code = inspect_session(w.root, home, connection=db)
    if code == 4 or report["worktree"] != w.key or report["branch"] != run["branch"]:
        raise Conflict("identity_changed")
    sha = report["commit_sha"]
    reasons = set(report["reasons"]) - {"remote_unverified", "participants_unverified"}
    data = archive.read_single(w.root / "SESSION-CONTEXT.md")
    header = data.decode("utf-8-sig").partition("## Active Session Roster")[0]
    names = re.findall(r"^- \*\*([^:]+):\*\*", header, re.M)
    if len(set(names)) != len(names) or ("Branch" in names and "Branch / HEAD State" in names):
        raise Conflict("ambiguous_header")
    if re.findall(r"^- \*\*Session ID:\*\* `([^`]+)`", header, re.M) != [run["id"]]:
        raise Conflict("session_id_mismatch")
    if "handoff_revision" in reasons and sha:
        # A tracked file cannot contain the SHA of the commit introducing it.
        parents = _read(w.root, "rev-list", "--parents", "-1", sha).split()
        if len(parents) == 2 and _git(w.root, "diff", "--name-only", "-z", parents[1], sha) == b"SESSION-CONTEXT.md\0":
            from .lifecycle import _handoff
            previous = []
            _handoff(w, parents[1], roster_for(db, w.key), previous)
            if not previous:
                reasons.remove("handoff_revision")
    if reasons:
        raise Conflict(",".join(sorted(reasons)))
    if not args.confirm_stopped or not args.no_pr:
        raise Conflict("confirm_stopped_and_no_pr_required")
    proof = upstream(w, sha)
    if run["state"] == "closing" and (run["source_hash"] != digest(data) or run["head_sha"] != sha or run["proof"] != proof):
        raise Conflict("recovery_mismatch")
    folder = archive.location(home, report["repository"], w.key, run["id"])
    counts = report["changes"]
    facts = db.execute("SELECT count(*) FROM facts WHERE run_id=?", (run["id"],)).fetchone()[0]
    check = dict(session_id=run["id"], generation=run["generation"], sha=sha, source=digest(data),
                 worktree=w.key, repository=report["repository"], counts=counts, facts=facts,
                 upstream=proof, state=run["state"], home=digest(os.fsencode(str(home))))
    token = digest(json.dumps(check, sort_keys=True).encode())
    return token, data, sha, counts, folder, proof


def review(db, w, home, args):
    run = latest(db, w.key)
    if run["state"] == "archived":
        raise Conflict("already_archived")
    if args.reconcile != (run["state"] == "closing"):
        raise Conflict("check_reconcile_mode")
    token, data, sha, counts, folder, proof = snapshot(w, home, db, run, args)
    return run, token, data, sha, counts, folder, proof


def apply(store, w, home, args):
    db = store.db
    run, token, data, sha, counts, folder, proof = review(db, w, home, args)
    if token != args.confirm:
        raise Conflict("preview_changed")
    check_home(w, home, pin=True)
    with store.write():
        migrate(store)
        current = latest(db, w.key)
        idle(db, current)
        if dict(run) != {k: current[k] for k in run.keys()}:
            raise Conflict("reservation_changed")
        result = db.execute("UPDATE runs SET state='closing',generation=generation+1,source_hash=?,"
                            "head_sha=?,proof=? WHERE id=? AND state=? AND generation=?",
                            (digest(data), sha, proof, run["id"], run["state"], run["generation"]))
        if result.rowcount != 1:
            raise Conflict("reservation_changed")
    reserved = latest(db, w.key)
    generation = run["generation"] + 1
    if reserved["generation"] != generation or reserved["id"] != run["id"]:
        raise Conflict("reservation_changed")
    archive.location(home, folder.parent.parent.name, w.key, run["id"], create=True)
    final = archive.publish(folder, data)
    # Recheck all evidence against the original preview after I/O.
    if snapshot(w, home, db, run, args)[0] != token:
        raise Conflict("evidence_changed")
    with store.write():
        idle(db, reserved)
        archive.verify(final, data)
        if (archive.read_single(w.root / "SESSION-CONTEXT.md") != data or
                Worktree.find(w.root, reader=_read) != w or _read(w.root, "rev-parse", "HEAD") != sha):
            raise Conflict("identity_changed")
        utc = datetime.now(timezone.utc).isoformat()
        db.execute("INSERT INTO receipts VALUES(?,?,?,'archived',?,?,?)",
                   (run["id"], generation, json.dumps(counts), digest(data), len(data), utc))
        for kind in ("session.completed", "session.archived"):
            append(db, reserved, kind, kind, "release-approver", "human", sha)
        if db.execute("UPDATE runs SET state='archived' WHERE id=? AND generation=? "
                      "AND state='closing' AND source_hash=? AND head_sha=?",
                      (run["id"], generation, digest(data), sha)).rowcount != 1:
            raise Conflict("reservation_changed")
    return dict(status="archived", session_id=run["id"], sha256=digest(data), size=len(data),
                generation=generation, utc=utc, next_action="keep_worktree")


def rescue(args, w, home, repo):
    """Copy just the handoff, even with pending work. No session or database transition."""
    source = w.root / "SESSION-CONTEXT.md"
    data = archive.read_single(source)
    key = digest(b"rescue-only")
    token = digest(json.dumps(["rescue", repo, w.key, w.head, str(home), digest(data)]).encode())
    archive.location(home, repo, w.key, key)
    result = dict(status="rescue_preview", sha256=digest(data), size=len(data),
                  next_action="keep_worktree")
    if not args.apply:
        return dict(result, confirm=token), 0
    if args.confirm != token:
        raise Conflict("preview_changed")
    with locked(w):
        if archive.read_single(source) != data or Worktree.find(w.root, reader=_read) != w:
            raise Conflict("identity_changed")
        folder = archive.location(home, repo, w.key, key, create=True)
        archive.publish(folder, data)
        if archive.read_single(source) != data:
            raise Conflict("handoff_changed")
    return dict(result, status="rescued_only"), 0


def recover_runtime(w, path, args):
    """Authorize SQLite recovery separately. Never treat this token as a close approval."""
    def fingerprint():
        signature = ["sqlite-recovery", w.key, str(path)]
        archive.outside(path.parent)
        for suffix in ("", "-journal", "-wal", "-shm"):
            file = Path(str(path) + suffix)
            if not suffix or os.path.lexists(file):
                info = file.lstat()
                if (file.is_symlink() or file.resolve() != file or not file.is_file()
                        or info.st_nlink != 1):
                    raise Conflict("unsafe_runtime_file")
                signature.append([suffix, info.st_ino, info.st_size, info.st_mtime_ns])
        return digest(json.dumps(signature).encode())

    token = fingerprint()
    if not args.apply:
        return dict(status="runtime_recovery_preview", confirm=token, next_action="keep_worktree"), 0
    if not args.confirm_stopped or args.confirm != token:
        raise Conflict("runtime_recovery_confirmation_required")
    with locked(w):
        check_home(w, state_home(args.home))
        if local_worktree(args.project) != w or fingerprint() != args.confirm:
            raise Conflict("runtime_changed")
        with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=0)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            if not version(db):
                raise Conflict("telemetry_required")
            if db.execute("PRAGMA wal_checkpoint(FULL)").fetchone()[0]:
                raise Conflict("runtime_busy")
    return dict(status="runtime_reopened", next_action="repeat_preview"), 0


def command(args) -> tuple[dict, int]:
    """Default to a read-only preview. Fail closed with no raw Git, SQL or path errors."""
    try:
        home = state_home(args.home)
        w = local_worktree(args.project)
        check_home(w, home)
        report, code = inspect_session(args.project, home)
        if code == 4 or not report.get("repository"):
            raise Conflict("inspection_failed")
        if w.key != report["worktree"]:
            raise Conflict("identity_changed")
        if args.action == "rescue":
            return rescue(args, w, home, report["repository"])
        path = home / ".e-ai-accelerator" / "runtime" / report["repository"] / "orchestrator.db"
        archive.outside(path.parent)
        if not path.is_file() or path.resolve() != path or path.stat().st_nlink != 1:
            raise Conflict("private_runtime_required")
        if any(os.path.lexists(str(path) + s) for s in ("-wal", "-journal", "-shm")):
            if args.reconcile:
                return recover_runtime(w, path, args)
            raise Conflict("runtime_busy")
        if not args.apply:
            with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
                db.row_factory = sqlite3.Row
                db.execute("PRAGMA trusted_schema=OFF")
                run, token, data, sha, counts, _, _ = review(db, w, home, args)
                return dict(status="preview", confirm=token, session_id=run["id"], sha=sha,
                            sha256=digest(data), size=len(data), counts=counts,
                            next_action="keep_worktree"), 0
        if not args.confirm or not args.confirm_stopped or not args.no_pr:
            raise Conflict("explicit_confirmation_required")
        with locked(w):
            store = Store(path)
            with closing(store.db):
                return apply(store, w, home, args), 0
    except Conflict as exc:
        reason = str(exc)
        code = 3 if reason in ("network_proof_unavailable", "remote_unverified", "runtime_busy",
                               "confirm_stopped_and_no_pr_required") else 2
        return dict(status="blocked", reasons=reason.split(","), next_action="keep_worktree"), code
    except (OSError, ValueError, TypeError, RuntimeError, sqlite3.Error, subprocess.SubprocessError):
        return dict(status="error", reasons=["verification_failed"], next_action="keep_worktree"), 4
