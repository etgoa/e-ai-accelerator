"""Regression checks for task fencing, recovery, and app-server attribution."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import patch

from orchestrator.adapters.base import RpcError
from orchestrator.adapters.codex import canonical, mcp_inventory, verify_events
from orchestrator.adapters.human import approve, bind, fulfill
from orchestrator.cli import run
from orchestrator.handoff import Worktree, digest, git, locked, publish, reconcile, replace
from orchestrator.router import dispatch
from orchestrator.store import Conflict, Store


class StoreTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="orchestrator test ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        repo = self.root / "repo"
        repo.mkdir()
        git(repo, "init", "-q")
        self.worktree = Worktree.find(repo)
        self.assertTrue(self.worktree.head.startswith("unborn:"))
        self.path = repo / "SESSION-CONTEXT.md"
        self.path.write_bytes(b"old")
        self.store = Store(self.root / "store.db")
        self.addCleanup(self.store.db.close)

    def test_claim_is_exclusive_and_late_result_is_rejected(self):
        key = self.worktree.key
        task = self.store.add(key, "implementer", "fixture")
        other = Store(self.root / "store.db")
        self.addCleanup(other.db.close)
        old = self.store.claim(key, task, duration=-1)
        with self.assertRaises(Conflict):
            other.claim(key, task)
        with self.assertRaises(Conflict):
            self.store.finish(key, old, "awaiting_review")
        self.store.db.execute("UPDATE tasks SET status='queued' WHERE id=?", (task,))
        new = other.claim(key, task)
        self.assertGreater(new.fence, old.fence)
        with self.assertRaises(Conflict):
            self.store.heartbeat(key, old)
        other.finish(key, new, "awaiting_review")

    def test_headless_dispatch_stays_in_assist_after_fixture_evidence(self):
        key = self.worktree.key
        self.store.db.execute("INSERT INTO sessions VALUES (?,?)", (key, "{}"))
        task = self.store.add(key, "implementer", "fixture")
        self.assertEqual(dispatch(self.store, self.worktree, task, "exec")["mode"], "assist")
        self.assertEqual(self.store.task(key, task)["status"], "queued")

    def stage(self):
        self.store.db.execute(
            "INSERT INTO handoff_sync (worktree,sync_id,head,old_hash,new_hash,payload) "
            "VALUES(?,?,?,?,?,?)",
            (self.worktree.key, "sync", self.worktree.head, digest(b"old"), digest(b"new"), b"new"),
        )

    def test_publish_checks_original_revision(self):
        with self.assertRaises(Conflict):
            publish(self.store, self.worktree, b"new", digest(b"different"))
        self.assertEqual(publish(self.store, self.worktree, b"new", digest(b"old")), "published")
        self.assertEqual(self.path.read_bytes(), b"new")

    def test_expired_origin_is_not_required_to_recover(self):
        self.stage()
        self.assertEqual(reconcile(self.store, self.worktree), "published")
        self.assertEqual(self.path.read_bytes(), b"new")
        self.stage()
        self.assertEqual(reconcile(self.store, self.worktree), "already_published")
        self.assertEqual(reconcile(self.store, self.worktree), "clean")

    def test_recovery_preserves_external_edit(self):
        self.stage()
        self.path.write_bytes(b"manual")
        self.assertEqual(reconcile(self.store, self.worktree), "conflict")
        self.assertEqual(self.path.read_bytes(), b"manual")

    def test_recovery_refuses_while_publisher_holds_lock(self):
        self.stage()
        with locked(self.worktree):
            with self.assertRaisesRegex(Conflict, "worktree_busy"):
                reconcile(self.store, self.worktree)
        self.assertEqual(reconcile(self.store, self.worktree), "published")
        self.assertTrue((self.worktree.private / "e-ai-handoff.lock").is_file())
        self.assertEqual(git(self.worktree.root, "status", "--porcelain"), "?? SESSION-CONTEXT.md")

    def test_replace_retries_windows_access_denied_and_sharing_violation(self):
        real_replace = os.replace
        for winerror in (5, 32):
            with self.subTest(winerror=winerror):
                self.path.write_bytes(b"old")
                failure = OSError("fixture sharing violation")
                failure.winerror = winerror
                attempts = []

                def try_replace(source, destination):
                    attempts.append(source)
                    if len(attempts) == 1:
                        raise failure
                    real_replace(source, destination)

                with patch("orchestrator.handoff.os.replace", side_effect=try_replace), patch(
                    "orchestrator.handoff.time.sleep"
                ) as sleep:
                    replace(self.path, b"new", digest(b"old"))
                sleep.assert_called_once()
                self.assertEqual(len(attempts), 2)
                self.assertEqual(self.path.read_bytes(), b"new")
                self.assertFalse(attempts[0].exists())

    def test_reconcile_conflicts_after_branch_switch(self):
        self.stage()
        git(self.worktree.root, "symbolic-ref", "HEAD", "refs/heads/other")
        switched = Worktree.find(self.worktree.root)
        self.assertEqual(switched.key, self.worktree.key)
        self.assertEqual(reconcile(self.store, switched), "conflict")
        self.assertEqual(self.path.read_bytes(), b"old")

    def test_retry_assist_uses_fractional_expiry(self):
        key = self.worktree.key
        task = self.store.add(key, "implementer", "fixture")
        self.store.claim(key, task)
        self.store.db.execute("UPDATE tasks SET expires=? WHERE id=?", (100.25, task))
        args = Namespace(group="task", action="retry-assist", id=task)
        with patch("orchestrator.cli.time.time", return_value=100.24), self.assertRaises(Conflict):
            run(args, self.store, self.worktree)
        with patch("orchestrator.cli.time.time", return_value=100.26):
            self.assertEqual(run(args, self.store, self.worktree), {"status": "queued"})

    def test_cli_end_to_end_validates_fence_and_completes_review(self):
        fixture = ["--project", str(self.worktree.root), "--home", str(self.root)]

        def cli(*args, code=0):
            result = subprocess.run(
                [sys.executable, "-m", "orchestrator", *fixture, *args],
                cwd=Path(__file__).resolve().parents[1],
                capture_output=True, text=True, encoding="utf-8", timeout=15,
            )
            self.assertEqual(result.returncode, code, result.stderr)
            return json.loads(result.stdout) if code == 0 else result.stderr

        self.assertEqual(cli("session", "start")["reviewer"], "agy")
        task = str(cli("task", "add", "implementer", "synthetic review task")["id"])
        self.assertEqual(cli("task", "dispatch", task, "--mode", "exec")["mode"], "assist")
        claim = cli("task", "claim", task)
        self.assertIn("--attempt and --fence", cli("task", "complete", task, code=2))
        self.assertIn("--attempt and --fence", cli(
            "task", "complete", task, "--attempt", claim["id"], code=2
        ))
        self.assertEqual(cli("task", "complete", task, "--attempt", claim["id"],
                             "--fence", str(claim["fence"]))["status"], "awaiting_review")
        self.assertEqual(cli("task", "complete", task, "--reviewed")["status"], "done")
        self.assertEqual(cli("task", "list")[0]["status"], "done")

    def test_linked_worktree_has_separate_owner_and_shared_repo_identity(self):
        git(self.worktree.root, "add", "SESSION-CONTEXT.md")
        git(self.worktree.root, "-c", "user.name=Fixture", "-c",
            "user.email=fixture@example.invalid", "-c", "commit.gpgsign=false",
            "commit", "-qm", "fixture")
        linked = self.root / "linked tree"
        git(self.worktree.root, "worktree", "add", "-q", "--detach", str(linked))
        linked_tree = Worktree.find(linked)
        self.assertEqual(linked_tree.common, self.worktree.common)
        self.assertNotEqual(linked_tree.key, self.worktree.key)
        self.assertTrue(linked_tree.head.startswith("detached:"))
        self.assertEqual(publish(self.store, linked_tree, b"linked", digest(b"old")), "published")
        self.assertEqual(self.path.read_bytes(), b"old")
        self.assertEqual((linked / self.path.name).read_bytes(), b"linked")

    def test_approval_is_bound_and_single_use(self):
        key = self.worktree.key
        task = self.store.add(key, "implementer", "fixture")
        attempt = self.store.claim(key, task)
        binding = bind("external-git-ref", "refs/heads/main", "abc", human_only=True)
        self.store.finish(key, attempt, "awaiting_human", binding)
        with self.assertRaises(Conflict):
            approve(self.store, key, task, attempt.id, "wrong")
        approve(self.store, key, task, attempt.id, binding["hash"])
        with self.assertRaises(Conflict):
            fulfill(self.store, key, task, binding["hash"], verify=lambda _: True, execute=lambda _: True)
        self.assertEqual(fulfill(self.store, key, task, binding["hash"],
                                 verify=lambda value: value == binding), "done")
        with self.assertRaises(Conflict):
            fulfill(self.store, key, task, binding["hash"], verify=lambda _: True)


class WireTests(unittest.TestCase):
    def test_inventory_paginates_on_same_thread(self):
        class Server:
            calls = []

            def request(self, method, params):
                self.calls.append((method, params))
                if "cursor" not in params:
                    return {"data": [], "nextCursor": "next"}
                return {"data": [{"name": "unexpected"}], "nextCursor": None}

        server = Server()
        self.assertEqual(mcp_inventory(server, "thread"), [{"name": "unexpected"}])
        self.assertEqual(server.calls, [
            ("mcpServerStatus/list", {"threadId": "thread"}),
            ("mcpServerStatus/list", {"threadId": "thread", "cursor": "next"}),
        ])

    def events(self, substitutions=None):
        source = str(Path("profile space/hooks.json").resolve())
        handlers = {"sessionStart": (canonical(source), 1), "preToolUse": (canonical(source), 0)}

        def event(method, payload):
            return {"method": method, "params": {"threadId": "t", "turnId": "u", **payload}}

        events = [event("hook/completed", {"run": {
            "id": "startup", "eventName": "sessionStart", "sourcePath": source,
            "displayOrder": 1, "status": "completed",
        }})]
        for call in ("first", "second"):
            events.append(event("rawResponseItem/completed", {"item": {
                "type": "function_call", "name": "exec_command", "call_id": call,
            }}))
        for call in ("second", "first"):
            events.append(event("hook/completed", {"run": {
                "id": f"pre-tool-use:0:{source}:{call}",
                "eventName": "preToolUse", "sourcePath": source, "displayOrder": 0,
                "status": "blocked" if call == "second" else "completed",
                "entries": [{"kind": "feedback", "text":
                             "[E-AI-APPROVAL-REQUIRED rule=fixture category=probe dest=fixture hash="
                             + "a" * 64 + "]"}],
            }}))
        if substitutions:
            events[-1]["params"]["run"].update(substitutions)
        return events, handlers

    def test_live_wire_shape_accepts_reversed_completion(self):
        events, handlers = self.events()
        self.assertEqual(verify_events(events, "t", "u", handlers), ({"first", "second"}, {"second"}))

    def test_equal_count_wrong_call_and_wrong_handler_rejected(self):
        for substitution in ({"id": "fixture:other"}, {"displayOrder": 5}):
            with self.subTest(substitution=substitution):
                events, handlers = self.events(substitution)
                with self.assertRaises(RpcError):
                    verify_events(events, "t", "u", handlers)

    def test_failed_startup_overrides_other_positive_evidence(self):
        events, handlers = self.events()
        events[0]["params"]["run"]["status"] = "blocked"
        with self.assertRaises(RpcError):
            verify_events(events, "t", "u", handlers)

    def test_adapter_rejects_incomplete_handlers_and_short_marker(self):
        events, handlers = self.events()
        with self.assertRaisesRegex(RpcError, "Missing required"):
            verify_events(events, "t", "u", {"sessionStart": handlers["sessionStart"]})
        events[-2]["params"]["run"]["entries"][0]["text"] = (
            "[E-AI-APPROVAL-REQUIRED rule=fixture category=probe dest=fixture hash="
            + "a" * 16 + "]"
        )
        with self.assertRaisesRegex(RpcError, "invalid approval marker"):
            verify_events(events, "t", "u", handlers)

