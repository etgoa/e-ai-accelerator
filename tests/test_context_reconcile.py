"""Unit tests for SC-2: observational context reconciliation and recovery."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from orchestrator import cli  # noqa: E402
from orchestrator.context_store import build_snapshot, reconcile_context  # noqa: E402
from orchestrator.handoff import Worktree, digest  # noqa: E402
from orchestrator.store import Store  # noqa: E402


def _git(repo: Path, *args: str) -> str:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_CONFIG_")}
    env.update(
        GIT_AUTHOR_NAME="Test User",
        GIT_AUTHOR_EMAIL="test@example.com",
        GIT_COMMITTER_NAME="Test User",
        GIT_COMMITTER_EMAIL="test@example.com",
    )
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
        encoding="utf-8",
        env=env,
        timeout=15,
    )
    return proc.stdout.strip()


def _init_repo(repo: Path, *, branch: str = "main") -> str:
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-b", branch)
    (repo / "README.md").write_text("# Fixture\n", encoding="utf-8")
    _git(repo, "add", "README.md")
    _git(repo, "commit", "-m", "initial")
    return _git(repo, "rev-parse", "HEAD")


def _sample_decision(
    dec_id: str = "DEC-001",
    *,
    status: str = "approved",
    scope: str = "architecture",
    title: str = "Keep local-first storage",
    decision: str = "Use local SQLite metadata.",
    **extra: object,
) -> dict[str, object]:
    entry: dict[str, object] = {
        "id": dec_id,
        "title": title,
        "status": status,
        "scope": scope,
        "decision": decision,
        "rationale": "Zero external dependencies.",
        "constraints": ["No secrets in JSON."],
        "references": ["docs/architecture.md"],
    }
    if status != "proposed":
        entry["approved_by"] = "human"
        entry["approved_at"] = "2026-12-31T12:00:00Z"
    entry.update(extra)
    return entry


def _sample_registry(decisions: list[dict[str, object]]) -> dict[str, object]:
    return {
        "schema_version": 1,
        "project_id": "sample-project",
        "updated_at": "2026-12-31T12:05:00Z",
        "decisions": decisions,
    }


def _tree_snapshot(root: Path) -> set[str]:
    if not root.exists():
        return set()
    return {p.relative_to(root).as_posix() for p in root.rglob("*")}


def _run_cli(argv: list[str]) -> tuple[int, str]:
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = cli.main(argv)
    return code, buf.getvalue()


def _create_checkpointed_runtime(
    repo: Path,
    home: Path,
    *,
    roster: dict[str, str] | None = None,
    add_open_task: bool = False,
    add_pending_sync: bool = False,
) -> Path:
    wt = Worktree.find(repo)
    repo_key = digest(os.fsencode(os.path.normcase(str(wt.common))))
    db_path = home / ".e-ai-accelerator" / "runtime" / repo_key / "orchestrator.db"
    store = Store(db_path)
    try:
        if roster is not None:
            with store.write():
                store.db.execute(
                    "INSERT INTO sessions VALUES (?, ?)",
                    (wt.key, json.dumps(roster)),
                )
        if add_open_task:
            store.add(wt.key, "implementer", "SENSITIVE_PROMPT_SHOULD_NOT_APPEAR")
        if add_pending_sync:
            with store.write():
                store.db.execute(
                    "INSERT INTO handoff_sync VALUES (?,?,?,?,?,?,?,?,?)",
                    (wt.key, "sync1", wt.head, "a" * 64, "b" * 64, b"SYNC_PAYLOAD", "pending", 0, None),
                )
        store.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        store.db.close()
    for suffix in ("-wal", "-shm"):
        Path(str(db_path) + suffix).unlink(missing_ok=True)
    return db_path


class ContextReconcileTests(unittest.TestCase):
    def test_clean_active_handoff_and_graceful_missing_registry(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td) / "repo"
            home = Path(td) / "home"
            home.mkdir()
            head = _init_repo(repo, branch="feat/sc2")
            (repo / "SESSION-CONTEXT.md").write_text(
                f"""## Handoff Header

- **Session ID:** `sc2-test`
- **Branch / HEAD State:** `feat/sc2` at `{head[:7]}` (`main` at `1234567`)
- **Status:** `awaiting_review`

## Active Session Roster

| Role | Assigned Actor | Notes |
| :--- | :--- | :--- |
| `architect` | `agy` | Lead |

## Current Goal & Scope

