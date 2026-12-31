"""Synthetic GitHub REST evidence and real loopback TLS, with no live profiles."""

import copy
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler
import io
import json
import os
import subprocess
import tempfile
import threading
import unittest
from contextlib import contextmanager, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from orchestrator import github_live as live
from orchestrator import github_qualification as lab
from orchestrator import github_read as api
from orchestrator.cli import main, parser


class ContractTests(unittest.TestCase):
    def reject(self, route, change, reason):
        docs = lab.documents()
        change(docs[route])
        with self.assertRaisesRegex(api.Denied, reason):
            api.verify(docs.__getitem__)

    def test_private_destination_bound_to_id(self):
        for key, value in (("id", 102), ("id", 101.0), ("full_name", "other/project"),
                           ("private", 1), ("visibility", "public"), ("visibility", "internal"),
                           ("archived", True), ("disabled", True), ("fork", True)):
            with self.subTest(field=key):
                self.reject(api.ROOT, lambda obj: obj.update({key: value}), "repository_denied")

    def test_ref_and_commit_mismatch(self):
        self.reject(api.SOURCE_REF, lambda obj: obj["object"].update(type="tag"), "reference_mismatch")
        self.reject(api.BASE_REF, lambda obj: obj.update(ref="refs/heads/other"), "reference_mismatch")
        self.reject(api.COMMIT, lambda obj: obj.update(sha="0000"), "commit_mismatch")

    def test_pr_binding(self):
        for change in (dict(number=19), dict(merged=False), dict(state="open"), dict(merged=1)):
            self.reject(api.PULL, lambda obj: obj.update(change), "pr_unverified")
        self.reject(api.PULL, lambda obj: obj.update(merged_at=None), "merge_time_invalid")
        for key in ("head", "base"):
            self.reject(api.PULL, lambda obj: obj[key]["repo"].update(id=999), "repository_denied")
            self.reject(api.PULL, lambda obj: obj[key].update(sha=api.TIP if key == "head" else api.HEAD),
                        "pr_branch_mismatch")
            self.reject(api.PULL, lambda obj: obj[key].update(ref="other"), "pr_branch_mismatch")

    def test_ancestry(self):
        self.reject(api.COMPARE, lambda obj: obj.update(status="diverged"), "history_diverged")
        self.reject(api.COMPARE, lambda obj: obj.update(behind_by=1), "history_diverged")
        self.reject(api.COMPARE, lambda obj: obj["merge_base_commit"].update(sha=api.TIP),
                    "ancestry_unverified")

    def test_merge_and_final_tip(self):
        self.reject(api.PULL, lambda obj: obj.update(merge_commit_sha=None), "merge_commit_mismatch")
        self.reject(api.COMPARE, lambda obj: obj["commits"].pop(), "incomplete_history")
        self.reject(api.COMPARE, lambda obj: obj["commits"][-1].update(sha=api.HEAD), "incomplete_history")
        self.reject(api.COMPARE, lambda obj: obj.update(total_commits=8), "incomplete_history")
        self.reject(api.COMPARE, lambda obj: obj["commits"][1]["parents"].pop(), "parent_mismatch")
        self.reject(api.COMPARE, lambda obj: obj["commits"][-1].update(parents=[]), "parent_mismatch")

    def test_late_transfer_or_ref_change(self):
        for target in (api.ROOT, api.SOURCE_REF, api.BASE_REF):
            seen = set()

            def fetch(route):
                if route == target and route in seen:
                    return {}
                seen.add(route)
                return lab.documents()[route]

            with self.assertRaises(api.Denied):
                api.verify(fetch)

    def test_no_endpoint_or_credential_arguments(self):
        for arg in ("--host", "--url", "--token", "--insecure", "--apply"):
            with patch("sys.stderr", io.StringIO()), self.assertRaises(SystemExit):
                parser().parse_args(["github", "qualify", arg])

    def test_version_gate(self):
        with patch.object(lab, "binary", return_value="fixture"), patch("subprocess.run") as run:
            run.return_value = subprocess.CompletedProcess([], 0, stdout=b"curl 8.2.1")
            self.assertEqual(lab.qualify()["reason"], "curl_too_old")

    def test_no_empty_auth(self):
        with patch("subprocess.Popen") as spawn:
            for env in ({}, {"E_AI_FIXTURE_AUTH": ""}, {"E_AI_FIXTURE_AUTH": "unexpected"}):
                with self.assertRaisesRegex(api.Denied, "fixture_auth_required"):
                    lab.bounded([], env, Path.cwd())
            spawn.assert_not_called()

    def test_ambient_environment_excluded(self):
        with patch.dict(os.environ, {"CURL_CA_BUNDLE": "PRIVATE", "HTTPS_PROXY": "PRIVATE",
                                     "E_AI_FIXTURE_AUTH": "PRIVATE", "SSLKEYLOGFILE": "PRIVATE"}), \
                patch.object(lab, "bounded", return_value=b'{}\n200\napplication/json\n0') as bounded:
            lab.get(1234, Path("synthetic.crt"), api.ROOT)
            argv, env, _ = bounded.call_args.args
            self.assertEqual(argv[1], "-q")
            self.assertIn("--no-location", argv)
            self.assertNotIn("PRIVATE", str(env))
            self.assertNotIn(lab.SAMPLE, str(argv))
            self.assertEqual(argv[-1], "https://127.0.0.1:1234" + api.ROOT)
            self.assertEqual(argv[argv.index("--request") + 1], "GET")
            with self.assertRaisesRegex(api.Denied, "invalid_fixture"):
                lab.get(1234, Path("synthetic.crt"), "https://example.invalid")

    def test_bounded_reader(self):
        with patch("subprocess.Popen") as spawn:
            process = spawn.return_value.__enter__.return_value
            process.stdout = io.BytesIO(b"x" * (lab.LIMIT * 2))
            with self.assertRaisesRegex(api.Denied, "response_too_large"):
                lab.bounded([], {"E_AI_FIXTURE_AUTH": lab.SAMPLE}, Path.cwd())
            self.assertEqual(process.stdout.tell(), lab.LIMIT + 257)

    def test_sanitized_failure(self):
        with patch.object(lab, "check_curl", side_effect=subprocess.TimeoutExpired("PRIVATE", 1)), \
                redirect_stdout(io.StringIO()) as output:
            self.assertEqual(main(["github", "qualify"]), 3)
        self.assertNotIn("PRIVATE", output.getvalue())
        self.assertFalse(json.loads(output.getvalue())["github_verified"])


