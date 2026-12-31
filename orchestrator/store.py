"""SQLite task state and fenced publication records."""

import json
import sqlite3
import time
import uuid
from contextlib import contextmanager

from .models import Attempt


class Conflict(RuntimeError):
    pass


class Store:
    def __init__(self, path):
        self.path = path.absolute()
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA busy_timeout = 5000")
        from .telemetry_db import version

        self.db.execute("PRAGMA trusted_schema=OFF")
        try:
            migrated = version(self.db)
        except BaseException:
            self.db.close()
            raise
        self.db.create_collation("e_ai_writer_v1", lambda a, b: (a > b) - (a < b))
        self.db.execute("PRAGMA journal_mode = WAL")
        self.db.execute("PRAGMA foreign_keys = ON")
        if migrated:
            return
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS sessions (
                worktree TEXT PRIMARY KEY, roster TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY, worktree TEXT NOT NULL, role TEXT NOT NULL,
                prompt TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'queued',
                attempt TEXT, fence INTEGER NOT NULL DEFAULT 0, expires REAL,
                binding TEXT
            );
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY, worktree TEXT NOT NULL, task INTEGER,
                event TEXT NOT NULL, created REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS handoff_sync (
                worktree TEXT PRIMARY KEY, sync_id TEXT NOT NULL UNIQUE,
                head TEXT NOT NULL, old_hash TEXT NOT NULL, new_hash TEXT NOT NULL,
                payload BLOB NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
                recovery_fence INTEGER NOT NULL DEFAULT 0, recovery_owner TEXT
            );
        """)

    @contextmanager
    def write(self):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            from .telemetry_db import version
            version(self.db)
            yield
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    def event(self, worktree, event, task=None):
        cursor = self.db.execute(
            "INSERT INTO events(worktree,event,task,created) VALUES(?,?,?,?)",
            (worktree, event, task, time.time()),
        )

        if self.db.execute("PRAGMA user_version").fetchone()[0]:
            from .telemetry import record
            record(self, worktree, event, task, cursor.lastrowid)

    def task(self, worktree, task_id):
        row = self.db.execute(
            "SELECT * FROM tasks WHERE worktree=? AND id=?", (worktree, task_id)
        ).fetchone()
        if row is None:
            raise Conflict("Task is absent from this worktree")
        return row

    def add(self, worktree, role, prompt):
        with self.write():
            cursor = self.db.execute(
                "INSERT INTO tasks(worktree,role,prompt) VALUES(?,?,?)", (worktree, role, prompt)
            )
            self.event(worktree, "queued", cursor.lastrowid)
            return cursor.lastrowid

    def claim(self, worktree, task_id, duration=300):
        with self.write():
            row = self.task(worktree, task_id)
            if row["status"] != "queued":
                raise Conflict("Task is not queued")
            busy = self.db.execute(
                "SELECT 1 FROM tasks WHERE worktree=? AND status='in_progress'", (worktree,)
            ).fetchone()
            if busy:
                raise Conflict("Worktree has an active attempt. Resolve containment before retrying.")
            attempt = Attempt(task_id, uuid.uuid4().hex, row["fence"] + 1)
            self.db.execute(
                "UPDATE tasks SET status='in_progress',attempt=?,fence=?,expires=?,binding=NULL WHERE id=?",
                (attempt.id, attempt.fence, time.time() + duration, task_id),
            )
            self.event(worktree, "in_progress", task_id)
            return attempt

    def heartbeat(self, worktree, attempt, duration=300):
        with self.write():
            self._active_update(worktree, attempt, "expires=?", (time.time() + duration,))
            if self.db.execute("PRAGMA user_version").fetchone()[0]:
                self.db.execute("UPDATE participants SET heartbeat=? WHERE instance=? AND run_id IN "
                                "(SELECT id FROM runs WHERE worktree=?)",
                                (time.time(), attempt.id, worktree))

    def _active_update(self, worktree, attempt, assignment, values):
        result = self.db.execute(
            f"UPDATE tasks SET {assignment} WHERE worktree=? AND id=? AND attempt=? "
            "AND fence=? AND expires>? AND status='in_progress'",
            (*values, worktree, attempt.task_id, attempt.id, attempt.fence, time.time()),
        )
        if result.rowcount != 1:
            raise Conflict("Attempt expired or superseded")

    def finish(self, worktree, attempt, status, binding=None):
        if status not in {"blocked", "awaiting_review", "awaiting_human"}:
            raise Conflict("Invalid result state")
        if (status == "awaiting_human") != (binding is not None):
            raise Conflict("Approval state must carry an exact action binding")
        with self.write():
            self._active_update(
                worktree, attempt, "status=?,binding=?",
                (status, json.dumps(binding) if binding is not None else None),
            )
            self.event(worktree, status, attempt.task_id)

    def transition(self, worktree, task_id, current, target):
        with self.write():
            if self.db.execute(
                "UPDATE tasks SET status=? WHERE worktree=? AND id=? AND status=?",
                (target, worktree, task_id, current),
            ).rowcount != 1:
                raise Conflict(f"Expected task state {current}")
            if current == "awaiting_review" and target in ("done", "queued"):
                if (self.db.execute("PRAGMA user_version").fetchone()[0]
                        and self.db.execute("SELECT 1 FROM runs WHERE worktree=?", (worktree,)).fetchone()):
                    self.event(worktree, "review_approved" if target == "done" else "review_rejected", task_id)
            self.event(worktree, target, task_id)