Check clean active reconciliation.
""",
                encoding="utf-8",
            )
            code, out = _run_cli(["--project", str(repo), "--home", str(home), "context", "reconcile"])
            self.assertEqual(code, 0)
            report = json.loads(out)
            self.assertEqual(report["status"], "clean")
            self.assertTrue(report["read_only"])
            self.assertEqual(report["findings"], [])
            self.assertIn("decisions_file_absent", report["warnings"])
            self.assertNotIn("handoff_not_done", report["warnings"])

    def test_post_compaction_recovery_reconstructs_approved_decisions(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td) / "repo"
            home = Path(td) / "home"
            home.mkdir()
            head = _init_repo(repo, branch="main")
            (repo / "SESSION-CONTEXT.md").write_text(
                f"## Handoff Header\n\n- **Branch / HEAD State:** `main` at `{head[:7]}`\n- **Status:** `in_progress`\n\n## Current Goal & Scope\n\nResume after compaction.\n",
                encoding="utf-8",
            )
            reg_path = repo / "docs" / "context" / "decisions.json"
            reg_path.parent.mkdir(parents=True)
            reg_path.write_text(
                json.dumps(
                    _sample_registry(
                        [
                            _sample_decision("DEC-001", status="superseded", title="Old rule"),
                            _sample_decision("DEC-002", status="approved", supersedes="DEC-001", title="Current rule"),
                            _sample_decision("DEC-003", status="proposed", title="Pending idea"),
                        ]
                    )
                ),
                encoding="utf-8",
            )
            snap = build_snapshot(repo, home)
            self.assertEqual([d["id"] for d in snap["approved_decisions"]], ["DEC-002"])

            code, out = _run_cli(
                [
                    "--project", str(repo),
                    "--home", str(home),
                    "context", "reconcile",
                    "--expected-snapshot-hash", snap["snapshot_hash"],
                ]
            )
            self.assertEqual(code, 0)
            report = json.loads(out)
            self.assertEqual(report["status"], "clean")
            self.assertEqual(report["snapshot_hash"], snap["snapshot_hash"])
            self.assertEqual(report["counts"]["approved_decisions"], 1)
            self.assertEqual(report["counts"]["total_decisions"], 3)

    def test_reconcile_detects_all_drift_codes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td) / "repo"
            home = Path(td) / "home"
            home.mkdir()
            _init_repo(repo, branch="main")
            (repo / "SESSION-CONTEXT.md").write_text(
                """## Handoff Header

- **Branch / HEAD State:** `other-branch` at `deadbeef`
- **Status:** `in_progress`

## Active Session Roster

