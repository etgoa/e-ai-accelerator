"""Offline telemetry and migration tests. All runtimes are disposable."""

import io
import json
import sqlite3
import tempfile
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from orchestrator.cli import main
from orchestrator.handoff import Worktree, git
from orchestrator.store import Conflict, Store
from orchestrator.telemetry import SCHEMA, validate
from orchestrator.telemetry_db import guards


class TelemetryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="local telemetry ")
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.root = self.base / "repo"
        self.root.mkdir()
        git(self.root, "init", "-q")
        self.key = Worktree.find(self.root).key
        self.args = ["--project", str(self.root), "--home", temp.name]
        self.cli("session", "start")
        self.path = next(self.base.rglob("orchestrator.db"))

    def cli(self, *args, code=0):
        with redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()) as err:
            self.assertEqual(main(self.args + list(args)), code, err.getvalue())
        return json.loads(out.getvalue()) if out.getvalue() else None

    def enable(self, code=0):
        return self.cli("telemetry", "enable", "--confirm-clients-stopped", "--issue", "12", code=code)

    def facts(self):
        return self.cli("telemetry", "list")["events"]

    def test_opt_in_and_snapshot(self):
        self.cli("task", "add", "planner", "PRIVATE")
        self.cli("telemetry", "list", code=1)
        first = self.enable()
        self.assertEqual(first, self.enable())
        facts = self.facts()
        self.assertEqual(len(facts), 1)
        self.assertEqual(facts[0]["session_id"], first["session_id"])
        self.assertEqual(facts[0]["issue_id"], 12)
        self.assertEqual(facts[0]["type"], "session.started")
        snapshot = next(self.path.parent.glob("pre-telemetry-*.db"))
        with closing(sqlite3.connect(snapshot)) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT prompt FROM tasks").fetchone()[0], "PRIVATE")
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        self.assertNotIn("unknown_schema", self.cli("session", "inspect", code=3)["reasons"])

    def test_guard_and_reversal_in_copy(self):
        self.enable()
        copy = self.base / "copy.db"
        with closing(sqlite3.connect(self.path)) as old, closing(sqlite3.connect(copy)) as isolated:
            old.backup(isolated)
            self.assertEqual(len(old.execute("SELECT name FROM sqlite_master WHERE type='trigger'").fetchall()), 12)
            for sql in ("DELETE FROM sessions", "UPDATE sessions SET roster='{}'",
                        "INSERT INTO sessions VALUES('x','{}')", "REPLACE INTO sessions VALUES('x','{}')",
                        "INSERT INTO sessions VALUES('x','{}') ON CONFLICT DO UPDATE SET roster='{}'"):
                with self.assertRaisesRegex(sqlite3.Error, "collation"):
                    old.execute(sql)
            with isolated:
                isolated.execute("BEGIN IMMEDIATE")
                for name in guards():
                    isolated.execute("DROP TRIGGER " + name)
                isolated.execute("PRAGMA user_version=0")
            isolated.execute("INSERT INTO sessions VALUES('x','{}')")
        self.assertEqual(len(self.facts()), 1)

    def test_migration_failure(self):
        with patch("orchestrator.telemetry.append", side_effect=sqlite3.OperationalError):
            self.enable(code=1)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertFalse(db.execute("SELECT name FROM sqlite_master WHERE name='runs'").fetchall())
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 0)
        self.enable()

    def test_refuse_active_and_unknown(self):
        task = self.cli("task", "add", "planner", "PRIVATE")
        self.cli("task", "claim", str(task["id"]))
        self.enable(code=1)
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("PRAGMA user_version=44")
        self.enable(code=1)

    def test_review_and_redaction(self):
        self.enable()
        with closing(Store(self.path).db) as db:
            self.assertEqual(db.execute("PRAGMA trusted_schema").fetchone()[0], 0)
        task = str(self.cli("task", "add", "implementer", "PRIVATE")["id"])
        for verdict in ("reject", "complete"):
            attempt = self.cli("task", "claim", task)
            self.cli("task", "complete", task, "--attempt", attempt["id"], "--fence", str(attempt["fence"]))
            self.cli("task", verdict, task, *(["--reviewed"] if verdict == "complete" else []))
            if verdict == "reject":
                self.assertEqual(self.facts()[-1]["status"], "changes_requested")
        facts = self.facts()
        self.assertEqual([e["review_verdict"] for e in facts if e["type"] == "review.completed"],
                         ["changes_requested", "approved"])
        self.assertEqual(facts[-1]["type"], "task.completed")
        self.assertNotIn("PRIVATE", str(facts))
        self.assertNotIn(self.base.name, str(facts))

    def test_replay_and_expiry(self):
        self.enable()
        task = str(self.cli("task", "add", "implementer", "PRIVATE")["id"])
        a = self.cli("task", "claim", task)
        args = ["telemetry", "progress", task, "--actor", "codex", "--attempt", a["id"],
                "--fence", str(a["fence"]), "--key", str(uuid.uuid4()), "--tests", "5", "0", "0"]
        first = self.cli(*args)
        self.assertEqual(first, self.cli(*args))
        self.cli(*args[:-1], "-1", code=1)
        self.assertEqual(self.cli("telemetry", "list")["quarantine_count"], 0)
        self.cli(*args[:-1], "1", code=1)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM quarantine").fetchone()[0], 1)
        with patch("orchestrator.telemetry.time.time", return_value=10**10):
            self.cli(*args, code=1)
        self.assertEqual(len(self.facts()), 3)

    def test_concurrent_order(self):
        self.enable()

        from argparse import Namespace
        from orchestrator.telemetry import command

        task = self.cli("task", "add", "planner", "PRIVATE")["id"]
        a = self.cli("task", "claim", str(task))
        worktree = Worktree.find(self.root)

        def progress(_):
            args = Namespace(action="progress", id=task, actor="agy", key=str(uuid.uuid4()),
                             tests=None, attempt=a["id"], fence=a["fence"])
            store = Store(self.path)
            with closing(store.db):
                return command(args, store, worktree)["event_id"]

        with ThreadPoolExecutor(max_workers=3) as pool:
            self.assertEqual(len(set(pool.map(progress, range(9)))), 9)
        self.assertEqual([e["seq"] for e in self.facts()], list(range(1, 12)))

    def test_disk_failure_rolls_back_task(self):
        self.enable()
        task = self.cli("task", "add", "planner", "PRIVATE")["id"]
        with patch("orchestrator.telemetry.append", side_effect=sqlite3.OperationalError("disk full")):
            self.cli("task", "claim", str(task), code=1)
        self.assertEqual(self.cli("task", "list")[0]["status"], "queued")
        self.assertEqual(len(self.facts()), 1)

    def test_schema_quarantine(self):
        self.enable()
        schema = Path(__file__).resolve().parents[1] / "docs/contracts/session-event-v1.schema.json"
        self.assertEqual(SCHEMA, json.loads(schema.read_text()))
        event = self.facts()[0]
        for invalid in (dict(prompt="PRIVATE"), dict(schema_version=True), dict(status="done"),
                        dict(test_summary={"passed": -1}), dict(repository="PRIVATE")):
            with self.assertRaises(ValueError):
                validate({**event, **invalid})
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE facts SET json=?", (json.dumps({**event, "schema_version": 2}),))
        self.assertEqual(self.facts(), [])

    def test_approval_is_observation(self):
        self.enable()
        store = Store(self.path)
        with closing(store.db):
            task = store.add(self.key, "planner", "PRIVATE")
            a = store.claim(self.key, task)
            store.finish(self.key, a, "awaiting_human", {"action": "PRIVATE"})
            self.assertEqual(store.task(self.key, task)["status"], "awaiting_human")
        self.assertEqual(self.facts()[-1]["type"], "human.approval_required")
        self.assertNotIn("PRIVATE", str(self.facts()))

    def test_two_worktrees_and_legacy_history(self):
        git(self.root, "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
            "commit", "--allow-empty", "-qm", "fixture")
        linked = self.base / "linked"
        git(self.root, "worktree", "add", "-q", "--detach", str(linked))
        first = self.enable()
        original = self.facts()
        self.args[1] = str(linked)
        self.cli("session", "start")
        self.cli("telemetry", "list", code=1)
        legacy = str(self.cli("task", "add", "planner", "PRIVATE")["id"])
        attempt = self.cli("task", "claim", legacy)
        self.cli("task", "complete", legacy, "--attempt", attempt["id"], "--fence", str(attempt["fence"]))
        self.cli("task", "complete", legacy, "--reviewed")
        self.assertNotIn("review_approved", [e["event"] for e in self.cli("events")])
        second = self.enable()
        self.assertNotEqual(first, second)
        self.assertEqual(original[0]["repository"], self.facts()[0]["repository"])
        self.assertEqual(self.facts()[0]["commit_sha"], git(linked, "rev-parse", "HEAD"))
        self.cli("task", "claim", str(self.cli("task", "add", "planner", "PRIVATE")["id"]))
        self.assertEqual(len(self.facts()), 2)
        self.args[1] = str(self.root)
        self.assertEqual(self.facts(), original)

    def test_invalid_actor_and_stale_attempt(self):
        self.enable()
        task = str(self.cli("task", "add", "implementer", "PRIVATE")["id"])
        a = self.cli("task", "claim", task)
        args = ["telemetry", "progress", task, "--attempt", a["id"],
                "--key", str(uuid.uuid4()), "--actor"]
        self.cli(*args, "agy", "--fence", str(a["fence"]), code=1)
        self.cli(*args, "codex", "--fence", "99", code=1)
        self.cli("session", "reassign", "implementer", "agy", code=1)
        self.assertEqual(len(self.facts()), 2)

    def test_heartbeat_and_block(self):
        self.enable()
        store = Store(self.path)
        with closing(store.db):
            task = store.add(self.key, "planner", "PRIVATE")
            a = store.claim(self.key, task)
            store.heartbeat(self.key, a)
            store.finish(self.key, a, "blocked")
            self.assertIsNotNone(store.db.execute("SELECT stopped_at FROM participants").fetchone()[0])
            with self.assertRaises(Conflict):
                store.heartbeat(self.key, a)
        last = self.facts()[-1]
        self.assertEqual(last["type"], "session.blocked")
        self.assertEqual(last["blockers"], ["task_blocked"])
        self.assertEqual(last["next_action"], "investigate")

    def test_quarantine_deduplicated(self):
        self.enable()
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE facts SET json='PRIVATE'")
        for _ in range(2):
            self.assertEqual(self.cli("telemetry", "list"), {"events": [], "quarantine_count": 1})

    def test_guard_integrity(self):
        self.enable()
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("DROP TRIGGER telemetry_tasks_UPDATE")
        self.cli("task", "add", "planner", "PRIVATE", code=1)

    def test_roster_snapshot_and_pending_sync(self):
        self.enable()
        self.cli("session", "reassign", "planner", "codex")
        with closing(sqlite3.connect(self.path)) as db:
            before, current = db.execute("SELECT initial_roster,roster FROM runs").fetchone()
        self.assertEqual(json.loads(before)["planner"], "agy")
        self.assertEqual(json.loads(current), self.cli("session", "show"))
        self.assertEqual(len(self.facts()), 1)
        store = Store(self.path)
        with closing(store.db), store.write():
            store.db.execute("INSERT INTO handoff_sync(worktree,sync_id,head,old_hash,new_hash,payload) "
                             "VALUES(?,?,?,?,?,?)", (self.key, "x", "main", "a", "b", b"PRIVATE"))
        self.cli("session", "reassign", "planner", "agy", code=1)
        self.assertEqual(self.cli("session", "show")["planner"], "codex")

    def test_failed_backup(self):
        from orchestrator.telemetry_db import backup
        with patch("orchestrator.telemetry_db.sqlite3.connect", side_effect=sqlite3.OperationalError):
            with self.assertRaises(sqlite3.OperationalError):
                backup(self.path)
        self.assertFalse(list(self.path.parent.glob("pre-telemetry-*.db")))
        self.assertTrue(self.path.exists())
