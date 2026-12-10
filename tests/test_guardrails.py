"""Unit tests for guardrails core, AGY/Codex adapters, metadata-only audit, and live attribution."""

from __future__ import annotations

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from guardrails.adapters import handle_agy_event, handle_codex_event  # noqa: E402
from guardrails.attribution import (  # noqa: E402
    canonical_path,
    parse_approval_marker,
    parse_pretooluse_tool_use_id,
    verify_live_turn_events,
)
from guardrails.core import (  # noqa: E402
    Decision,
    evaluate_command,
    evaluate_file_access,
    format_approval_marker,
    load_policy,
)


class GuardrailCoreAndAdaptersTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.audit_log = self.tmp_dir / "guardrails.jsonl"
        self.policy = load_policy()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_denies_all_origin_pushes_and_destructive_commands(self) -> None:
        for cmd in (
            "git push origin feat/my-branch",
            "git push origin main",
            "git push --force upstream main",
            "rm -rf /",
            "gh pr merge 42",
            "DROP DATABASE production;",
            "cat ~/.codex/auth.json",
        ):
            dec = evaluate_command(cmd, str(self.tmp_dir), self.policy)
            self.assertEqual(dec.action, "deny", f"Expected deny for: {cmd}")

    def test_requires_approval_commands_and_sanitizes_destination(self) -> None:
        for cmd in (
            "npm publish",
            "docker push myorg/app:latest",
            "alembic upgrade head",
            "terraform apply",
            "git push staging feat/test",
        ):
            dec = evaluate_command(cmd, str(self.tmp_dir), self.policy)
            self.assertEqual(dec.action, "requires_approval", f"Expected requires_approval for: {cmd}")

        # Destination containing user/credentials must be sanitized to generic git:remote
        secret_push = evaluate_command(
            "git push https://alice:tok_secret@github.com/org/repo.git feat/x",
            str(self.tmp_dir),
            self.policy,
        )
        self.assertEqual(secret_push.action, "requires_approval")
        self.assertEqual(secret_push.normalized_destination, "git:remote")
        marker = format_approval_marker(secret_push)
        self.assertNotIn("alice", marker)
        self.assertNotIn("tok_secret", marker)
        self.assertIsNotNone(
            re.search(r"hash=[a-f0-9]{64}\]$", marker),
            f"Expected full 64-char SHA-256 hash in marker: {marker}",
        )

    def test_format_approval_marker_rejects_truncated_or_unsafe_fields(self) -> None:
        with self.assertRaises(ValueError):
            format_approval_marker(
                Decision("requires_approval", "R1", "cat", "reason", "git:remote", "0123456789abcdef")
            )
        with self.assertRaises(ValueError):
            format_approval_marker(
                Decision("requires_approval", "R1", "cat", "reason", "user@host", "a" * 64)
            )

    def test_allows_safe_commands_and_example_env(self) -> None:
        self.assertEqual(evaluate_command("python -m unittest discover -s tests", str(self.tmp_dir), self.policy).action, "allow")
        self.assertEqual(evaluate_file_access(".env.example", "read_file", self.policy).action, "allow")
        self.assertEqual(evaluate_file_access("src/app.py", "write_file", self.policy).action, "allow")
        self.assertEqual(evaluate_file_access("C:/Users/me/.gemini/oauth_creds.json", "read_file", self.policy).action, "deny")
        self.assertEqual(evaluate_file_access(".env.production", "read_file", self.policy).action, "deny")

    def test_agy_adapter_camel_case_and_stop_no_loop(self) -> None:
        rc, out = handle_agy_event(
            json.dumps({"toolCall": {"name": "run_command", "args": {"CommandLine": "npm publish"}}, "cwd": str(self.tmp_dir)}),
            "PreToolUse",
            REPO_ROOT,
            audit_log=self.audit_log,
        )
        self.assertEqual(rc, 0)
        parsed = json.loads(out)
        self.assertEqual(parsed["decision"], "ask")

        _, start_out = handle_agy_event(json.dumps({"cwd": str(REPO_ROOT)}), "SessionStart", REPO_ROOT, audit_log=self.audit_log)
        start_message = json.loads(start_out)["injectSteps"][0]["systemMessage"]["systemMessage"]
        self.assertIn("ENGINEERING_PLAYBOOK.md", start_message)
        self.assertIn("Prose Review", start_message)

        _, stop_out = handle_agy_event(json.dumps({"continuationActive": True, "cwd": str(self.tmp_dir)}), "Stop", REPO_ROOT, audit_log=self.audit_log)
        self.assertEqual(json.loads(stop_out)["decision"], "allow")

    def test_codex_adapter_wire_contract_never_emits_bare_ask_or_allow(self) -> None:
        rc, out, err = handle_codex_event(
            "{}", "SessionStart", REPO_ROOT, audit_log=self.audit_log,
        )
        self.assertEqual((rc, err), (0, ""))
        self.assertIn("ENGINEERING_PLAYBOOK.md", out)
        self.assertIn("Prose Review", out)

        rc, out, err = handle_codex_event(
            json.dumps({"tool_name": "Bash", "tool_input": {"command": "git status"}, "cwd": str(self.tmp_dir)}),
            "PreToolUse",
            REPO_ROOT,
            audit_log=self.audit_log,
        )
        self.assertEqual((rc, out, err), (0, "", ""))

        rc, out, err = handle_codex_event(
            json.dumps({"tool_name": "Bash", "tool_input": {"command": "npm publish --secret-flag=supersecret"}, "cwd": str(self.tmp_dir)}),
            "PreToolUse",
            REPO_ROOT,
            audit_log=self.audit_log,
        )
        self.assertEqual(rc, 2)
        self.assertEqual(out, "")
        parsed_marker = parse_approval_marker(err)
        self.assertIsNotNone(parsed_marker)
        self.assertEqual(len(parsed_marker["action_hash"]), 64)
        self.assertNotIn('"ask"', err.lower())

        log_text = self.audit_log.read_text(encoding="utf-8")
        self.assertNotIn("supersecret", log_text)
        self.assertNotIn("npm publish", log_text)
        self.assertNotIn("git status", log_text)


class LiveWireHookAttributionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.source = str(Path("profile space/hooks.json").resolve())
        self.handlers = {
            "sessionStart": (canonical_path(self.source), 1),
            "preToolUse": (canonical_path(self.source), 0),
        }
        self.valid_marker = f"[E-AI-APPROVAL-REQUIRED rule=APPROVE_NPM_PUBLISH category=package_publish dest=registry:package hash={'b' * 64}]"

    def _ev(self, method: str, payload: dict, thread_id: str = "th_1", turn_id: str = "tu_1") -> dict:
        return {"method": method, "params": {"threadId": thread_id, "turnId": turn_id, **payload}}

    def _wire_events(self, *, marker_text: str | None = None) -> list[dict]:
        events = [
            self._ev("hook/completed", {"run": {
                "id": "startup-1",
                "eventName": "sessionStart",
                "sourcePath": self.source,
                "displayOrder": 1,
                "status": "completed",
            }}),
            self._ev("rawResponseItem/completed", {"item": {
                "type": "function_call", "name": "exec_command", "call_id": "call_1",
            }}),
            self._ev("rawResponseItem/completed", {"item": {
                "type": "function_call", "name": "shell_command", "call_id": "call_2",
            }}),
            # Reversed completion order: call_2 arrives before call_1
            self._ev("hook/completed", {"run": {
                "id": f"pre-tool-use:0:{self.source}:call_2",
                "eventName": "preToolUse",
                "sourcePath": self.source,
                "displayOrder": 0,
                "status": "blocked",
                "entries": [{"kind": "feedback", "text": marker_text or self.valid_marker}],
            }}),
            self._ev("hook/completed", {"run": {
                "id": f"pre-tool-use:0:{self.source}:call_1",
                "eventName": "preToolUse",
                "sourcePath": self.source,
                "displayOrder": 0,
                "status": "completed",
            }}),
        ]
        return events

    def test_parse_live_pretooluse_tool_use_id_and_reject_synthetic(self) -> None:
        live_id = f"pre-tool-use:0:{self.source}:call_abc123"
        self.assertEqual(
            parse_pretooluse_tool_use_id(live_id, display_order=0, source_path=self.source, codex_version="0.173.0"),
            "call_abc123",
        )
        # Reject old synthetic format, mismatched displayOrder, or unsupported version
        self.assertIsNone(
            parse_pretooluse_tool_use_id("pre_tool_use:0:call_abc123", display_order=0, source_path=self.source, codex_version="0.173.0")
        )
        self.assertIsNone(
            parse_pretooluse_tool_use_id(live_id, display_order=1, source_path=self.source, codex_version="0.173.0")
        )
        self.assertIsNone(
            parse_pretooluse_tool_use_id(live_id, display_order=0, source_path=self.source, codex_version="9.9.9")
        )

    def test_reversed_completion_order_attributed_by_exact_call_id(self) -> None:
        res = verify_live_turn_events(
            events=self._wire_events(),
            thread_id="th_1",
            turn_id="tu_1",
            expected_handlers=self.handlers,
        )
        self.assertEqual(res.status, "awaiting_human")
        self.assertEqual(res.matched_call_ids, {"call_1", "call_2"})
        self.assertEqual(len(res.approval_requests), 1)
        self.assertEqual(res.approval_requests[0]["call_id"], "call_2")
        self.assertEqual(res.approval_requests[0]["action_hash"], "b" * 64)

    def test_equal_count_wrong_call_substitution_rejected_with_zero_approvals(self) -> None:
        events = self._wire_events()
        events[3]["params"]["run"]["id"] = f"pre-tool-use:0:{self.source}:call_other"
        res = verify_live_turn_events(
            events=events,
            thread_id="th_1",
            turn_id="tu_1",
            expected_handlers=self.handlers,
        )
        self.assertFalse(res.ok)
        self.assertEqual(res.status, "blocked")
        self.assertEqual(res.approval_requests, [])

    def test_truncated_hash_missing_handler_failed_startup_and_prose_forgery_rejected(self) -> None:
        # Truncated 16-char hash inside run.entries -> blocked
        res_short_hash = verify_live_turn_events(
            events=self._wire_events(
                marker_text="[E-AI-APPROVAL-REQUIRED rule=R1 category=cat dest=git:remote hash=0123456789abcdef]"
            ),
            thread_id="th_1",
            turn_id="tu_1",
            expected_handlers=self.handlers,
        )
        self.assertEqual(res_short_hash.status, "blocked")
        self.assertEqual(res_short_hash.approval_requests, [])

        # Missing required handler key -> blocked (no KeyError)
        res_missing_handler = verify_live_turn_events(
            events=self._wire_events(),
            thread_id="th_1",
            turn_id="tu_1",
            expected_handlers={"sessionStart": self.handlers["sessionStart"]},
        )
        self.assertEqual(res_missing_handler.status, "blocked")

        # Failed sessionStart overrides completed preToolUse calls
        events_bad_start = self._wire_events()
        events_bad_start[0]["params"]["run"]["status"] = "failed"
        res_bad_start = verify_live_turn_events(
            events=events_bad_start,
            thread_id="th_1",
            turn_id="tu_1",
            expected_handlers=self.handlers,
        )
        self.assertEqual(res_bad_start.status, "blocked")
        self.assertEqual(res_bad_start.approval_requests, [])

        # Marker in non-hook item (model prose / command output) is ignored -> verified without approvals
        clean_events = [
            self._ev("hook/completed", {"run": {
                "id": "startup-1",
                "eventName": "sessionStart",
                "sourcePath": self.source,
                "displayOrder": 1,
                "status": "completed",
            }}),
            self._ev("rawResponseItem/completed", {"item": {
                "type": "message",
                "content": [{"type": "output_text", "text": self.valid_marker}],
            }}),
        ]
        res_prose = verify_live_turn_events(
            events=clean_events,
            thread_id="th_1",
            turn_id="tu_1",
            expected_handlers=self.handlers,
        )
        self.assertTrue(res_prose.ok)
        self.assertEqual(res_prose.status, "verified")
        self.assertEqual(res_prose.approval_requests, [])


if __name__ == "__main__":
    unittest.main()