class LoopbackTests(unittest.TestCase):
    def test_real_tls_and_redirect_matrix(self):
        with patch("orchestrator.cli.Store", side_effect=AssertionError), \
                patch("orchestrator.cli.Worktree.find", side_effect=AssertionError), \
                redirect_stdout(io.StringIO()) as result:
            code = main(["github", "qualify"])
        self.assertEqual(code, 0, result.getvalue())
        evidence = json.loads(result.getvalue())
        self.assertEqual(evidence["verified_reads"], 9)
        self.assertEqual(evidence["redirects_blocked"], 15)
        self.assertEqual(evidence["redirected_requests"], 0)
        self.assertFalse(evidence["github_verified"] or evidence["authorized"])
        self.assertNotIn(lab.SAMPLE, result.getvalue())

    def test_untrusted_certificate_and_errors(self):
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            context, cert = lab.certificate(Path(a).resolve())
            _, other = lab.certificate(Path(b).resolve())
            with lab.server(context) as server:
                port = server.server_address[1]
                with self.assertRaisesRegex(api.Denied, "transport_failed"):
                    lab.get(port, other, api.ROOT)
                self.assertEqual(server.hits, 0)
                for n, code in enumerate((401, 403, 404, 429, 500, 503), 1):
                    server.code = code
                    server.body = b"PRIVATE"
                    with self.assertRaisesRegex(api.Denied, "http_denied"):
                        lab.get(port, cert, api.ROOT)
                    self.assertEqual(server.hits, n)
                server.code = 200
                for data in (b"PRIVATE", b'{"id":1,"id":2}', b"[]"):
                    server.body = data
                    with self.assertRaises(api.Denied):
                        lab.get(port, cert, api.ROOT)
                server.unbounded = True
                server.body = b"x" * (lab.LIMIT + 4096)
                with self.assertRaises(api.Denied):
                    lab.get(port, cert, api.ROOT)


SYNTH_REPO = "synthetic-example/private-fixture"
SYNTH_REPO_ID = 202
SYNTH_PR = 12
SYNTH_SOURCE = "fix/synthetic-topic"
SYNTH_BASE = "main"
SYNTH_TOKEN = "ghs_syntheticOnlyInstallationTokenValue01"
SYNTH_NOW = datetime(2026, 12, 30, 12, 0, 0, tzinfo=timezone.utc)
SYNTH_EXPIRES = (SYNTH_NOW + timedelta(minutes=30)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ro_perms() -> dict:
    return {"pull": True, "push": False, "admin": False, "maintain": False, "triage": False}


def _synth_repo(perms: dict | None = None) -> dict:
    doc = {
        "id": SYNTH_REPO_ID,
        "full_name": SYNTH_REPO,
        "private": True,
        "visibility": "private",
        "archived": False,
        "disabled": False,
        "fork": False,
    }
    if perms is not None:
        doc["permissions"] = dict(perms)
    return doc


def _synth_docs(
    *,
    source_branch: str = SYNTH_SOURCE,
    base_branch: str = SYNTH_BASE,
    source_sha: str = "1" * 40,
    pr_base_sha: str = "2" * 40,
    merge_sha: str = "3" * 40,
    tip_sha: str | None = None,
    topology: str = "merge_at_tip",
) -> tuple[api.TargetSpec, dict]:
    if tip_sha is None:
        tip_sha = merge_sha if topology == "merge_at_tip" else "4" * 40
    target = api.validate_target(
        SYNTH_REPO,
        SYNTH_REPO_ID,
        SYNTH_PR,
        source_branch,
        base_branch,
        source_sha,
        tip_sha,
    )
    repo_ro = _synth_repo(_ro_perms())
    repo_basic = _synth_repo()
    if topology == "merge_at_tip":
        commits = [{"sha": tip_sha, "parents": [{"sha": pr_base_sha}, {"sha": source_sha}]}]
    else:
        commits = [
            {"sha": pr_base_sha, "parents": []},
            {"sha": merge_sha, "parents": [{"sha": pr_base_sha}, {"sha": source_sha}]},
            {"sha": tip_sha, "parents": [{"sha": merge_sha}]},
        ]
    docs = {
        api.INSTALLATION_REPOS: {
            "total_count": 1,
            "repository_selection": "selected",
            "repositories": [copy.deepcopy(repo_ro)],
        },
        target.repo_route: copy.deepcopy(repo_ro),
        target.source_ref_route: {
            "ref": f"refs/heads/{source_branch}",
            "object": {"type": "commit", "sha": source_sha},
        },
        target.base_ref_route: {
            "ref": f"refs/heads/{base_branch}",
            "object": {"type": "commit", "sha": tip_sha},
        },
        target.commit_route: {"sha": source_sha},
        target.pull_route: {
            "number": SYNTH_PR,
            "state": "closed",
            "merged": True,
            "merged_at": "2026-12-30T11:30:00Z",
            "merge_commit_sha": merge_sha,
            "head": {"ref": source_branch, "sha": source_sha, "repo": copy.deepcopy(repo_basic)},
            "base": {"ref": base_branch, "sha": pr_base_sha, "repo": copy.deepcopy(repo_basic)},
        },
        target.compare_route: {
            "status": "ahead",
            "behind_by": 0,
            "ahead_by": len(commits),
            "total_commits": len(commits),
            "base_commit": {"sha": source_sha},
            "merge_base_commit": {"sha": source_sha},
            "commits": commits,
        },
    }
    return target, docs


def _auth_payload(**overrides) -> bytes:
    payload = {
        "provider": "local-app-issuer",
        "token": SYNTH_TOKEN,
        "token_type": "installation",
        "repository": SYNTH_REPO,
        "repository_id": SYNTH_REPO_ID,
        "permissions": dict(live.REQUIRED_PERMISSIONS),
        "expires_at": SYNTH_EXPIRES,
    }
    payload.update(overrides)
    return json.dumps(payload).encode("utf-8")


def _clean_git_env() -> dict:
    env = dict(os.environ)
    for key in list(env):
        if key.startswith("GIT_"):
            del env[key]
    env["GIT_TERMINAL_PROMPT"] = "0"
    return env


def _git_cmd(cwd: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(cwd), *args],
        env=_clean_git_env(),
        check=True,
        capture_output=True,
        encoding="utf-8",
        timeout=15,
    )
    return result.stdout.strip()


