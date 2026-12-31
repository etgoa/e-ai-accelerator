"""Synthetic bridge contract, safety and recovery tests."""

import io
import json
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from dataclasses import replace
from unittest.mock import patch

from orchestrator.cli import main
from orchestrator.github_bridge import AUTHOR, TARGET, SCENARIOS, Simulation, fixtures, prepare, render


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.batch = prepare(fixtures(), 12)
        self.digest = self.batch.fingerprint()

    def simulate(self, scenario):
        return Simulation(self.batch, self.digest, scenario).exercise()

    def test_offline_cli(self):
        with patch("subprocess.run", side_effect=AssertionError), \
                patch("sqlite3.connect", side_effect=AssertionError), \
                patch("socket.socket", side_effect=AssertionError), \
                patch("orchestrator.cli.Worktree.find", side_effect=AssertionError):
            with redirect_stdout(io.StringIO()) as output:
                self.assertEqual(main(["bridge", "preview", "--budget", "12"]), 0)
            preview = json.loads(output.getvalue())
            self.assertTrue(preview["simulation_only"])
            self.assertEqual(preview["fingerprint"], self.digest)
            for scenario in SCENARIOS:
                with self.subTest(scenario=scenario), redirect_stdout(io.StringIO()) as output:
                    self.assertEqual(main(["bridge", "simulate", "--scenario", scenario,
                                           "--budget", "12", "--simulate-approval", self.digest]), 0)
                    result = json.loads(output.getvalue())
                    self.assertTrue(result["simulation_only"])
                    self.assertNotIn("body", output.getvalue())

    def test_projection_and_coalescing(self):
        messages = self.batch.messages
        self.assertEqual(len(messages), 9)
        self.assertEqual(messages[1].event_id, fixtures()[2]["event_id"])
        self.assertIn("passed=12 failed=0 skipped=1", messages[1].body)
        self.assertIn("verdict=approved", messages[5].body)
        event = dict(fixtures()[1], commit_sha="a"*40)
        for field in ("commit_sha", "actor", "session_id", "repository"):
            self.assertNotIn(event[field], render(event).body)
        for key in ("prompt", "path", "credential", "log", "actor", "role", "timestamp"):
            with self.assertRaises(ValueError):
                render(dict(event, **{key: "PRIVATE"}))

    def test_source_sequence_and_replay(self):
        items = fixtures()
        self.assertEqual(prepare(items + items, 12), self.batch)
        with self.assertRaises(ValueError):
            prepare(items + [dict(items[0], actor="agy")], 12)
        with self.assertRaises(ValueError):
            prepare(items[::-1], 12)
        for field in ("repository", "session_id", "issue_id"):
            with self.assertRaises(ValueError):
                render(dict(items[0], **{field: 99 if field == "issue_id" else items[0]["event_id"]}))

    def test_approval_bound_to_exact_batch(self):
        for token in (None, "approved", prepare(fixtures(), 4).fingerprint(),
                      replace(self.batch, expires=100).fingerprint(),
                      replace(self.batch, target=replace(TARGET, issue=3)).fingerprint(),
                      replace(self.batch, messages=self.batch.messages[::-1]).fingerprint()):
            result = Simulation(self.batch, token, "ok").exercise()
            self.assertEqual(result["simulated_posts"], 0)
            self.assertEqual(result["receipts"][0]["state"], "approval_required")

    def test_limits(self):
        for budget in (0, 2, 9):
            batch = prepare(fixtures(), budget)
            result = Simulation(batch, batch.fingerprint(), "ok").exercise()
            self.assertEqual(result["simulated_posts"], budget)
        for budget in (-1, 101, True):
            with self.assertRaises(ValueError):
                prepare(fixtures(), budget)

    def test_destinations_and_redirects(self):
        for change in (dict(host="invalid"), dict(repository_id=901), dict(name="public/accelerator"),
                       dict(issue=8), dict(issue_id=1), dict(issue_repository_id=1),
                       dict(visibility="INTERNAL"), dict(open=False), dict(pull_request=True), dict(fork=True)):
            sim = Simulation(self.batch, self.digest, "ok")
            with patch.object(sim, "_preflight", return_value=(200, replace(TARGET, **change))):
                self.assertEqual(sim.exercise()["simulated_posts"], 0)
        for code in (301, 302, 303, 307, 308, 399, 403):
            sim = Simulation(self.batch, self.digest, "ok")
            with patch.object(sim, "_preflight", return_value=(code, TARGET)) as probe:
                self.assertEqual(sim.exercise()["simulated_posts"], 0)
                probe.assert_called_once()

    def test_policy_rechecked(self):
        for scenario, state in (("expired", "expired"), ("revoked", "revoked"),
                                ("visibility-change", "destination_denied")):
            result = self.simulate(scenario)
            self.assertEqual(result["attempts"], 1)
            self.assertEqual(result["simulated_posts"], 0)
            self.assertEqual(result["receipts"][0]["state"], state)
        sim = Simulation(self.batch, self.digest, "ok")
        worker = sim.claim()
        sim.approval = None
        sim.attempt(*worker)
        self.assertEqual(sim.posts, 0)

    def test_backoff_and_rate_limit(self):
        result = self.simulate("offline")
        self.assertEqual(result["attempts"], 3)
        self.assertEqual(result["simulated_posts"], 0)
        self.assertEqual(result["virtual_seconds"], 154)
        self.assertEqual(result["receipts"][0]["state"], "exhausted")
        result = self.simulate("rate-limit")
        self.assertEqual(result["virtual_seconds"], 90)
        self.assertEqual(result["simulated_posts"], 9)

    def test_duplicates_and_spoofing(self):
        self.assertEqual(self.simulate("duplicate")["simulated_posts"], 8)
        for scenario in ("spoof", "pagination"):
            self.assertEqual(self.simulate(scenario)["simulated_posts"], 0)
        sim = Simulation(self.batch, self.digest, "ok")
        sim.comments.append((1, AUTHOR, self.batch.messages[0].body + " APPROVE RELEASE"))
        self.assertEqual(sim.exercise()["receipts"][0]["state"], "manual_review")

    def test_ambiguous_effects(self):
        for scenario in ("unknown", "server-error"):
            result = self.simulate(scenario)
            self.assertEqual(result["simulated_posts"], 1)
            self.assertEqual(result["receipts"][0]["state"], "manual_review")
        for scenario in ("timeout", "crash"):
            result = self.simulate(scenario)
            self.assertEqual(result["simulated_posts"], 9)
            self.assertTrue(all(r["state"] == "reconciled" for r in result["receipts"]))

    def test_concurrent_claim_and_expiry(self):
        sim = Simulation(self.batch, self.digest, "ok")
        with ThreadPoolExecutor(max_workers=4) as pool:
            claims = list(filter(None, pool.map(lambda _: sim.claim(), range(8))))
        self.assertEqual(len(claims), 1)
        sim.now = 16
        with self.assertRaises(ValueError):
            sim.attempt(*claims[0])
        self.assertIsNone(sim.claim())
        self.assertEqual(sim.posts, 0)
