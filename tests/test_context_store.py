"""Unit tests for SC-1: decision registry, read-only context bootstrap, and snapshots."""

from __future__ import annotations

import io
import json
import os
import sqlite3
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
from orchestrator.context_store import (  # noqa: E402
    ContextError,
    build_snapshot,
    read_decision_registry,
    read_handoff_context,
    validate_decision_registry,
)
from orchestrator.handoff import Worktree, digest  # noqa: E402
from orchestrator.store import Store  # noqa: E402
from scripts.init_project import init_project  # noqa: E402


def _git(repo: Path, *args: str) -> str:
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("GIT_CONFIG_")
    }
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


def _init_repo(repo: Path, *, commit: bool = True, branch: str = "main") -> str | None:
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-b", branch)
    if not commit:
        return None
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
    decision: str = "Store runtime metadata in local SQLite.",
    **extra: object,
) -> dict[str, object]:
    entry: dict[str, object] = {
        "id": dec_id,
        "title": title,
        "status": status,
        "scope": scope,
        "decision": decision,
        "rationale": "Avoids external service dependency.",
        "constraints": ["No plaintext secrets in JSON."],
        "references": ["docs/architecture.md"],
    }
    if status != "proposed":
        entry["approved_by"] = "human"
        entry["approved_at"] = "2026-12-31T12:00:00Z"
    entry.update(extra)
    return entry


def _sample_registry(decisions: list[dict[str, object]] | None = None) -> dict[str, object]:
    return {
        "schema_version": 1,
        "project_id": "sample-project",
        "updated_at": "2026-12-31T12:05:00Z",
        "decisions": [_sample_decision()] if decisions is None else decisions,
    }


def _tree_snapshot(root: Path) -> set[str]:
    if not root.exists():
        return set()
    return {
        p.relative_to(root).as_posix()
        for p in root.rglob("*")
    }


def _run_cli(argv: list[str]) -> tuple[int, str]:
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = cli.main(argv)
    return code, buf.getvalue()


class DecisionRegistryContractTests(unittest.TestCase):
    def test_schema_file_is_valid_json(self) -> None:
        schema_path = REPO_ROOT / "docs" / "contracts" / "decision-registry-v1.schema.json"
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        self.assertEqual(schema["properties"]["schema_version"]["const"], 1)
        self.assertIs(schema["additionalProperties"], False)

    def test_valid_registry_accepts_all_statuses(self) -> None:
        registry = _sample_registry(
            [
                _sample_decision("DEC-001", status="proposed"),
                _sample_decision("DEC-002", status="approved", scope="api"),
                _sample_decision("DEC-003", status="superseded", supersedes="DEC-002"),
                _sample_decision("DEC-004", status="deprecated", scope="infra"),
            ]
        )
        validated = validate_decision_registry(registry)
        self.assertEqual(len(validated["decisions"]), 4)

    def test_invalid_registry_cases_fail_closed(self) -> None:
        bad_cases: list[dict[str, object]] = [
            {**_sample_registry(), "extra": True},
            {**_sample_registry(), "schema_version": 2},
            {**_sample_registry(), "updated_at": "2026-02-30T00:00:00Z"},
            _sample_registry([_sample_decision("BAD-1")]),
            _sample_registry([_sample_decision("DEC-001"), _sample_decision("DEC-001")]),
            _sample_registry([_sample_decision("DEC-001", supersedes="DEC-001")]),
            _sample_registry([_sample_decision("DEC-001", status="proposed", approved_at="2026-12-31T12:00:00Z")]),
            _sample_registry([_sample_decision("DEC-001", references=["../outside.md"])]),
            _sample_registry([_sample_decision("DEC-001", references=[".env"])]),
            _sample_registry([_sample_decision("DEC-001", references=["keys/server.pem"])]),
            _sample_registry([_sample_decision("DEC-001", references=["/etc/passwd"])]),
        ]
        for idx, case in enumerate(bad_cases):
            with self.subTest(case=idx):
                with self.assertRaises(ContextError) as ctx:
                    validate_decision_registry(case)
                self.assertEqual(ctx.exception.code, "decision_registry_invalid")

        missing_approval = _sample_decision("DEC-002", status="approved")
        missing_approval.pop("approved_at")
        with self.assertRaises(ContextError):
            validate_decision_registry(_sample_registry([missing_approval]))

        missing_approver = _sample_decision("DEC-003", status="approved")
        missing_approver.pop("approved_by")
        with self.assertRaises(ContextError):
            validate_decision_registry(_sample_registry([missing_approver]))

    def test_duplicate_json_keys_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td) / "repo"
            _init_repo(repo)
            reg_path = repo / "docs" / "context" / "decisions.json"
            reg_path.parent.mkdir(parents=True)
            reg_path.write_text(
                '{"schema_version":1,"schema_version":1,"updated_at":"2026-12-31T12:00:00Z","decisions":[]}',
                encoding="utf-8",
            )
            wt = Worktree.find(repo)
            with self.assertRaises(ContextError) as ctx:
                read_decision_registry(wt)
            self.assertEqual(ctx.exception.code, "duplicate_json_key")