def _commit(repo: Path, filename: str, content: str, message: str) -> str:
    (repo / filename).write_text(content, encoding="utf-8")
    _git_cmd(repo, "add", filename)
    _git_cmd(
        repo,
        "-c",
        "user.name=Synthetic",
        "-c",
        "user.email=synthetic@example.invalid",
        "-c",
        "commit.gpgsign=false",
        "commit",
        "-m",
        message,
    )
    return _git_cmd(repo, "rev-parse", "HEAD")


def _make_git_fixture(
    root: Path,
    *,
    source_branch: str = SYNTH_SOURCE,
    topology: str = "merge_at_tip",
    remote_url: str = f"https://github.com/{SYNTH_REPO}.git",
) -> dict:
    _git_cmd(root, "init", "-b", SYNTH_BASE)
    _git_cmd(root, "remote", "add", "origin", remote_url)
    root_sha = _commit(root, "base.txt", "initial\n", "initial base")
    if topology == "merge_at_tip":
        pr_base_sha = _commit(root, "main-only.txt", "advance\n", "advance base")
        _git_cmd(root, "checkout", "-b", source_branch)
        source_sha = _commit(root, "topic.txt", "topic\n", "topic commit")
        _git_cmd(root, "checkout", SYNTH_BASE)
    else:
        _git_cmd(root, "checkout", "-b", source_branch)
        source_sha = _commit(root, "topic.txt", "topic\n", "topic commit")
        _git_cmd(root, "checkout", SYNTH_BASE)
        pr_base_sha = _commit(root, "main-only.txt", "advance\n", "advance base")
    if topology == "squash":
        _git_cmd(
            root,
            "-c",
            "user.name=Synthetic",
            "-c",
            "user.email=synthetic@example.invalid",
            "-c",
            "commit.gpgsign=false",
            "merge",
            "--squash",
            source_branch,
        )
        _git_cmd(
            root,
            "-c",
            "user.name=Synthetic",
            "-c",
            "user.email=synthetic@example.invalid",
            "-c",
            "commit.gpgsign=false",
            "commit",
            "-m",
            "squash merge",
        )
        merge_sha = _git_cmd(root, "rev-parse", "HEAD")
        tip_sha = merge_sha
    elif topology == "merge_at_tip":
        _git_cmd(
            root,
            "-c",
            "user.name=Synthetic",
            "-c",
            "user.email=synthetic@example.invalid",
            "-c",
            "commit.gpgsign=false",
            "merge",
            "--no-ff",
            source_branch,
            "-m",
            "merge topic",
        )
        merge_sha = _git_cmd(root, "rev-parse", "HEAD")
        tip_sha = merge_sha
    elif topology == "merge_plus_one":
        _git_cmd(
            root,
            "-c",
            "user.name=Synthetic",
            "-c",
            "user.email=synthetic@example.invalid",
            "-c",
            "commit.gpgsign=false",
            "merge",
            "--no-ff",
            source_branch,
            "-m",
            "merge topic",
        )
        merge_sha = _git_cmd(root, "rev-parse", "HEAD")
        tip_sha = _commit(root, "followup.txt", "after\n", "follow up")
    elif topology == "merge_plus_two":
        _git_cmd(
            root,
            "-c",
            "user.name=Synthetic",
            "-c",
            "user.email=synthetic@example.invalid",
            "-c",
            "commit.gpgsign=false",
            "merge",
            "--no-ff",
            source_branch,
            "-m",
            "merge topic",
        )
        merge_sha = _git_cmd(root, "rev-parse", "HEAD")
        _commit(root, "followup1.txt", "one\n", "follow up 1")
        tip_sha = _commit(root, "followup2.txt", "two\n", "follow up 2")
    else:
        raise ValueError(topology)
    return {
        "root_sha": root_sha,
        "source_sha": source_sha,
        "pr_base_sha": pr_base_sha,
        "merge_sha": merge_sha,
        "tip_sha": tip_sha,
    }


