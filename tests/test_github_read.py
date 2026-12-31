"""Synthetic GitHub REST evidence and real loopback TLS, with no live profiles."""

import io
import json
import os
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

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