| Role | Assigned Actor | Notes |
| :--- | :--- | :--- |
| `architect` | `agy` | Local |
""",
                encoding="utf-8",
            )
            _create_checkpointed_runtime(
                repo,
                home,
                roster={"architect": "codex"},
                add_open_task=True,
                add_pending_sync=True,
            )
            reg_path = repo / "docs" / "context" / "decisions.json"
            reg_path.parent.mkdir(parents=True)
            reg_path.write_text('{"schema_version": 1, "extra": true}', encoding="utf-8")

            code, out = _run_cli(
                [
                    "--project", str(repo),
                    "--home", str(home),
                    "context", "reconcile",
                    "--expected-snapshot-hash", "0" * 64,
                ]
            )
            self.assertEqual(code, 2)
            report = json.loads(out)
            self.assertEqual(report["status"], "drift_detected")
            for expected in (
                "decision_registry_invalid",
                "handoff_revision_drift",
                "pending_handoff_sync",
                "roster_mismatch",
                "snapshot_stale",
                "unfinished_tasks",
            ):
                self.assertIn(expected, report["findings"])
            actions = {item["code"]: item["action"] for item in report["recommended_actions"]}
            self.assertIn("orchestrator handoff reconcile", actions["pending_handoff_sync"])
            self.assertIn("orchestrator task list", actions["unfinished_tasks"])
            self.assertNotIn("SENSITIVE_PROMPT_SHOULD_NOT_APPEAR", out)
            self.assertNotIn("SYNC_PAYLOAD", out)

            # Duplicate decision IDs report decision_conflict.
            reg_path.write_text(
                json.dumps(_sample_registry([_sample_decision("DEC-001"), _sample_decision("DEC-001")])),
                encoding="utf-8",
            )
            dup = reconcile_context(repo, home)
            self.assertIn("decision_conflict", dup["findings"])

            # Approved decision superseding a still-approved decision reports decision_conflict.
            reg_path.write_text(
                json.dumps(
                    _sample_registry(
                        [
                            _sample_decision("DEC-001", status="approved"),
                            _sample_decision("DEC-002", status="approved", supersedes="DEC-001"),
                        ]
                    )
                ),
                encoding="utf-8",
            )
            sup_active = reconcile_context(repo, home)
            self.assertIn("decision_conflict", sup_active["findings"])

            # Supersedes pointing to missing ID reports decision_conflict.
            reg_path.write_text(
                json.dumps(_sample_registry([_sample_decision("DEC-002", status="approved", supersedes="DEC-999")])),
                encoding="utf-8",
            )
            sup_missing = reconcile_context(repo, home)
            self.assertIn("decision_conflict", sup_missing["findings"])

            # Malformed expected snapshot hash fails closed.
            bad_code, bad_out = _run_cli(
                [
                    "--project", str(repo),
                    "--home", str(home),
                    "context", "reconcile",
                    "--expected-snapshot-hash", "not-a-sha256",
                ]
            )
            self.assertEqual(bad_code, 2)
            self.assertEqual(json.loads(bad_out)["reason"], "invalid_snapshot_hash")

    def test_reconcile_strictly_read_only_no_lock_no_mutation(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td) / "repo"
            home = Path(td) / "home"
            home.mkdir()
            head = _init_repo(repo, branch="main")
            handoff_text = f"## Handoff Header\n\n- **Branch / HEAD State:** `main` at `{head[:7]}`\n- **Status:** `in_progress`\n"
            (repo / "SESSION-CONTEXT.md").write_text(handoff_text, encoding="utf-8")
            db_path = _create_checkpointed_runtime(repo, home, add_pending_sync=True)
            before_repo = _tree_snapshot(repo)
            before_home = _tree_snapshot(home)
            before_db = db_path.read_bytes()

            code, out = _run_cli(["--project", str(repo), "--home", str(home), "context", "reconcile"])
            self.assertEqual(code, 2)
            self.assertIn("pending_handoff_sync", json.loads(out)["findings"])
            self.assertEqual(_tree_snapshot(repo), before_repo)
            self.assertEqual(_tree_snapshot(home), before_home)
            self.assertEqual(db_path.read_bytes(), before_db)
            self.assertFalse((repo / ".git" / "e-ai-handoff.lock").exists())

            # Active WAL sidecar prevents opening SQLite and reports incomplete with null counts.
            Path(str(db_path) + "-wal").write_bytes(b"active-wal")
            with mock.patch("orchestrator.context_store.sqlite3.connect") as mock_connect:
                report = reconcile_context(repo, home)
            mock_connect.assert_not_called()
            self.assertEqual(report["status"], "incomplete")
            self.assertIn("runtime_unavailable", report["warnings"])
            self.assertIsNone(report["counts"]["open_tasks"])
            self.assertIsNone(report["counts"]["pending_handoff_sync"])
            self.assertIsNone(report["snapshot_hash"])

    def test_active_wal_connection_returns_incomplete_nonzero_and_null_counts(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td) / "repo"
            home = Path(td) / "home"
            home.mkdir()
            head = _init_repo(repo, branch="main")
            (repo / "SESSION-CONTEXT.md").write_text(
                f"## Handoff Header\n\n- **Branch / HEAD State:** `main` at `{head[:7]}`\n- **Status:** `in_progress`\n",
                encoding="utf-8",
            )
            wt = Worktree.find(repo)
            repo_key = digest(os.fsencode(os.path.normcase(str(wt.common))))
            db_path = home / ".e-ai-accelerator" / "runtime" / repo_key / "orchestrator.db"
            store = Store(db_path)
            try:
                with store.write():
                    store.db.execute(
                        "INSERT INTO handoff_sync VALUES (?,?,?,?,?,?,?,?,?)",
                        (wt.key, "sync1", wt.head, "a" * 64, "b" * 64, b"SYNC_PAYLOAD", "pending", 0, None),
                    )
                code_open, out_open = _run_cli(["--project", str(repo), "--home", str(home), "context", "reconcile"])
                self.assertEqual(code_open, 3)
                report_open = json.loads(out_open)
                self.assertEqual(report_open["status"], "incomplete")
                self.assertIn("runtime_unavailable", report_open["warnings"])
                self.assertIsNone(report_open["counts"]["open_tasks"])
                self.assertIsNone(report_open["counts"]["pending_handoff_sync"])
                self.assertIsNone(report_open["snapshot_hash"])
                action_codes = {item["code"] for item in report_open["recommended_actions"]}
                self.assertIn("runtime_unavailable", action_codes)
                self.assertFalse((repo / ".git" / "e-ai-handoff.lock").exists())
                store.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            finally:
                store.db.close()
            for suffix in ("-wal", "-shm"):
                Path(str(db_path) + suffix).unlink(missing_ok=True)

            code_closed, out_closed = _run_cli(["--project", str(repo), "--home", str(home), "context", "reconcile"])
            self.assertEqual(code_closed, 2)
            report_closed = json.loads(out_closed)
            self.assertEqual(report_closed["status"], "drift_detected")
            self.assertIn("pending_handoff_sync", report_closed["findings"])
            self.assertEqual(report_closed["counts"]["pending_handoff_sync"], 1)

    def test_masked_branch_and_roster_drift_detected_without_leaking_secrets(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td) / "repo"
            home = Path(td) / "home"
            home.mkdir()
            head = _init_repo(repo, branch="TOKEN=alpha")
            (repo / "SESSION-CONTEXT.md").write_text(
                f"""## Handoff Header