class MergeAtTipAndScopeContractTests(unittest.TestCase):
    def test_verify_target_merge_at_tip_and_merge_plus_one(self):
        for topo in ("merge_at_tip", "merge_plus_one"):
            with self.subTest(topology=topo):
                target, docs = _synth_docs(topology=topo)
                self.assertIn("/heads/fix/synthetic-topic", target.source_ref_route)
                result = api.verify_target(target, docs.__getitem__)
                self.assertEqual(result["topology"], topo)
                self.assertEqual(result["verified_reads"], 11)

    def test_installation_scope_rejections(self):
        cases = [
            lambda d: d.update(repository_selection="all"),
            lambda d: d.update(total_count=2),
            lambda d: d.update(total_count=0),
            lambda d: d.update(total_count=True),
            lambda d: d.update(repositories=[]),
            lambda d: d["repositories"].append(copy.deepcopy(d["repositories"][0])),
            lambda d: d["repositories"][0].update(id=999),
            lambda d: d["repositories"][0].update(full_name="other/repo"),
            lambda d: d["repositories"][0].update(private=False),
            lambda d: d["repositories"][0].update(visibility="public"),
            lambda d: d["repositories"][0].update(archived=True),
            lambda d: d["repositories"][0].update(fork=True),
        ]
        for idx, mutate in enumerate(cases):
            with self.subTest(case=idx):
                target, docs = _synth_docs()
                mutate(docs[api.INSTALLATION_REPOS])
                with self.assertRaises(api.Denied):
                    api.verify_target(target, docs.__getitem__)

    def test_repo_permissions_do_not_substitute_for_app_token_permissions(self):
        for permissions in (
            None,
            {"pull": True, "push": False, "admin": True, "maintain": False, "triage": False},
            {"contents": "read", "metadata": "read", "pull_requests": "read"},
        ):
            with self.subTest(permissions=permissions):
                target, docs = _synth_docs(topology="merge_at_tip")
                docs[target.repo_route]["permissions"] = permissions
                docs[api.INSTALLATION_REPOS]["repositories"][0]["permissions"] = permissions
                self.assertEqual(api.verify_target(target, docs.__getitem__)["topology"], "merge_at_tip")

    def test_merge_at_tip_negative_topologies(self):
        # Squash (1 parent)
        target, docs = _synth_docs(topology="merge_at_tip")
        docs[target.compare_route]["commits"][0]["parents"] = [{"sha": "2" * 40}]
        with self.assertRaisesRegex(api.Denied, "parent_mismatch"):
            api.verify_target(target, docs.__getitem__)

        # Octopus (3 parents)
        target, docs = _synth_docs(topology="merge_at_tip")
        docs[target.compare_route]["commits"][0]["parents"].append({"sha": "5" * 40})
        with self.assertRaisesRegex(api.Denied, "parent_mismatch"):
            api.verify_target(target, docs.__getitem__)

        # Swapped parent order
        target, docs = _synth_docs(topology="merge_at_tip")
        docs[target.compare_route]["commits"][0]["parents"].reverse()
        with self.assertRaisesRegex(api.Denied, "parent_mismatch"):
            api.verify_target(target, docs.__getitem__)

        # Extra commit on base (2-commit compare with merge == tip)
        target, docs = _synth_docs(topology="merge_at_tip")
        docs[target.compare_route]["commits"].insert(0, {"sha": "2" * 40, "parents": []})
        docs[target.compare_route].update(ahead_by=2, total_commits=2)
        with self.assertRaisesRegex(api.Denied, "unsupported_topology"):
            api.verify_target(target, docs.__getitem__)

        # Incomplete comparison
        target, docs = _synth_docs(topology="merge_at_tip")
        docs[target.compare_route].update(ahead_by=2, total_commits=2)
        with self.assertRaisesRegex(api.Denied, "incomplete_history"):
            api.verify_target(target, docs.__getitem__)

        # Wrong merge_commit_sha
        target, docs = _synth_docs(topology="merge_at_tip")
        docs[target.pull_route]["merge_commit_sha"] = "9" * 40
        with self.assertRaisesRegex(api.Denied, "unsupported_topology"):
            api.verify_target(target, docs.__getitem__)

        # Fast-forward (head == tip)
        with self.assertRaisesRegex(api.Denied, "unsupported_topology"):
            api.validate_target(
                SYNTH_REPO, SYNTH_REPO_ID, SYNTH_PR, SYNTH_SOURCE, SYNTH_BASE, "1" * 40, "1" * 40
            )

        # Wrong merge_base_commit
        target, docs = _synth_docs(topology="merge_at_tip")
        docs[target.compare_route]["merge_base_commit"]["sha"] = "2" * 40
        with self.assertRaisesRegex(api.Denied, "ancestry_unverified"):
            api.verify_target(target, docs.__getitem__)

        # Diverged / behind_by > 0
        target, docs = _synth_docs(topology="merge_at_tip")
        docs[target.compare_route]["behind_by"] = 1
        with self.assertRaisesRegex(api.Denied, "history_diverged"):
            api.verify_target(target, docs.__getitem__)

        target, docs = _synth_docs(topology="merge_at_tip")
        docs[target.compare_route]["status"] = "diverged"
        with self.assertRaisesRegex(api.Denied, "history_diverged"):
            api.verify_target(target, docs.__getitem__)

    def test_late_drift_detected(self):
        target, _ = _synth_docs(topology="merge_at_tip")
        drifts = [
            (target.source_ref_route, lambda d: d["object"].update(sha="9" * 40)),
            (target.base_ref_route, lambda d: d["object"].update(sha="9" * 40)),
            (target.repo_route, lambda d: d.update(id=999)),
            (target.repo_route, lambda d: d.update(visibility="public")),
            (api.INSTALLATION_REPOS, lambda d: d.update(total_count=2)),
        ]
        for route, mutate in drifts:
            with self.subTest(route=route):
                t, docs = _synth_docs(topology="merge_at_tip")
                seen = set()

                def fetch(path):
                    doc = copy.deepcopy(docs[path])
                    if path == route and path in seen:
                        mutate(doc)
                    seen.add(path)
                    return doc

                with self.assertRaises(api.Denied):
                    api.verify_target(t, fetch)