class ActiveHandoffAndSnapshotTests(unittest.TestCase):
    def test_active_awaiting_review_handoff_with_annotated_branch(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td) / "repo"
            home = Path(td) / "home"
            home.mkdir()
            head = _init_repo(repo, branch="docs/quickstart-from-project")
            assert head is not None
            short_sha = head[:7]
            other_sha = "1234567"
            handoff = f"""# Session Context — `sample`

## Handoff Header

- **Session ID:** `shared-context-discovery-2026-12-31` (previously `old`)
- **Branch / HEAD State:** `docs/quickstart-from-project` at `{short_sha}` (`main` at `{other_sha}`)
- **Worktree:** `{repo}`
- **Last Actor:** `agy`
- **Last Role:** `architect`
- **Updated At:** `2026-12-31`
- **Status:** `awaiting_review`

## Active Session Roster

| Role | Assigned Actor | Notes |
| :--- | :--- | :--- |
| `architect` | `agy` | Authored ADRs |
| `implementer` | `agy` (SC-1) | Ready |
| `reviewer` | `copilot` | Independent review |
| `release-approver` | `human` | Final gate |

## Current Goal & Scope

Deliver read-only context bootstrap and snapshot for SC-1.
"""
            (repo / "SESSION-CONTEXT.md").write_text(handoff, encoding="utf-8")

            for mode in ("bootstrap", "snapshot"):
                snap = build_snapshot(repo, home, mode=mode)
                self.assertEqual(snap["handoff_status"], "awaiting_review")
                self.assertEqual(snap["session_id"], "shared-context-discovery-2026-12-31")
                self.assertEqual(snap["branch"], "docs/quickstart-from-project")
                self.assertEqual(snap["head_sha"], head)
                self.assertEqual(snap["roster"]["architect"], "agy")
                self.assertEqual(snap["roster"]["implementer"], "agy")
                self.assertEqual(snap["roster"]["reviewer"], "copilot")
                self.assertEqual(snap["roster"]["release-approver"], "human")
                self.assertIn("Deliver read-only context bootstrap", snap["active_goal"])
                self.assertNotIn("handoff_not_done", snap["warnings"])
                self.assertIn("decisions_file_absent", snap["warnings"])
                self.assertIsNone(snap["decisions_hash"])

    def test_branch_formats_and_unborn_head(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td) / "repo"
            home = Path(td) / "home"
            home.mkdir()
            head = _init_repo(repo, branch="feat/alpha")
            assert head is not None

            for raw_branch, expected_branch, expected_rev in (
                (f"`feat/alpha` at `{head[:7]}`", "feat/alpha", head[:7]),
                ("`feat/alpha`", "feat/alpha", None),
                (f"`detached:{head}`", f"detached:{head}", head),
                ("`unborn:main`", "unborn:main", None),
            ):
                (repo / "SESSION-CONTEXT.md").write_text(
                    f"## Handoff Header\n\n- **Branch / HEAD State:** {raw_branch}\n- **Status:** `in_progress`\n",
                    encoding="utf-8",
                )
                ctx = read_handoff_context(Worktree.find(repo))
                self.assertEqual(ctx.branch, expected_branch)
                self.assertEqual(ctx.revision, expected_rev)

            unborn = Path(td) / "unborn"
            _init_repo(unborn, commit=False, branch="main")
            (unborn / "SESSION-CONTEXT.md").write_text(
                "## Handoff Header\n\n- **Branch / HEAD State:** `unborn:main`\n- **Status:** `planning`\n",
                encoding="utf-8",
            )
            snap = build_snapshot(unborn, home)
            self.assertEqual(snap["branch"], "unborn:main")
            self.assertIsNone(snap["head_sha"])
            self.assertNotIn("handoff_not_done", snap["warnings"])

    def test_shared_roster_roles_preserve_all_actors_and_warn(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td) / "repo"
            home = Path(td) / "home"
            home.mkdir()
            _init_repo(repo)
            (repo / "SESSION-CONTEXT.md").write_text(
                """## Handoff Header

- **Status:** `awaiting_review`

## Active Session Roster

| Role | Assigned Actor | Notes |
| :--- | :--- | :--- |
| `architect` | `agy` | Single owner |
| `reviewer` | `copilot` / `codex` (SC-1..SC-6) / `agy` (Phase 2) | Shared role |

## Current Goal & Scope

Verify shared roles.
""",
                encoding="utf-8",
            )
            snap = build_snapshot(repo, home)
            self.assertEqual(snap["roster"]["architect"], "agy")
            self.assertEqual(snap["roster"]["reviewer"], "copilot / codex / agy")
            self.assertIn("roster_shared_roles", snap["warnings"])
            self.assertIn("copilot / codex / agy", snap["markdown"])

    def test_snapshot_hash_deterministic_and_excludes_volatile_fields(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td) / "repo"
            home = Path(td) / "home"
            home.mkdir()
            _init_repo(repo)
            (repo / "SESSION-CONTEXT.md").write_text(
                "## Handoff Header\n\n- **Status:** `in_progress`\n\n## Current Goal & Scope\n\nShip SC-1.\n",
                encoding="utf-8",
            )
            reg_path = repo / "docs" / "context" / "decisions.json"
            reg_path.parent.mkdir(parents=True)
            reg_path.write_text(json.dumps(_sample_registry()), encoding="utf-8")

            s1 = build_snapshot(repo, home, generated_at="2026-12-31T10:00:00Z")
            s2 = build_snapshot(repo, home, generated_at="2026-12-31T11:30:00Z")
            self.assertEqual(s1["snapshot_hash"], s2["snapshot_hash"])
            self.assertNotEqual(s1["generated_at"], s2["generated_at"])

            # Changing budget_bytes or scope_filter changes snapshot_hash.
            s_budget = build_snapshot(repo, home, budget_bytes=2048, generated_at="2026-12-31T10:00:00Z")
            self.assertNotEqual(s1["snapshot_hash"], s_budget["snapshot_hash"])
            s_scope = build_snapshot(repo, home, scope_filter="architecture", generated_at="2026-12-31T10:00:00Z")
            self.assertNotEqual(s1["snapshot_hash"], s_scope["snapshot_hash"])

            # Changing warnings alone does not change snapshot_hash.
            fake_runtime = mock.patch(
                "orchestrator.context_store.read_runtime_context",
                return_value=build_snapshot.__globals__["RuntimeContext"](
                    available=False,
                    roster={},
                    open_tasks=(),
                    pending_handoff_sync=0,
                    warnings=("runtime_unavailable",),
                ),
            )
            with fake_runtime:
                s_warn = build_snapshot(repo, home, generated_at="2026-12-31T12:00:00Z")
            self.assertNotEqual(s1["warnings"], s_warn["warnings"])
            self.assertEqual(s1["snapshot_hash"], s_warn["snapshot_hash"])

            # Changing registry content changes snapshot_hash.
            reg_path.write_text(
                json.dumps(_sample_registry([_sample_decision("DEC-001", title="Updated title")])),
                encoding="utf-8",
            )
            s_dec = build_snapshot(repo, home, generated_at="2026-12-31T10:00:00Z")
            self.assertNotEqual(s1["snapshot_hash"], s_dec["snapshot_hash"])

    def test_budget_truncation_scope_filter_and_non_approved_exclusion(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td) / "repo"
            home = Path(td) / "home"
            home.mkdir()
            _init_repo(repo)
            (repo / "SESSION-CONTEXT.md").write_text(
                "## Handoff Header\n\n- **Status:** `in_progress`\n\n## Current Goal & Scope\n\nShort goal.\n",
                encoding="utf-8",
            )
            decisions = [
                _sample_decision(
                    f"DEC-{i:03d}",
                    status="approved",
                    scope="architecture" if i % 2 == 0 else "api",
                    title=f"Decision {i}",
                    decision=("Constraint details " * 8).strip(),
                )
                for i in range(1, 13)
            ]
            decisions.append(_sample_decision("DEC-099", status="proposed", title="Draft item"))
            reg_path = repo / "docs" / "context" / "decisions.json"
            reg_path.parent.mkdir(parents=True)
            reg_path.write_text(json.dumps(_sample_registry(decisions)), encoding="utf-8")

            snap = build_snapshot(repo, home, budget_bytes=1024)
            self.assertLessEqual(len(snap["markdown"].encode("utf-8")), 1024)
            self.assertGreater(snap["omitted_counts"]["approved_decisions"], 0)
            self.assertEqual(snap["omitted_counts"]["non_approved_decisions"], 1)
            self.assertIn("docs/context/decisions.json", snap["markdown"])
            self.assertNotIn("DEC-099", snap["markdown"])

            scoped = build_snapshot(repo, home, budget_bytes=8192, scope_filter="api")
            self.assertTrue(scoped["approved_decisions"])
            self.assertTrue(all(d["scope"] == "api" for d in scoped["approved_decisions"]))