- **Branch / HEAD State:** `TOKEN=beta` at `{head[:7]}`
- **Status:** `awaiting_review`
""",
                encoding="utf-8",
            )
            code_drift, out_drift = _run_cli(["--project", str(repo), "--home", str(home), "context", "reconcile"])
            self.assertEqual(code_drift, 2)
            report_drift = json.loads(out_drift)
            self.assertEqual(report_drift["status"], "drift_detected")
            self.assertIn("handoff_revision_drift", report_drift["findings"])
            self.assertEqual(report_drift["branch"], "TOKEN=[REDACTED]")
            self.assertNotIn("alpha", out_drift)
            self.assertNotIn("beta", out_drift)

            # Matching masked branch reports clean without leaking secret value.
            (repo / "SESSION-CONTEXT.md").write_text(
                f"""## Handoff Header

- **Branch / HEAD State:** `TOKEN=alpha` at `{head[:7]}`
- **Status:** `awaiting_review`

## Active Session Roster

| Role | Assigned Actor | Notes |
| :--- | :--- | :--- |
| `reviewer` | `TOKEN=alpha` | Masked |
""",
                encoding="utf-8",
            )
            code_clean, out_clean = _run_cli(["--project", str(repo), "--home", str(home), "context", "reconcile"])
            self.assertEqual(code_clean, 0)
            self.assertEqual(json.loads(out_clean)["status"], "clean")
            self.assertNotIn("alpha", out_clean)

            # Masked roster mismatch between handoff and SQLite is still detected.
            _create_checkpointed_runtime(repo, home, roster={"reviewer": "TOKEN=beta"})
            code_roster, out_roster = _run_cli(["--project", str(repo), "--home", str(home), "context", "reconcile"])
            self.assertEqual(code_roster, 2)
            report_roster = json.loads(out_roster)
            self.assertIn("roster_mismatch", report_roster["findings"])
            self.assertNotIn("alpha", out_roster)
            self.assertNotIn("beta", out_roster)

    def test_reconcile_redacts_sensitive_header_roster_and_branch(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td) / "repo"
            home = Path(td) / "home"
            home.mkdir()
            _init_repo(repo, branch="TOKEN=synthetic_marker")
            (repo / "SESSION-CONTEXT.md").write_text(
                """## Handoff Header

- **Session ID:** `TOKEN=synthetic_marker`
- **Branch / HEAD State:** `TOKEN=synthetic_marker`
- **Status:** `TOKEN=synthetic_marker`

## Active Session Roster

| Role | Assigned Actor | Notes |
| :--- | :--- | :--- |
| `reviewer` | `TOKEN=synthetic_marker` | Test |
""",
                encoding="utf-8",
            )
            code, out = _run_cli(["--project", str(repo), "--home", str(home), "context", "reconcile"])
            self.assertEqual(code, 0)
            self.assertNotIn("synthetic_marker", out)
            report = json.loads(out)
            self.assertEqual(report["branch"], "TOKEN=[REDACTED]")
            self.assertEqual(report["session_id"], "TOKEN=[REDACTED]")
            self.assertEqual(report["handoff_status"], "TOKEN=[REDACTED]")

    def test_reconcile_git_dir_override_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td) / "repo"
            home = Path(td) / "home"
            home.mkdir()
            _init_repo(repo)
            with mock.patch.dict(os.environ, {"GIT_DIR": str(repo / ".git")}):
                code, out = _run_cli(["--project", str(repo), "--home", str(home), "context", "reconcile"])
            self.assertEqual(code, 4)
            self.assertEqual(json.loads(out)["reason"], "context_read_failed")


if __name__ == "__main__":
    unittest.main()