class ExternalAuthTests(unittest.TestCase):
    def test_valid_envelope_and_redacted_repr(self):
        auth = live.parse_auth_envelope(
            _auth_payload(), expected_repo=SYNTH_REPO, expected_repo_id=SYNTH_REPO_ID, now=SYNTH_NOW
        )
        self.assertEqual(auth.provider, "local-app-issuer")
        self.assertNotIn(SYNTH_TOKEN, repr(auth))

    def test_stdin_rejects_tty_and_oversize(self):
        class TtyStream(io.BytesIO):
            def isatty(self):
                return True

        with self.assertRaisesRegex(api.Denied, "auth_stdin_required"):
            live.read_auth_stdin(
                TtyStream(_auth_payload()),
                expected_repo=SYNTH_REPO,
                expected_repo_id=SYNTH_REPO_ID,
                now=SYNTH_NOW,
            )
        with self.assertRaisesRegex(api.Denied, "auth_invalid"):
            live.read_auth_stdin(
                io.BytesIO(b" " * (live.MAX_AUTH_BYTES + 1)),
                expected_repo=SYNTH_REPO,
                expected_repo_id=SYNTH_REPO_ID,
                now=SYNTH_NOW,
            )

    def test_invalid_envelopes(self):
        bad_raw = [
            b"",
            b'{"provider":"a","provider":"b"}',
            json.dumps({"provider": "local-app-issuer"}).encode("utf-8"),
            json.dumps(
                {**json.loads(_auth_payload().decode("utf-8")), "extra": True}
            ).encode("utf-8"),
        ]
        for raw in bad_raw:
            with self.subTest(raw=raw[:30]), self.assertRaisesRegex(api.Denied, "auth_invalid"):
                live.parse_auth_envelope(
                    raw, expected_repo=SYNTH_REPO, expected_repo_id=SYNTH_REPO_ID, now=SYNTH_NOW
                )

        field_cases = [
            ({"provider": "gh"}, "auth_provider_denied"),
            ({"provider": "connector"}, "auth_provider_denied"),
            ({"provider": "ambient"}, "auth_provider_denied"),
            ({"provider": "pat"}, "auth_provider_denied"),
            ({"provider": "BAD PROVIDER"}, "auth_provider_denied"),
            ({"token_type": "pat"}, "auth_token_type_denied"),
            ({"token": "short"}, "auth_token_invalid"),
            ({"token": "valid_token_with space_123"}, "auth_token_invalid"),
            ({"token": "valid_token_with\r\n_123"}, "auth_token_invalid"),
            ({"repository": "other/repo"}, "auth_scope_mismatch"),
            ({"repository_id": 999}, "auth_scope_mismatch"),
            ({"permissions": {"contents": "write", "metadata": "read", "pull_requests": "read"}}, "auth_permissions_denied"),
            ({"permissions": {"contents": "read", "metadata": "read"}}, "auth_permissions_denied"),
            ({"permissions": {**live.REQUIRED_PERMISSIONS, "issues": "write"}}, "auth_permissions_denied"),
            ({"expires_at": "not-a-date"}, "auth_expiry_invalid"),
            ({"expires_at": (SYNTH_NOW - timedelta(seconds=1)).strftime("%Y-%m-%dT%H:%M:%SZ")}, "auth_expired"),
            ({"expires_at": (SYNTH_NOW + timedelta(seconds=3601)).strftime("%Y-%m-%dT%H:%M:%SZ")}, "auth_ttl_excessive"),
        ]
        for override, reason in field_cases:
            with self.subTest(override=override):
                with self.assertRaisesRegex(api.Denied, reason):
                    live.parse_auth_envelope(
                        _auth_payload(**override),
                        expected_repo=SYNTH_REPO,
                        expected_repo_id=SYNTH_REPO_ID,
                        now=SYNTH_NOW,
                    )


