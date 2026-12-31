"""Exercise session inspect against disposable offline Git and SQLite fixtures."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from orchestrator.cli import main
from orchestrator.handoff import Worktree, git
from orchestrator.lifecycle import inspect_session
from orchestrator.models import ROLES
from orchestrator.store import Store


class InspectionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="sessão local ")
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.home = self.base / "state"
        self.root = self.base / "repo"
        self.root.mkdir()
        git(self.root, "init", "-q", "-b", "main")

    def commit(self):
        (self.root / "tracked").write_text("fixture")
        git(self.root, "add", "tracked")
        git(self.root, "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
            "commit", "-qm", "fixture")

    def snapshot(self):
        return {p: (p.stat().st_mtime_ns, p.read_bytes())
                for p in self.base.rglob("*") if p.is_file()}

    def inspect(self):
        before = self.snapshot()
        with patch("orchestrator.cli.Store", side_effect=AssertionError), redirect_stdout(io.StringIO()) as out:
            code = main(["--project", str(self.root), "--home", str(self.home), "session", "inspect"])
        self.assertEqual(before, self.snapshot())
        self.assertEqual(code, 3, out.getvalue())
        self.assertNotIn(str(self.base.name), out.getvalue())
        self.assertNotIn("PRIVATE", out.getvalue())
        report = json.loads(out.getvalue())
        self.assertEqual(report["next_action"], "keep_worktree")
        self.assertIn("remote_unverified", report["reasons"])
        return report

    def test_unborn_no_store(self):
        self.assertIn("unborn", self.inspect()["reasons"])
        self.assertFalse(self.home.exists())

    def test_dirty_and_ignored_counts(self):
        self.commit()
        (self.root / "tracked").write_text("staged")
        git(self.root, "add", "tracked")
        (self.root / "tracked").write_text("also unstaged")
        (self.root / ".gitignore").write_text("PRIVATE.tmp\n")
        (self.root / "PRIVATE.tmp").touch()
        self.assertEqual(self.inspect()["changes"],
                         dict(staged=1, unstaged=1, conflicts=0, untracked=1, ignored=1))

    def test_cached_upstream(self):
        self.commit()
        git(self.root, "branch", "base")
        git(self.root, "branch", "--set-upstream-to=base")
        git(self.root, "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
            "commit", "--allow-empty", "-qm", "ahead")
        report = self.inspect()
        self.assertEqual((report["ahead"], report["behind"]), (1, 0))

    def test_linked_detached(self):
        self.commit()
        linked = self.base / "outra árvore"
        git(self.root, "worktree", "add", "-q", "--detach", str(linked))
        self.root = linked
        report = self.inspect()
        self.assertFalse(report["primary"])
        self.assertIn("detached", report["reasons"])

    def test_hidden_flags_and_operation(self):
        self.commit()
        git(self.root, "update-index", "--assume-unchanged", "tracked")
        (self.root / ".git" / "BISECT_START").touch()
        reasons = self.inspect()["reasons"]
        self.assertIn("hidden_index_flags", reasons)
        self.assertIn("git_operation", reasons)

    def test_filter_and_monitor(self):
        self.commit()
        (self.root / ".gitattributes").write_text("tracked filter=PRIVATE\n")
        self.assertIn("filtered_files", self.inspect()["reasons"])
        git(self.root, "config", "core.fsmonitor", "false")
        self.assertIn("index_extensions_unverified", self.inspect()["reasons"])

    def test_wal_and_checkpointed_tasks(self):
        self.commit()
        repo = self.inspect()["repository"]
        path = self.home / ".e-ai-accelerator" / "runtime" / repo / "orchestrator.db"
        key = Worktree.find(self.root).key
        store = Store(path)
        try:
            store.add(key, "planner", "PRIVATE")
            store.db.execute("INSERT INTO sessions VALUES (?,?)",
                             (key, json.dumps(dict.fromkeys(ROLES, "codex"))))
            self.assertIn("runtime_unavailable", self.inspect()["reasons"])
        finally:
            store.db.close()
        self.assertIn("unfinished_tasks", self.inspect()["reasons"])

    def test_invalid_project_redacted(self):
        report, code = inspect_session(self.base / "PRIVATE", self.home)
        self.assertEqual(code, 4)
        self.assertNotIn("PRIVATE", str(report))

    def test_legacy_cli_and_handoff(self):
        from scripts.init_project import _git_metadata
        from orchestrator.handoff import digest

        self.commit()
        args = ["--project", str(self.root), "--home", str(self.home)]
        common, branch = _git_metadata(self.root)
        sha = git(self.root, "rev-parse", "HEAD")
        path = self.root / "SESSION-CONTEXT.md"
        path.write_bytes(b"old")
        source = self.base / "proposal"
        source.write_text(
            f"- **Session ID:** `test`\n- **Repo Common ID:** `{common}`\n"
            f"- **Worktree:** `{self.root}`\n- **Branch / HEAD State:** `{branch}` at `{sha[:7]}`\n"
            "- **Status:** `done`\n## Active Session Roster\n" +
            "".join(f"| `{role}` | `{actor}` | |\n"
                    for role, actor in zip(ROLES, ("agy", "agy", "codex", "codex", "agy", "human"))),
            encoding="utf-8")
        with redirect_stdout(io.StringIO()):
            self.assertEqual(main(args + ["session", "start"]), 0)
            self.assertEqual(main(args + ["handoff", "sync", str(source),
                                          "--expected-hash", digest(b"old")]), 0)
        expected = {"remote_unverified", "participants_unverified", "no_upstream", "local_changes"}
        canonical = digest(Worktree.find(self.root).common.as_posix().lower().encode())[:12]
        if common != canonical:
            self.assertEqual(set(self.inspect()["reasons"]), expected | {"legacy_common_encoding"})
            path.write_text(source.read_text(encoding="utf-8").replace(common, canonical),
                            encoding="utf-8")
        self.assertEqual(set(self.inspect()["reasons"]), expected)
        for suffix in ("", f" at `{sha[:3]}`", f"\nOther `x` at `{sha}`"):
            path.write_text(source.read_text(encoding="utf-8").replace(f" at `{sha[:7]}`", suffix),
                            encoding="utf-8")
            self.assertIn("handoff_revision", self.inspect()["reasons"])
        db = next(self.home.rglob("orchestrator.db"))
        store = Store(db)
        try:
            store.db.execute("INSERT INTO handoff_sync(worktree,sync_id,head,old_hash,new_hash,payload) "
                             "VALUES(?,?,?,?,?,?)", (Worktree.find(self.root).key, "x", branch,
                                                     "a", "b", b"PRIVATE"))
        finally:
            store.db.close()
        self.assertIn("unresolved_sync", self.inspect()["reasons"])
        store = Store(db)
        store.db.execute("PRAGMA user_version=99")
        store.db.close()
        self.assertIn("unknown_schema", self.inspect()["reasons"])

    def test_git_environment(self):
        import os
        import subprocess

        self.commit()
        with patch("subprocess.run", wraps=subprocess.run) as run:
            self.inspect()
            self.assertGreater(len(run.call_args_list), 5)
            for call in run.call_args_list:
                env = call.kwargs["env"]
                self.assertEqual([env[k] for k in ("GIT_OPTIONAL_LOCKS", "GIT_NO_LAZY_FETCH",
                                                   "GIT_ALLOW_PROTOCOL", "GIT_TERMINAL_PROMPT")],
                                 ["0", "1", "", "0"])
        with patch.dict(os.environ, GIT_DIR="PRIVATE"), patch("subprocess.run") as run:
            self.assertEqual(inspect_session(self.root, self.home)[1], 4)
            run.assert_not_called()
