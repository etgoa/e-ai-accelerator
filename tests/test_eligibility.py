"""Eligibility evidence only. No test dispatches a worktree removal command."""

import io
import json
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from orchestrator import eligibility
from orchestrator.cli import main, parser
from orchestrator.handoff import Worktree, digest, git


class EligibilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory(prefix="worktree eligibility ")
        cls.addClassCleanup(temp.cleanup)
        cls.home = Path(temp.name).resolve()
        cls.primary = cls.home / "primary"
        cls.other = cls.home / "temporary"
        cls.primary.mkdir()
        git(cls.primary, "init", "-q", "-b", "start")
        (cls.primary / ".gitignore").write_text("*.ignored\n")
        git(cls.primary, "add", ".gitignore")
        author = ["-c", "user.name=Fixture", "-c", "user.email=test@example.invalid"]
        git(cls.primary, *author, "commit", "-qm", "fixture")
        git(cls.primary, "worktree", "add", "-qb", "topic", str(cls.other))
        cls.primary_args = ["--project", str(cls.primary), "--home", str(cls.home)]
        cls.target_args = ["--project", str(cls.other), "--home", str(cls.home)]
        cls.check = ["--target", str(cls.other), "--base", "main"]
        roster = cls.call(cls.target_args + ["session", "start"])
        session = cls.call(cls.target_args + ["telemetry", "enable", "--confirm-clients-stopped"])
        cls.run_id = session["session_id"]
        registration = cls.call(cls.primary_args + ["worktree", "identity"] + cls.check)
        cls.registration = registration["registration"]
        cls.options = cls.primary_args + ["worktree", "eligibility"] + cls.check + [
            "--registration", cls.registration, "--confirm-stopped", "--no-pr"]
        other = Worktree.find(cls.other)
        cls.private = other.private
        sha = git(cls.other, "rev-parse", "HEAD")
        data = (f"- **Session ID:** `{cls.run_id}`\n"
                f"- **Repo Common ID:** `{digest(other.common.as_posix().lower().encode())[:12]}`\n"
                f"- **Worktree:** `{cls.other}`\n- **Branch / HEAD State:** `topic` at `{sha}`\n"
                "- **Status:** `done`\n## Active Session Roster\n" +
                "".join(f"| `{role}` | `{actor}` | |\n" for role, actor in roster.items())).encode()
        (cls.other / "SESSION-CONTEXT.md").write_bytes(data)
        git(cls.other, "add", "SESSION-CONTEXT.md")
        git(cls.other, *author, "commit", "-qm", "handoff")
        git(cls.primary, "switch", "-qc", "main", "topic")
        remote = cls.home / "fixture.git"
        git(cls.home, "clone", "--bare", "-q", str(cls.primary), str(remote))
        git(cls.primary, "remote", "add", "fixture", str(remote))
        git(cls.primary, "fetch", "-q", "fixture")
        for tree, branch in ((cls.primary, "main"), (cls.other, "topic")):
            git(tree, "branch", "--set-upstream-to=fixture/" + branch)
        close = cls.target_args + ["session", "close", "--no-pr", "--confirm-stopped"]
        token = cls.call(close)["confirm"]
        cls.call(close + ["--apply", "--confirm", token])
        cls.archive = next(cls.home.rglob(digest(data) + ".md"))
        cls.database = next(cls.home.rglob("orchestrator.db"))

    @staticmethod
    def call(args, code=0):
        with redirect_stdout(io.StringIO()) as output:
            status = main(args)
        if status != code:
            raise AssertionError((status, output.getvalue()))
        return json.loads(output.getvalue())

    def test_positive_and_recheck_are_read_only(self):
        def snapshot():
            return {p: (p.stat().st_mtime_ns, p.read_bytes())
                    for p in self.home.rglob("*") if p.is_file()}

        before = snapshot()
        with patch("orchestrator.cli.Store", side_effect=AssertionError), \
                patch("socket.socket", side_effect=AssertionError):
            report = self.call(self.options)
            self.assertEqual(report["status"], "eligible_for_human_review")
            self.assertFalse(report["authorized"])
            self.assertEqual(report["next_action"], "keep_worktree")
            self.assertEqual(report, self.call(self.options + ["--recheck", report["recheck"]]))
        self.assertEqual(before, snapshot())
        self.assertNotIn(str(self.home.name), str(report))

    def test_primary_unregistered_and_wrong_caller(self):
        for root, target in ((self.primary, self.primary), (self.primary, self.home),
                             (self.other, self.other)):
            args = ["--project", str(root), "worktree", "identity", "--target", str(target),
                    "--base", "main"]
            self.assertFalse(self.call(args, 2)["authorized"])
        self.call(self.primary_args + ["worktree", "identity"] + self.check, 2)

    def test_missing_attestations_and_registration(self):
        self.call(self.options[:-1], 3)
        self.call(self.options[:-2], 3)
        self.call(self.options[:-3] + ["stale"], 2)

    def test_ignored_untracked_and_dirty(self):
        for name in ("PRIVATE.ignored", "PRIVATE"):
            path = self.other / name
            path.write_text("PRIVATE")
            try:
                result = self.call(self.options, 2)
                self.assertNotIn("PRIVATE", str(result))
            finally:
                path.unlink()
        path = self.other / ".gitignore"
        original = path.read_bytes()
        try:
            path.write_bytes(original + b"uncommitted")
            self.call(self.options, 2)
        finally:
            path.write_bytes(original)

    def test_expired_recheck(self):
        report = self.call(self.options)
        with patch("orchestrator.eligibility.time.time", return_value=report["expires_utc_epoch"]):
            blocked = self.call(self.options + ["--recheck", report["recheck"]], 2)
        self.assertEqual(blocked["reasons"], ["expired_evidence"])

    def test_corrupt_archive(self):
        data = self.archive.read_bytes()
        try:
            self.archive.write_bytes(b"damaged")
            self.assertEqual(self.call(self.options, 2)["reasons"], ["archive_mismatch"])
        finally:
            self.archive.write_bytes(data)

    def test_path_reuse(self):
        real = eligibility.incarnation

        def reused(path):
            return (1, 2, 3) if path == self.private else real(path)

        with patch.object(eligibility, "incarnation", reused):
            self.assertEqual(self.call(self.options, 2)["reasons"], ["registration_changed"])

    def test_late_change(self):
        actual = eligibility.observe
        path = self.other / "late.ignored"

        def delayed(args):
            evidence = actual(args)
            path.touch()
            return evidence

        try:
            with patch.object(eligibility, "observe", delayed):
                self.assertEqual(self.call(self.options, 2)["reasons"], ["ignored_files"])
        finally:
            path.unlink(missing_ok=True)

    def test_live_participant(self):
        try:
            with closing(sqlite3.connect(self.database)) as db, db:
                db.execute("INSERT INTO participants VALUES(?, 'agy', 'active', 0, NULL)", (self.run_id,))
            self.assertEqual(self.call(self.options, 2)["reasons"], ["session_busy"])
        finally:
            with closing(sqlite3.connect(self.database)) as db, db:
                db.execute("UPDATE participants SET stopped_at=1 WHERE instance='active'")

    def test_no_apply_option(self):
        with self.assertRaises(SystemExit), patch("sys.stderr", io.StringIO()):
            parser().parse_args(self.options + ["--apply"])

    def test_base_must_contain_target(self):
        real = eligibility._git

        def divergent(root, *args, **kwargs):
            if args[0] == "merge-base":
                import subprocess
                raise subprocess.CalledProcessError(1, ["git", *args])
            return real(root, *args, **kwargs)

        with patch.object(eligibility, "_git", divergent):
            self.assertEqual(self.call(self.options, 2)["reasons"], ["not_integrated"])

    def test_runtime_busy_and_locked_target(self):
        with closing(sqlite3.connect(self.database)) as db:
            db.execute("SELECT 1 FROM runs").fetchone()
            self.assertEqual(self.call(self.options, 3)["reasons"], ["runtime_busy"])
        lock = self.private / "locked"
        with lock.open("xb") as stream:
            stream.write(b"temporary test lock")
        try:
            self.assertEqual(self.call(self.options, 2)["reasons"], ["restricted_worktree"])
        finally:
            lock.unlink()

    def test_missing_network_proof(self):
        from orchestrator.store import Conflict

        with patch.object(eligibility, "upstream", side_effect=Conflict("network_proof_unavailable")):
            self.assertFalse(self.call(self.options, 3)["authorized"])

    def test_submodule_metadata(self):
        modules = self.private / "modules"
        original = os.path.lexists
        with patch("os.path.lexists", side_effect=lambda p: p == modules or original(p)):
            self.assertEqual(self.call(self.options, 2)["reasons"], ["submodule_state"])

    def test_gitlink(self):
        real = eligibility._git

        def index(root, *args, **kwargs):
            if args[0] == "ls-files":
                return b"160000 " + b"a"*40 + b" 0\tfixture\0"
            return real(root, *args, **kwargs)

        with patch.object(eligibility, "_git", index):
            self.assertEqual(self.call(self.options, 2)["reasons"], ["submodule_state"])

    def test_tracking_required_and_relative_url_denied(self):
        import subprocess
        from orchestrator.store import Conflict

        primary = Worktree.find(self.primary)
        with patch.object(eligibility, "_read", side_effect=subprocess.CalledProcessError(1, ["git"])):
            with self.assertRaisesRegex(Conflict, "tracking_unavailable"):
                eligibility.tracking(primary)
        with patch.object(eligibility, "_read", side_effect=["fixture", "refs/heads/main", "../fixture.git"]):
            with self.assertRaisesRegex(Conflict, "network_proof_unavailable"):
                eligibility.tracking(primary)