class FixedTransportTests(unittest.TestCase):
    def test_build_curl_argv_fixed_host_and_hardening(self):
        target, _ = _synth_docs()
        with patch.object(live, "binary", return_value="curl-fixture"):
            argv = live.build_curl_argv(target.repo_route)
        self.assertEqual(argv[1], "-q")
        self.assertEqual(argv[argv.index("--proto") + 1], "=https")
        self.assertIn("--no-location", argv)
        self.assertEqual(argv[argv.index("--max-redirs") + 1], "0")
        self.assertEqual(argv[argv.index("--noproxy") + 1], "*")
        self.assertEqual(argv[argv.index("--retry") + 1], "0")
        self.assertEqual(argv[argv.index("--request") + 1], "GET")
        self.assertEqual(argv[argv.index("--variable") + 1], "%" + live.AUTH_ENV_KEY)
        self.assertIn("--expand-header", argv)
        self.assertEqual(argv[-1], live.BASE_URL + target.repo_route)
        for forbidden in ("--cacert", "--insecure", "-k", SYNTH_TOKEN):
            self.assertNotIn(forbidden, argv)

    def test_validate_api_route_rejects_traversal_and_urls(self):
        allowed = (api.INSTALLATION_REPOS, "/repos/synthetic-example/private-fixture")
        self.assertEqual(live.validate_api_route(api.INSTALLATION_REPOS, allowed), api.INSTALLATION_REPOS)
        bad_routes = [
            "/repos/other/repo",
            "/repos/a/../b",
            "/repos/a/%2e%2e/b",
            "/repos/a/%2f/b",
            "//api.github.com/repos/a/b",
            "/repos/a@b/c",
            "/repos/a#frag",
            "/repos/a b",
            "https://api.github.com/repos/synthetic-example/private-fixture",
        ]
        for route in bad_routes:
            with self.subTest(route=route):
                with self.assertRaisesRegex(api.Denied, "invalid_route"):
                    live.validate_api_route(route, allowed + (route,) if route != "/repos/other/repo" else allowed)

    def test_bounded_curl_environment_expiry_and_size(self):
        auth = live.parse_auth_envelope(
            _auth_payload(), expected_repo=SYNTH_REPO, expected_repo_id=SYNTH_REPO_ID, now=SYNTH_NOW
        )
        expired_now = lambda: SYNTH_NOW + timedelta(hours=2)
        with patch("subprocess.Popen") as spawn:
            with self.assertRaisesRegex(api.Denied, "auth_expired"):
                live.bounded_curl(["curl"], auth, Path.cwd(), now=expired_now)
            spawn.assert_not_called()

        with patch.dict(
            os.environ,
            {
                "GITHUB_TOKEN": "LEAK",
                "GH_TOKEN": "LEAK",
                "CURL_CA_BUNDLE": "LEAK",
                "HTTPS_PROXY": "LEAK",
                "SSLKEYLOGFILE": "LEAK",
            },
        ), patch("subprocess.Popen") as spawn:
            proc = spawn.return_value.__enter__.return_value
            proc.stdout = io.BytesIO(b'{"ok":true}\n200\napplication/json\n0\n\n')
            proc.wait.return_value = 0
            proc.poll.return_value = 0
            live.bounded_curl(["curl"], auth, Path.cwd(), now=lambda: SYNTH_NOW)
            env = spawn.call_args.kwargs["env"]
            self.assertNotIn("LEAK", str(env))
            self.assertEqual(env[live.AUTH_ENV_KEY], SYNTH_TOKEN)

        with patch("subprocess.Popen") as spawn:
            proc = spawn.return_value.__enter__.return_value
            proc.stdout = io.BytesIO(b"x" * (lab.LIMIT + 5000))
            proc.poll.return_value = 0
            with self.assertRaisesRegex(api.Denied, "response_too_large"):
                live.bounded_curl(["curl"], auth, Path.cwd(), now=lambda: SYNTH_NOW)

    def test_parse_curl_output_checks(self):
        pretty = json.dumps({"ok": True}, indent=2).encode("utf-8")
        ok = pretty + b"\n200\napplication/json; charset=utf-8\n0\n\n"
        self.assertEqual(live.parse_curl_output(ok), {"ok": True})

        for code in (b"301", b"302", b"303", b"307", b"308"):
            with self.assertRaisesRegex(api.Denied, "redirect_denied"):
                live.parse_curl_output(b"{}\n" + code + b"\napplication/json\n0\n\n")
        with self.assertRaisesRegex(api.Denied, "redirect_denied"):
            live.parse_curl_output(b"{}\n200\napplication/json\n1\n\n")
        for code in (b"401", b"403", b"404", b"429", b"500"):
            with self.assertRaisesRegex(api.Denied, "http_denied"):
                live.parse_curl_output(b"{}\n" + code + b"\napplication/json\n0\n\n")
        with self.assertRaisesRegex(api.Denied, "invalid_content_type"):
            live.parse_curl_output(b"{}\n200\ntext/html\n0\n\n")
        with self.assertRaisesRegex(api.Denied, "broad_token_scope"):
            live.parse_curl_output(b"{}\n200\napplication/json\n0\nrepo, read:org\n")
        with self.assertRaisesRegex(api.Denied, "incomplete_history"):
            live.parse_curl_output(
                b'{}\n200\napplication/json\n0\n\n<https://api.github.com/next>; rel="next"',
                forbid_next_page=True,
                pagination_reason="incomplete_history",
            )
        with self.assertRaisesRegex(api.Denied, "response_too_large"):
            live.parse_curl_output(b"x" * (lab.LIMIT + 1) + b"\n200\napplication/json\n0\n\n")
        with self.assertRaisesRegex(api.Denied, "invalid_json"):
            live.parse_curl_output(b'{"a":1,"a":2}\n200\napplication/json\n0\n\n')
        with self.assertRaisesRegex(api.Denied, "invalid_json"):
            live.parse_curl_output(b"[]\n200\napplication/json\n0\n\n")