class ReadOnlyNoMutationAndRedactionTests(unittest.TestCase):
    def test_cli_bootstrap_and_snapshot_create_no_files(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td) / "repo"
            home = Path(td) / "home"
            home.mkdir()
            _init_repo(repo)
            (repo / "SESSION-CONTEXT.md").write_text(
                "## Handoff Header\n\n- **Status:** `awaiting_review`\n\n## Current Goal & Scope\n\nNo writes.\n",
                encoding="utf-8",
            )
            before_repo = _tree_snapshot(repo)
            before_home = _tree_snapshot(home)

            for action in ("bootstrap", "snapshot"):
                code, out = _run_cli(
                    ["--project", str(repo), "--home", str(home), "context", action]
                )
                self.assertEqual(code, 0)
                parsed = json.loads(out)
                self.assertEqual(parsed["mode"], action)

            self.assertEqual(_tree_snapshot(repo), before_repo)
            self.assertEqual(_tree_snapshot(home), before_home)
            self.assertFalse((repo / ".git" / "e-ai-handoff.lock").exists())
            self.assertFalse((home / ".e-ai-accelerator").exists())

    def test_wal_sidecar_returns_runtime_unavailable_without_opening_db(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td) / "repo"
            home = Path(td) / "home"
            home.mkdir()
            _init_repo(repo)
            wt = Worktree.find(repo)
            repo_key = digest(os.fsencode(os.path.normcase(str(wt.common))))
            db_path = home / ".e-ai-accelerator" / "runtime" / repo_key / "orchestrator.db"
            db_path.parent.mkdir(parents=True)
            db_path.write_bytes(b"placeholder")
            wal_path = Path(str(db_path) + "-wal")
            wal_path.write_bytes(b"active-wal")

            with mock.patch("orchestrator.context_store.sqlite3.connect") as mock_connect:
                snap = build_snapshot(repo, home)
            mock_connect.assert_not_called()
            self.assertIn("runtime_unavailable", snap["warnings"])

    def test_redaction_and_no_prompt_or_binding_leak(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td) / "repo"
            home = Path(td) / "home"
            home.mkdir()
            _init_repo(repo)
            wt = Worktree.find(repo)
            repo_key = digest(os.fsencode(os.path.normcase(str(wt.common))))
            db_path = home / ".e-ai-accelerator" / "runtime" / repo_key / "orchestrator.db"
            store = Store(db_path)
            try:
                with store.write():
                    store.db.execute(
                        "INSERT INTO sessions VALUES (?, ?)",
                        (wt.key, json.dumps({"architect": "agy", "implementer": "codex"})),
                    )
                task_id = store.add(wt.key, "implementer", "SUPER_SECRET_PROMPT_VALUE")
                attempt = store.claim(wt.key, task_id)
                store.finish(
                    wt.key,
                    attempt,
                    "awaiting_human",
                    {"action": "external-git-ref", "destination": "SUPER_SECRET_BINDING"},
                )
                with store.write():
                    store.db.execute(
                        "INSERT INTO handoff_sync VALUES (?,?,?,?,?,?,?,?,?)",
                        (wt.key, "sync1", "main", "a" * 64, "b" * 64, b"SUPER_SECRET_SYNC_PAYLOAD", "pending", 0, None),
                    )
                store.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            finally:
                store.db.close()
            for suffix in ("-wal", "-shm"):
                Path(str(db_path) + suffix).unlink(missing_ok=True)

            secret_token = "ghp_" + "A" * 24
            secret_key = "-----BEGIN PRIVATE KEY-----\nSECRET_KEY_BODY\n-----END PRIVATE KEY-----"
            (repo / "SESSION-CONTEXT.md").write_text(
                f"## Handoff Header\n\n- **Status:** `in_progress`\n\n## Current Goal & Scope\n\n"
                f"Avoid leaking {secret_token} and\n{secret_key}\n",
                encoding="utf-8",
            )
            snap = build_snapshot(repo, home)
            serialized = json.dumps(snap)
            self.assertEqual(snap["open_tasks_summary"], [{"id": task_id, "role": "implementer", "status": "awaiting_human"}])
            self.assertIn("pending_handoff_sync", snap["warnings"])
            for leaked in (
                "SUPER_SECRET_PROMPT_VALUE",
                "SUPER_SECRET_BINDING",
                "SUPER_SECRET_SYNC_PAYLOAD",
                secret_token,
                "SECRET_KEY_BODY",
            ):
                self.assertNotIn(leaked, serialized)
                self.assertNotIn(leaked, snap["markdown"])
            self.assertIn("[REDACTED]", snap["active_goal"])

    def test_approved_decision_fields_redacted_in_json_and_markdown(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td) / "repo"
            home = Path(td) / "home"
            home.mkdir()
            _init_repo(repo)
            (repo / "SESSION-CONTEXT.md").write_text(
                "## Handoff Header\n\n- **Status:** `awaiting_review`\n\n## Current Goal & Scope\n\nCheck redaction.\n",
                encoding="utf-8",
            )
            bearer_secret = "syntheticTokenValue12345"
            token_secret = "ghp_1234567890abcdef12345678"
            key_body = "SYNTHETIC_KEY_MATERIAL_BLOCK"
            secret_assignment_val = "topsecretvalue"
            decision_entry = _sample_decision(
                "DEC-001",
                status="approved",
                title=f"Auth note Bearer {bearer_secret}",
                decision=f"Never store API_TOKEN={token_secret}",
                rationale=f"-----BEGIN PRIVATE KEY-----\n{key_body}\n-----END PRIVATE KEY-----",
                constraints=[f"SECRET_KEY={secret_assignment_val}"],
            )
            reg_path = repo / "docs" / "context" / "decisions.json"
            reg_path.parent.mkdir(parents=True)
            reg_path.write_text(json.dumps(_sample_registry([decision_entry])), encoding="utf-8")

            code_json, out_json = _run_cli(
                ["--project", str(repo), "--home", str(home), "context", "snapshot", "--format", "json"]
            )
            code_md, out_md = _run_cli(
                ["--project", str(repo), "--home", str(home), "context", "snapshot", "--format", "markdown"]
            )
            self.assertEqual(code_json, 0)
            self.assertEqual(code_md, 0)

            parsed = json.loads(out_json)
            for secret in (bearer_secret, token_secret, key_body, secret_assignment_val):
                self.assertNotIn(secret, out_json)
                self.assertNotIn(secret, out_md)
            redacted_dec = parsed["approved_decisions"][0]
            self.assertIn("[REDACTED]", redacted_dec["title"])
            self.assertIn("[REDACTED]", redacted_dec["decision"])
            self.assertEqual(redacted_dec["rationale"], "[REDACTED]")
            self.assertEqual(redacted_dec["constraints"], ["SECRET_KEY=[REDACTED]"])

    def test_header_and_roster_fields_redacted_in_json_and_markdown(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td) / "repo"
            home = Path(td) / "home"
            home.mkdir()
            _init_repo(repo)
            (repo / "SESSION-CONTEXT.md").write_text(
                """## Handoff Header

- **Session ID:** `TOKEN=synthetic_marker`
- **Status:** `TOKEN=synthetic_marker`

## Active Session Roster

| Role | Assigned Actor | Notes |
| :--- | :--- | :--- |
| `architect` | `Bearer syntheticBearerValue12345` | Test |
| `reviewer` | `TOKEN=synthetic_marker` | Test |

## Current Goal & Scope

Check header and roster redaction.
""",
                encoding="utf-8",
            )
            code_json, out_json = _run_cli(
                ["--project", str(repo), "--home", str(home), "context", "snapshot", "--format", "json"]
            )
            code_md, out_md = _run_cli(
                ["--project", str(repo), "--home", str(home), "context", "snapshot", "--format", "markdown"]
            )
            self.assertEqual(code_json, 0)
            self.assertEqual(code_md, 0)
            parsed = json.loads(out_json)
            for marker in ("synthetic_marker", "syntheticBearerValue12345"):
                self.assertNotIn(marker, out_json)
                self.assertNotIn(marker, out_md)
            self.assertEqual(parsed["session_id"], "TOKEN=[REDACTED]")
            self.assertEqual(parsed["handoff_status"], "TOKEN=[REDACTED]")
            self.assertEqual(parsed["roster"]["reviewer"], "TOKEN=[REDACTED]")
            self.assertEqual(parsed["roster"]["architect"], "[REDACTED]")

            # Also verify SQLite runtime roster redaction.
            wt = Worktree.find(repo)
            repo_key = digest(os.fsencode(os.path.normcase(str(wt.common))))
            db_path = home / ".e-ai-accelerator" / "runtime" / repo_key / "orchestrator.db"
            store = Store(db_path)
            try:
                with store.write():
                    store.db.execute(
                        "INSERT INTO sessions VALUES (?, ?)",
                        (wt.key, json.dumps({"reviewer": "TOKEN=runtime_secret_marker"})),
                    )
                store.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            finally:
                store.db.close()
            for suffix in ("-wal", "-shm"):
                Path(str(db_path) + suffix).unlink(missing_ok=True)

            code_rt_json, out_rt_json = _run_cli(
                ["--project", str(repo), "--home", str(home), "context", "snapshot", "--format", "json"]
            )
            code_rt_md, out_rt_md = _run_cli(
                ["--project", str(repo), "--home", str(home), "context", "snapshot", "--format", "markdown"]
            )
            self.assertEqual(code_rt_json, 0)
            self.assertEqual(code_rt_md, 0)
            self.assertNotIn("runtime_secret_marker", out_rt_json)
            self.assertNotIn("runtime_secret_marker", out_rt_md)
            self.assertEqual(json.loads(out_rt_json)["roster"]["reviewer"], "TOKEN=[REDACTED]")

    def test_branch_name_redacted_in_json_and_markdown(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td) / "repo"
            home = Path(td) / "home"
            home.mkdir()
            _init_repo(repo, branch="TOKEN=synthetic_marker")
            (repo / "SESSION-CONTEXT.md").write_text(
                "## Handoff Header\n\n- **Branch / HEAD State:** `TOKEN=synthetic_marker`\n- **Status:** `awaiting_review`\n\n## Current Goal & Scope\n\nCheck branch redaction.\n",
                encoding="utf-8",
            )
            code_json, out_json = _run_cli(
                ["--project", str(repo), "--home", str(home), "context", "snapshot", "--format", "json"]
            )
            code_md, out_md = _run_cli(
                ["--project", str(repo), "--home", str(home), "context", "snapshot", "--format", "markdown"]
            )
            self.assertEqual(code_json, 0)
            self.assertEqual(code_md, 0)
            self.assertNotIn("synthetic_marker", out_json)
            self.assertNotIn("synthetic_marker", out_md)
            self.assertEqual(json.loads(out_json)["branch"], "TOKEN=[REDACTED]")
            self.assertIn("`TOKEN=[REDACTED]`", out_md)

            unborn = Path(td) / "unborn"
            _init_repo(unborn, commit=False, branch="TOKEN=unborn_marker")
            (unborn / "SESSION-CONTEXT.md").write_text(
                "## Handoff Header\n\n- **Branch / HEAD State:** `unborn:TOKEN=unborn_marker`\n- **Status:** `planning`\n",
                encoding="utf-8",
            )
            u_json_code, u_out_json = _run_cli(
                ["--project", str(unborn), "--home", str(home), "context", "snapshot", "--format", "json"]
            )
            u_md_code, u_out_md = _run_cli(
                ["--project", str(unborn), "--home", str(home), "context", "snapshot", "--format", "markdown"]
            )
            self.assertEqual(u_json_code, 0)
            self.assertEqual(u_md_code, 0)
            self.assertNotIn("unborn_marker", u_out_json)
            self.assertNotIn("unborn_marker", u_out_md)
            self.assertEqual(json.loads(u_out_json)["branch"], "unborn:TOKEN=[REDACTED]")

    def test_git_dir_override_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td) / "repo"
            home = Path(td) / "home"
            home.mkdir()
            _init_repo(repo)
            with mock.patch.dict(os.environ, {"GIT_DIR": str(repo / ".git")}):
                code, out = _run_cli(
                    ["--project", str(repo), "--home", str(home), "context", "snapshot"]
                )
            self.assertEqual(code, 4)
            self.assertEqual(json.loads(out)["reason"], "context_read_failed")


class InitProjectOptInTests(unittest.TestCase):
    def test_init_project_skips_registry_by_default_and_creates_opt_in(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td) / "sample-app"
            proj.mkdir()

            res_default = init_project(proj, accelerator_root=REPO_ROOT)
            self.assertEqual(res_default["decisions_action"], "skipped")
            reg_path = proj / "docs" / "context" / "decisions.json"
            self.assertFalse(reg_path.exists())

            res_optin = init_project(proj, accelerator_root=REPO_ROOT, with_context_registry=True)
            self.assertEqual(res_optin["decisions_action"], "created")
            self.assertTrue(reg_path.is_file())
            payload = json.loads(reg_path.read_text(encoding="utf-8"))
            validate_decision_registry(payload)

            custom = _sample_registry()
            reg_path.write_text(json.dumps(custom), encoding="utf-8")
            res_second = init_project(proj, accelerator_root=REPO_ROOT, with_context_registry=True)
            self.assertEqual(res_second["decisions_action"], "preserved_existing")
            self.assertEqual(json.loads(reg_path.read_text(encoding="utf-8")), custom)


if __name__ == "__main__":
    unittest.main()
