"""Explicit local telemetry adoption. All schema changes run under BEGIN IMMEDIATE."""

import json
import os
import sqlite3
import uuid
from contextlib import closing
from pathlib import Path

from .models import ACTORS, ROLES
from .store import Conflict

LEGACY = ("sessions", "tasks", "events", "handoff_sync")
DDL = (
    """CREATE TABLE runs(
        id TEXT PRIMARY KEY, worktree TEXT NOT NULL REFERENCES sessions(worktree),
        repository TEXT NOT NULL, state TEXT NOT NULL CHECK(state='open'),
        generation INTEGER NOT NULL, head_sha TEXT, branch TEXT NOT NULL,
        source_hash TEXT, initial_roster TEXT NOT NULL, roster TEXT NOT NULL, issue_id INTEGER)""",
    "CREATE UNIQUE INDEX one_open ON runs(worktree) WHERE state='open'",
    """CREATE TABLE participants(
        run_id TEXT REFERENCES runs(id), actor TEXT, instance TEXT, heartbeat REAL,
        stopped_at REAL, PRIMARY KEY(run_id,instance))""",
    """CREATE TABLE facts(
        event_id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(id),
        seq INTEGER NOT NULL, transition_key TEXT NOT NULL, json TEXT NOT NULL,
        UNIQUE(run_id,seq), UNIQUE(run_id,transition_key))""",
    """CREATE TABLE quarantine(
        run_id TEXT REFERENCES runs(id), reason TEXT NOT NULL, created REAL NOT NULL,
        fingerprint TEXT NOT NULL, UNIQUE(run_id,reason,fingerprint))""",
)


def guards(schema=1) -> dict[str, str]:
    """Require a connection-local collation, safe with trusted_schema disabled."""
    result = {}
    for table in LEGACY:
        for op in ("INSERT", "UPDATE", "DELETE"):
            name = f"telemetry_{table}_{op}"
            refs = {"INSERT": ("NEW",), "DELETE": ("OLD",), "UPDATE": ("OLD", "NEW")}[op]
            reserve = ""
            if schema == 2:
                reserve = "".join(
                    f"SELECT CASE WHEN EXISTS(SELECT 1 FROM runs WHERE worktree={ref}.worktree) "
                    f"AND NOT EXISTS(SELECT 1 FROM runs WHERE worktree={ref}.worktree AND state='open') "
                    "THEN RAISE(ABORT,'session reserved') END; " for ref in refs)
            result[name] = (
                f"CREATE TRIGGER {name} BEFORE {op} ON {table} BEGIN "
                "SELECT CASE WHEN 'a' COLLATE e_ai_writer_v1 >= 'b' "
                "THEN RAISE(ABORT,'writer mismatch') END; " + reserve + "END")
    return result


def version(db: sqlite3.Connection) -> int:
    value = db.execute("PRAGMA user_version").fetchone()[0]
    if value not in (0, 1, 2):
        raise Conflict("Unknown runtime schema")
    if value:
        actual = dict(db.execute("SELECT name,sql FROM sqlite_master WHERE type='trigger'"))
        if actual != guards(value):
            raise Conflict("Runtime guards differ from the migration")
    return value


def backup(path: Path, prefix="pre-telemetry") -> None:
    """Save a private, consistent SQLite snapshot while another connection holds the writer lock."""
    target = path.with_name(f"{prefix}-{uuid.uuid4().hex}.db")
    os.close(os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    try:
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as source, closing(
                sqlite3.connect(target)) as dest:
            for connection in (source, dest):
                connection.execute("PRAGMA trusted_schema=OFF")
                connection.execute("PRAGMA busy_timeout=5000")
            source.backup(dest)
            if dest.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise Conflict("Backup failed validation")
    except BaseException:
        # Only this call's exclusive, failed snapshot. Never touch the original.
        target.unlink(missing_ok=True)
        raise


def migrate(db: sqlite3.Connection, path: Path) -> None:
    if not db.in_transaction or version(db):
        raise Conflict("Expected a locked legacy runtime")
    tables = {r[0] for r in db.execute(
        "SELECT name FROM sqlite_master WHERE type IN ('table','trigger','view')")}
    if tables != set(LEGACY):
        raise Conflict("Unexpected legacy schema")
    if (db.execute("SELECT 1 FROM handoff_sync LIMIT 1").fetchone()
            or db.execute("SELECT 1 FROM tasks WHERE status NOT IN ('queued','done') LIMIT 1").fetchone()):
        raise Conflict("Resolve pending work before migration")
    backup(path)
    for sql in (*DDL, *guards().values()):
        db.execute(sql)
    db.execute("PRAGMA user_version=1")
    version(db)


def roster_for(db: sqlite3.Connection, key: str) -> dict:
    row = db.execute("SELECT roster FROM sessions WHERE worktree=?", (key,)).fetchone()
    if row:
        roster = json.loads(row[0])
        if (isinstance(roster, dict) and set(roster) == set(ROLES)
                and all(a in ACTORS for a in roster.values())
                and roster["release-approver"] == "human"):
            return roster
    raise Conflict("Start a session with a valid roster and human release approver")


def enable(store, worktree, issue: int | None, new_run=False) -> dict:
    from .lifecycle import _read
    from .telemetry import append

    db, key = store.db, worktree.key
    if issue is not None and not 0 < issue < 2**63:
        raise Conflict("Invalid issue number")
    sha = None if worktree.head.startswith("unborn:") else _read(worktree.root, "rev-parse", "HEAD")
    with store.write():
        roster = roster_for(db, key)
        if not version(db):
            migrate(db, store.path)
        current = db.execute("SELECT * FROM runs WHERE worktree=? ORDER BY rowid DESC LIMIT 1", (key,)).fetchone()
        if current and current["state"] == "closing":
            raise Conflict("Reconcile the interrupted closure first")
        if new_run != bool(current and current["state"] == "archived"):
            raise Conflict("A new run requires an archived predecessor and --new-run")
        if current and not new_run:
            if current["issue_id"] != issue:
                raise Conflict("Session already linked with different issue")
            return {"session_id": current["id"]}
        if (db.execute("SELECT 1 FROM tasks WHERE worktree=? AND status NOT IN ('queued','done')",
                       (key,)).fetchone() or
                db.execute("SELECT 1 FROM handoff_sync WHERE worktree=?", (key,)).fetchone()):
            raise Conflict("Resolve pending work before adoption")
        repo = db.execute("SELECT repository FROM runs LIMIT 1").fetchone()
        run_id = str(uuid.uuid4())
        legacy = "legacy_state," if version(db) == 2 else ""
        default = "'open'," if legacy else ""
        db.execute(f"INSERT INTO runs({legacy}id,worktree,repository,state,generation,head_sha,branch,"
                   f"source_hash,initial_roster,roster,issue_id) VALUES ({default}?,?,?,'open',1,?,?,NULL,?,?,?)",
                   (run_id, key, repo[0] if repo else str(uuid.uuid4()), sha,
                    worktree.head, json.dumps(roster), json.dumps(roster), issue))
        run = db.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
        append(db, run, "start", "session.started", "release-approver", "human", sha)
        return {"session_id": run_id}