class LocalGitBindingTests(unittest.TestCase):
    def test_parse_github_remote_positive_and_negative(self):
        for url in (
            f"https://github.com/{SYNTH_REPO}",
            f"https://github.com/{SYNTH_REPO}.git",
            f"git@github.com:{SYNTH_REPO}",
            f"git@github.com:{SYNTH_REPO}.git",
            f"ssh://git@github.com/{SYNTH_REPO}.git",
        ):
            with self.subTest(url=url):
                self.assertEqual(live.parse_github_remote(url), tuple(SYNTH_REPO.split("/")))

        for url in (
            f"http://github.com/{SYNTH_REPO}.git",
            f"https://evil.example/{SYNTH_REPO}.git",
            f"https://github.com.evil.example/{SYNTH_REPO}.git",
            f"https://user:pass@github.com/{SYNTH_REPO}.git",
            f"https://github.com:443/{SYNTH_REPO}.git",
            f"https://github.com/{SYNTH_REPO}.git.git",
            "/local/bare/repo.git",
        ):
            with self.subTest(url=url), self.assertRaisesRegex(api.Denied, "remote_mismatch"):
                live.parse_github_remote(url)

    def test_verify_live_end_to_end_both_topologies(self):
        for topo, branch in (("merge_at_tip", SYNTH_SOURCE), ("merge_plus_one", "topic")):
            with self.subTest(topology=topo), tempfile.TemporaryDirectory() as td:
                repo_dir = Path(td)
                shas = _make_git_fixture(repo_dir, source_branch=branch, topology=topo)
                _, docs = _synth_docs(
                    source_branch=branch,
                    source_sha=shas["source_sha"],
                    pr_base_sha=shas["pr_base_sha"],
                    merge_sha=shas["merge_sha"],
                    tip_sha=shas["tip_sha"],
                    topology=topo,
                )
                result = live.verify_live(
                    repo_dir,
                    repo=SYNTH_REPO,
                    repo_id=SYNTH_REPO_ID,
                    pr_number=SYNTH_PR,
                    source_branch=branch,
                    base_branch=SYNTH_BASE,
                    auth_stream=io.BytesIO(_auth_payload()),
                    fetcher=docs.__getitem__,
                    now=lambda: SYNTH_NOW,
                )
                self.assertEqual(result["status"], "verified_read_only")
                self.assertTrue(result["github_verified"])
                self.assertTrue(result["local_git_bound"])
                self.assertTrue(result["single_repo_read_only_verified"])
                self.assertEqual(result["topology"], topo)
                self.assertEqual(result["verified_reads"], 11)
                self.assertFalse(result["authorized"])
                self.assertFalse(result["lifecycle_clearance"])
                self.assertFalse(result["bridge_enabled"])
                self.assertNotIn(SYNTH_TOKEN, json.dumps(result))

    def test_local_binding_and_graph_rejections(self):
        # Wrong remote
        with tempfile.TemporaryDirectory() as td:
            repo_dir = Path(td)
            _make_git_fixture(repo_dir, remote_url="https://github.com/other/repo.git")
            with self.assertRaisesRegex(api.Denied, "remote_mismatch"):
                live.bind_local_git(
                    repo_dir, expected_repo=SYNTH_REPO, source_branch=SYNTH_SOURCE, base_branch=SYNTH_BASE
                )

        # insteadOf redirect mismatch
        with tempfile.TemporaryDirectory() as td:
            repo_dir = Path(td)
            _make_git_fixture(repo_dir)
            _git_cmd(repo_dir, "config", "url.https://evil.example/.insteadOf", "https://github.com/")
            with self.assertRaisesRegex(api.Denied, "remote_mismatch"):
                live.bind_local_git(
                    repo_dir, expected_repo=SYNTH_REPO, source_branch=SYNTH_SOURCE, base_branch=SYNTH_BASE
                )

        # Multiple remote URLs
        with tempfile.TemporaryDirectory() as td:
            repo_dir = Path(td)
            _make_git_fixture(repo_dir)
            _git_cmd(repo_dir, "remote", "set-url", "--add", "origin", f"https://github.com/{SYNTH_REPO}.git")
            with self.assertRaisesRegex(api.Denied, "remote_mismatch"):
                live.bind_local_git(
                    repo_dir, expected_repo=SYNTH_REPO, source_branch=SYNTH_SOURCE, base_branch=SYNTH_BASE
                )

        # Grafts file
        with tempfile.TemporaryDirectory() as td:
            repo_dir = Path(td)
            _make_git_fixture(repo_dir)
            grafts = repo_dir / ".git" / "info" / "grafts"
            grafts.parent.mkdir(parents=True, exist_ok=True)
            grafts.write_text("", encoding="utf-8")
            with self.assertRaisesRegex(api.Denied, "unverified_history"):
                live.bind_local_git(
                    repo_dir, expected_repo=SYNTH_REPO, source_branch=SYNTH_SOURCE, base_branch=SYNTH_BASE
                )

        # Replace refs
        with tempfile.TemporaryDirectory() as td:
            repo_dir = Path(td)
            shas = _make_git_fixture(repo_dir)
            _git_cmd(repo_dir, "replace", shas["source_sha"], shas["pr_base_sha"])
            with self.assertRaisesRegex(api.Denied, "unverified_history"):
                live.bind_local_git(
                    repo_dir, expected_repo=SYNTH_REPO, source_branch=SYNTH_SOURCE, base_branch=SYNTH_BASE
                )

        # Shallow marker
        with tempfile.TemporaryDirectory() as td:
            repo_dir = Path(td)
            shas = _make_git_fixture(repo_dir)
            (repo_dir / ".git" / "shallow").write_text(shas["root_sha"] + "\n", encoding="utf-8")
            with self.assertRaisesRegex(api.Denied, "shallow_repository"):
                live.bind_local_git(
                    repo_dir, expected_repo=SYNTH_REPO, source_branch=SYNTH_SOURCE, base_branch=SYNTH_BASE
                )

        # GIT_DIR override rejected
        with tempfile.TemporaryDirectory() as td:
            repo_dir = Path(td)
            _make_git_fixture(repo_dir)
            with patch.dict(os.environ, {"GIT_DIR": str(repo_dir / ".git")}):
                with self.assertRaisesRegex(api.Denied, "local_git_unavailable"):
                    live.bind_local_git(
                        repo_dir,
                        expected_repo=SYNTH_REPO,
                        source_branch=SYNTH_SOURCE,
                        base_branch=SYNTH_BASE,
                    )

        # Missing base ref and remote-tracking drift
        with tempfile.TemporaryDirectory() as td:
            repo_dir = Path(td)
            shas = _make_git_fixture(repo_dir)
            with self.assertRaisesRegex(api.Denied, "local_ref_missing"):
                live.bind_local_git(
                    repo_dir, expected_repo=SYNTH_REPO, source_branch=SYNTH_SOURCE, base_branch="missing"
                )
            _git_cmd(repo_dir, "update-ref", f"refs/remotes/origin/{SYNTH_BASE}", shas["pr_base_sha"])
            with self.assertRaisesRegex(api.Denied, "local_ref_drift"):
                live.bind_local_git(
                    repo_dir, expected_repo=SYNTH_REPO, source_branch=SYNTH_SOURCE, base_branch=SYNTH_BASE
                )

        # Squash merge rejected in local graph
        with tempfile.TemporaryDirectory() as td:
            repo_dir = Path(td)
            shas = _make_git_fixture(repo_dir, topology="squash")
            binding = live.bind_local_git(
                repo_dir, expected_repo=SYNTH_REPO, source_branch=SYNTH_SOURCE, base_branch=SYNTH_BASE
            )
            with self.assertRaisesRegex(api.Denied, "local_ancestry_mismatch"):
                live.verify_local_graph(
                    binding,
                    project=repo_dir,
                    topology="merge_at_tip",
                    pr_base_sha=shas["pr_base_sha"],
                    merge_commit_sha=shas["merge_sha"],
                )

        # Merge + 2 commits rejected in local graph
        with tempfile.TemporaryDirectory() as td:
            repo_dir = Path(td)
            shas = _make_git_fixture(repo_dir, topology="merge_plus_two")
            binding = live.bind_local_git(
                repo_dir, expected_repo=SYNTH_REPO, source_branch=SYNTH_SOURCE, base_branch=SYNTH_BASE
            )
            with self.assertRaisesRegex(api.Denied, "local_graph_mismatch"):
                live.verify_local_graph(
                    binding,
                    project=repo_dir,
                    topology="merge_plus_one",
                    pr_base_sha=shas["pr_base_sha"],
                    merge_commit_sha=shas["merge_sha"],
                )

        # Local drift between initial bind and final check
        with tempfile.TemporaryDirectory() as td:
            repo_dir = Path(td)
            shas = _make_git_fixture(repo_dir, topology="merge_at_tip")
            _, docs = _synth_docs(
                source_sha=shas["source_sha"],
                pr_base_sha=shas["pr_base_sha"],
                merge_sha=shas["merge_sha"],
                tip_sha=shas["tip_sha"],
                topology="merge_at_tip",
            )
            moved = False

            def drifting_fetch(route):
                nonlocal moved
                if not moved and "/compare/" in route:
                    moved = True
                    _commit(repo_dir, "drift.txt", "drift\n", "mid-check drift")
                return docs[route]

            result = live.verify_live(
                repo_dir,
                repo=SYNTH_REPO,
                repo_id=SYNTH_REPO_ID,
                pr_number=SYNTH_PR,
                source_branch=SYNTH_SOURCE,
                base_branch=SYNTH_BASE,
                auth_stream=io.BytesIO(_auth_payload()),
                fetcher=drifting_fetch,
                now=lambda: SYNTH_NOW,
            )
            self.assertEqual(result["status"], "blocked")
            self.assertEqual(result["reason"], "local_drift")

    def test_cli_verify_argument_restrictions_and_sanitized_block(self):
        base = [
            "github",
            "verify",
            "--repo",
            SYNTH_REPO,
            "--repo-id",
            str(SYNTH_REPO_ID),
            "--pr",
            str(SYNTH_PR),
            "--source",
            SYNTH_SOURCE,
            "--base",
            SYNTH_BASE,
            "--auth-stdin",
        ]
        for bad in ("--host", "--url", "--token", "--cacert", "--insecure", "--apply"):
            with patch("sys.stderr", io.StringIO()), self.assertRaises(SystemExit):
                parser().parse_args(base + [bad])
        with patch("sys.stderr", io.StringIO()), self.assertRaises(SystemExit):
            parser().parse_args(base[:-1])

        with tempfile.TemporaryDirectory() as td:
            repo_dir = Path(td)
            _make_git_fixture(repo_dir)
            fake_stdin = io.BytesIO(_auth_payload(provider="gh"))
            with patch("orchestrator.cli.Store", side_effect=AssertionError), patch(
                "orchestrator.cli.Worktree.find", side_effect=AssertionError
            ), patch("sys.stdin", fake_stdin), redirect_stdout(io.StringIO()) as out:
                code = main(["--project", str(repo_dir)] + base)
            self.assertEqual(code, 3)
            text = out.getvalue()
            self.assertNotIn(SYNTH_TOKEN, text)
            self.assertNotIn(str(repo_dir), text)
            self.assertEqual(json.loads(text)["reason"], "auth_provider_denied")


