"""Closure fixtures use only disposable local repositories and private state."""

import io
import json
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from orchestrator import archive, closure
from orchestrator.cli import main, parser
from orchestrator.handoff import Worktree, digest, git
from orchestrator.store import Store


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="archive local ")
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.root = self.home / "repo"
        self.root.mkdir()
        git(self.root, "init", "-q", "-b", "main")
        self.handoff = self.root / "SESSION-CONTEXT.md"
        (self.root / "readme").write_text("fixture")
        git(self.root, "add", "readme")
        self.commit()
        self.args = ["--project", str(self.root), "--home", str(self.home)]
        roster = self.cli("session", "start")
        self.enable = ["telemetry", "enable", "--confirm-clients-stopped"]
        self.run_id = self.cli(*self.enable)["session_id"]
        self.db = next(self.home.rglob("orchestrator.db"))
        w = Worktree.find(self.root)
        sha = git(self.root, "rev-parse", "HEAD")
        self.data = (f"- **Session ID:** `{self.run_id}`\n"
                     f"- **Repo Common ID:** `{digest(w.common.as_posix().lower().encode())[:12]}`\n"
                     f"- **Worktree:** `{self.root}`\n- **Branch / HEAD State:** `main` at `{sha}`\n"
                     "- **Status:** `done`\n## Active Session Roster\n" +
                     "".join(f"| `{role}` | `{actor}` | |\n" for role, actor in roster.items()) +
                     "\n## Notes\nPRIVATE résumé\n").encode()
        self.handoff.write_bytes(self.data)
        git(self.root, "add", "SESSION-CONTEXT.md")
        self.commit()
        self.remote = self.home / "upstream.git"
        git(self.home, "clone", "--bare", "-q", str(self.root), str(self.remote))
        git(self.root, "remote", "add", "fixture", str(self.remote))
        git(self.root, "fetch", "-q", "fixture")
        git(self.root, "branch", "--set-upstream-to=fixture/main")
        self.close = ["session", "close", "--no-pr", "--confirm-stopped"]

    def commit(self):
        git(self.root, "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
            "commit", "-qm", "fixture")

    def cli(self, *args, code=0):
        with redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()) as err:
            self.assertEqual(main(self.args + list(args)), code, out.getvalue() + err.getvalue())
        self.assertNotIn("PRIVATE", out.getvalue())
        return json.loads(out.getvalue()) if out.getvalue() else None

    def rows(self, sql):
        with closing(sqlite3.connect(self.db)) as db:
            return db.execute(sql).fetchall()

    def preview(self):
        return self.cli(*self.close)["confirm"]

    def test_dry_run_archive_and_reopen(self):
        def snapshot():
            return {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in self.home.rglob("*") if p.is_file()}
        before = snapshot()
        token = self.preview()
        self.assertEqual(before, snapshot())
        result = self.cli(*self.close, "--apply", "--confirm", token)
        self.assertEqual(result["status"], "archived")
        saved = next(self.home.rglob(digest(self.data) + ".md"))
        restored = self.home / "restored.md"
        restored.write_bytes(saved.read_bytes())
        self.assertEqual(restored.read_bytes(), self.data)
        self.assertEqual(self.handoff.read_bytes(), self.data)
        self.assertEqual(self.rows("SELECT result,hash FROM receipts"), [("archived", digest(self.data))])
        facts = self.cli("telemetry", "list")["events"]
        self.assertEqual([e["type"] for e in facts[-2:]], ["session.completed", "session.archived"])
        self.cli(*self.close, "--apply", "--confirm", token, code=2)
        self.cli("task", "add", "planner", "do not write", code=1)
        store = Store(self.db)
        with closing(store.db), self.assertRaisesRegex(sqlite3.IntegrityError, "reserved"):
            store.db.execute("UPDATE events SET worktree='other'")
        self.cli(*self.enable, code=1)
        new = self.cli(*self.enable, "--new-run")
        self.assertNotEqual(self.run_id, new["session_id"])
        self.assertEqual(self.cli("telemetry", "list")["events"][0]["session_id"], new["session_id"])
        self.assertEqual(self.rows("PRAGMA foreign_key_check"), [])

    def test_reconcile_and_fencing(self):
        token = self.preview()
        with patch("orchestrator.closure.append", side_effect=sqlite3.OperationalError):
            self.cli(*self.close, "--apply", "--confirm", token, code=4)
        self.assertEqual(self.rows("SELECT state FROM runs"), [("closing",)])
        self.assertEqual(self.rows("SELECT count(*) FROM facts"), [(1,)])
        self.assertEqual(self.rows("SELECT count(*) FROM receipts"), [(0,)])
        self.cli("task", "add", "planner", "blocked", code=1)
        self.cli(*self.close, code=2)
        recovery = self.cli(*self.close, "--reconcile")["confirm"]
        self.assertNotEqual(token, recovery)
        self.cli(*self.close, "--reconcile", "--apply", "--confirm", token, code=2)
        result = self.cli(*self.close, "--reconcile", "--apply", "--confirm", recovery)
        self.assertEqual(result["generation"], 3)

    def test_corrupt_copy(self):
        token = self.preview()
        with patch("orchestrator.closure.append", side_effect=OSError):
            self.cli(*self.close, "--apply", "--confirm", token, code=4)
        saved = next(self.home.rglob(digest(self.data) + ".md"))
        saved.write_bytes(b"broken")
        recovery = self.cli(*self.close, "--reconcile")["confirm"]
        self.cli(*self.close, "--reconcile", "--apply", "--confirm", recovery, code=2)
        self.assertEqual(saved.read_bytes(), b"broken")
        self.assertEqual(self.rows("SELECT count(*) FROM receipts"), [(0,)])

    def test_concurrent(self):
        token = self.preview()
        args = parser().parse_args(self.args + self.close + ["--apply", "--confirm", token])
        with ThreadPoolExecutor(2) as pool:
            outcomes = list(pool.map(closure.command, [args, args]))
        self.assertEqual([code for _, code in outcomes].count(0), 1, outcomes)
        self.assertEqual(self.rows("SELECT count(*) FROM receipts"), [(1,)])

    def test_blocked(self):
        self.cli("session", "close", code=3)
        self.cli(*self.close, "--apply", code=2)
        self.cli(*self.close, "--apply", "--confirm", "wrong", code=2)
        self.handoff.write_bytes(self.data + b"changed")
        self.cli(*self.close, code=2)
        self.handoff.write_bytes(self.data)
        self.cli("task", "add", "planner", "pending")
        self.cli(*self.close, code=2)
        self.assertEqual(self.rows("PRAGMA user_version"), [(1,)])

    def test_no_network(self):
        git(self.root, "remote", "set-url", "fixture", "https://example.invalid/fixture")
        self.cli(*self.close, code=3)

    def test_late_change(self):
        token = self.preview()
        original = archive.publish

        def change(folder, data):
            path = original(folder, data)
            self.handoff.write_bytes(data + b"changed")
            return path

        with patch("orchestrator.archive.publish", side_effect=change):
            self.cli(*self.close, "--apply", "--confirm", token, code=2)
        self.assertEqual(self.rows("SELECT state FROM runs"), [("closing",)])
        self.assertEqual(self.rows("SELECT count(*) FROM receipts"), [(0,)])

    def test_rescue_only(self):
        self.args[-1] = str(self.home / "empty-state")
        self.handoff.write_bytes(self.data + b"extra")
        before = self.db.read_bytes()
        preview = self.cli("session", "rescue")
        self.cli("session", "rescue", "--apply", "--confirm", "stale", code=2)
        result = self.cli("session", "rescue", "--apply", "--confirm", preview["confirm"])
        self.assertEqual(result["status"], "rescued_only")
        saved = next(self.home.rglob(result["sha256"] + ".md"))
        self.assertEqual(saved.read_bytes(), self.handoff.read_bytes())
        self.assertEqual(before, self.db.read_bytes())

    def test_unsafe_locations_and_hardlinks(self):
        from orchestrator.store import Conflict
        with self.assertRaises(Conflict):
            archive.outside(self.root / "nested")
        copy = self.home / "unsafe-copy"
        copy.hardlink_to(self.handoff)
        self.cli("session", "rescue", code=2)
        with self.assertRaises(Conflict):
            archive.read_single(copy)

    def test_alternate_home_and_stale_token(self):
        token = self.preview()
        task = str(self.cli("task", "add", "planner", "pending")["id"])
        self.cli(*self.close, "--apply", "--confirm", token, code=2)
        attempt = self.cli("task", "claim", task)
        self.cli("task", "complete", task, "--attempt", attempt["id"], "--fence", str(attempt["fence"]))
        self.cli("task", "complete", task, "--reviewed")
        self.cli(*self.close, "--apply", "--confirm", token, code=2)
        self.cli(*self.close, "--apply", "--confirm", self.preview())
        alternate = self.home / "alternate"
        self.args[-1] = str(alternate)
        self.cli("session", "start", code=1)
        self.assertFalse(alternate.exists())

    def test_crash_sidecar_recovery(self):
        import subprocess
        import sys

        token = self.preview()
        with patch("orchestrator.closure.append", side_effect=OSError):
            self.cli(*self.close, "--apply", "--confirm", token, code=4)
        subprocess.run([sys.executable, "-B", "-c",
                        "import sqlite3,os,sys; db=sqlite3.connect(sys.argv[1]); "
                        "db.execute('PRAGMA user_version=2'); os._exit(0)", str(self.db)], check=True)
        self.assertTrue(Path(str(self.db) + "-wal").exists())
        args = self.close + ["--reconcile"]
        recovery = self.cli(*args)
        self.assertEqual(recovery["status"], "runtime_recovery_preview")
        result = self.cli(*args, "--apply", "--confirm", recovery["confirm"])
        self.assertEqual(result["status"], "runtime_reopened")
        next_preview = self.cli(*args)
        self.assertEqual(next_preview["status"], "preview")
        self.assertNotEqual(next_preview["confirm"], recovery["confirm"])
        self.assertEqual(self.rows("SELECT state FROM runs"), [("closing",)])

    def test_sidecar_swap_under_lock(self):
        from contextlib import contextmanager
        from types import SimpleNamespace
        from orchestrator.store import Conflict

        worktree = Worktree.find(self.root)
        sidecar = Path(str(self.db) + "-shm")
        sidecar.write_bytes(b"fixture")
        args = SimpleNamespace(project=self.root, home=self.home, apply=False, confirm_stopped=True)
        args.confirm = closure.recover_runtime(worktree, self.db, args)[0]["confirm"]
        args.apply = True

        @contextmanager
        def swap(_):
            sidecar.write_bytes(b"changed under lock")
            yield

        with patch("orchestrator.closure.locked", swap), patch("sqlite3.connect") as connect:
            with self.assertRaisesRegex(Conflict, "runtime_changed"):
                closure.recover_runtime(worktree, self.db, args)
            connect.assert_not_called()