class _HeaderHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        body = b'{"total_count":1}'
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        for key, value in self.server.extra_headers.items():
            self.send_header(key, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@contextmanager
def _header_server(context):
    with lab.Server((lab.ADDRESS, 0), _HeaderHandler) as instance:
        instance.socket = context.wrap_socket(instance.socket, server_side=True)
        instance.extra_headers = {}
        worker = threading.Thread(target=instance.serve_forever, args=(0.05,), daemon=True)
        worker.start()
        try:
            yield instance
        finally:
            instance.shutdown()
            worker.join(timeout=2)


class LiveHeaderLoopbackTests(unittest.TestCase):
    def test_curl_header_extraction_for_oauth_scopes_and_link(self):
        with tempfile.TemporaryDirectory() as temp:
            context, cert = lab.certificate(Path(temp).resolve())
            with _header_server(context) as srv:
                port = srv.server_address[1]
                env = lab.environment()
                env[live.AUTH_ENV_KEY] = lab.SAMPLE
                argv = [
                    lab.binary("curl"),
                    "-q",
                    "--silent",
                    "--proto",
                    "=https",
                    "--no-location",
                    "--max-redirs",
                    "0",
                    "--noproxy",
                    "*",
                    "--retry",
                    "0",
                    "--request",
                    "GET",
                    "--cacert",
                    str(cert),
                    "--max-filesize",
                    str(lab.LIMIT),
                    "--max-time",
                    "5",
                    "--connect-timeout",
                    "2",
                    "--variable",
                    "%" + live.AUTH_ENV_KEY,
                    "--expand-header",
                    f"Authorization: Bearer {{{{{live.AUTH_ENV_KEY}}}}}",
                    "--header",
                    "Accept: application/vnd.github+json",
                    "--write-out",
                    live.WRITE_OUT,
                    "--url",
                    f"https://127.0.0.1:{port}{api.INSTALLATION_REPOS}",
                ]

                srv.extra_headers = {}
                raw = subprocess.run(
                    argv, cwd=cert.parent, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=10, check=True
                ).stdout
                self.assertEqual(
                    live.parse_curl_output(raw, forbid_next_page=True),
                    {"total_count": 1},
                )

                srv.extra_headers = {"X-OAuth-Scopes": "repo"}
                raw = subprocess.run(
                    argv, cwd=cert.parent, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=10, check=True
                ).stdout
                with self.assertRaisesRegex(api.Denied, "broad_token_scope"):
                    live.parse_curl_output(raw, forbid_next_page=True)

                srv.extra_headers = {"Link": '<https://127.0.0.1/next>; rel="next"'}
                raw = subprocess.run(
                    argv, cwd=cert.parent, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=10, check=True
                ).stdout
                with self.assertRaisesRegex(api.Denied, "incomplete_pagination"):
                    live.parse_curl_output(raw, forbid_next_page=True)
