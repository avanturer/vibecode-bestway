"""Exercise the actual monitoring entry point without external calls or system time changes."""

import json
import subprocess
import sys
import time
import unittest

from helpers import BIN
import test_corp_profile as corp


GUIDES = BIN.parent / "corp"


class TestMonitoring(unittest.TestCase):
    def setUp(self):
        self.now = int(time.time())
        self.rows = [dict(scope="a", revision="v", id=name, status="running", log="PRIVATE")
                     for name in ("job1", "job2")]
        self.current = dict(scope="a", revision="v", ids=["job1", "job2"], rows=self.rows,
                            observed_at=self.now, complete=True)
        self.previous = dict(self.current, observed_at=self.now - 30, ids=["job2", "job1"])

    def changes(self, *, code=0, **changes):
        request = dict(current=self.current, previous=self.previous, max_age_s=300)
        request.update(changes)
        p = subprocess.run([sys.executable, str(GUIDES / "observe.py"), "--changes"],
                           input=json.dumps(request), text=True, capture_output=True, timeout=10)
        self.assertEqual(p.returncode, code, p.stderr)
        self.assertNotIn("PRIVATE", p.stdout + p.stderr)
        result = json.loads(p.stdout)
        if code:
            self.assertEqual(result, {"result": "unresolved"})
        return result

    def test_emit_only_changed_attempts_even_if_ids_are_reordered(self):
        self.assertEqual(self.changes(), [])
        cancelled = dict(self.current, rows=[dict(self.rows[1], status="cancelled"), self.rows[0]])
        self.assertEqual(self.changes(current=cancelled), [{"id": "job2", "status": "cancelled"}])

    def test_unreliable_timing_or_identity_never_reports_no_change(self):
        invalid = [
            {"current": self.previous},
            {"current": dict(self.current, observed_at=self.now - 3600),
             "previous": dict(self.previous, observed_at=self.now - 3601)},
            {"current": dict(self.current, observed_at=self.now + 60)},
            {"current": dict(self.current, observed_at=True)}, {"max_age_s": True}, {"max_age_s": -1},
            {"current": dict(self.current, complete=False)}, {"previous": dict(self.previous, complete=False)},
            {"previous": dict(self.previous, observed_at=self.now + 5)},
            {"previous": dict(self.previous, ids=["job1"])}, {"previous": {}}, {"previous": []},
            {"previous": None}, {"current": dict(self.current, observed_at=self.now * 1000)},
            {"deadline": self.now}, {"current": dict(self.current, limit={"at": self.now})},
        ]
        for key in ("scope", "revision"):
            changed = {key: "different"}
            invalid.append({"previous": dict(self.previous, **changed,
                                             rows=[dict(row, **changed) for row in self.rows])})
        for i, change in enumerate(invalid):
            with self.subTest(case=i):
                self.changes(code=1, **change)


class TestRestart(corp.CorpCase):
    def test_no_new_reply_is_inferred_from_an_earlier_action(self):
        self.cli("vbw", "profile", "corp", "--workspace", str(self.outer))
        for host in ("codex", "claude"):
            for self.repo in (self.main_root, self.outer):
                cmd = "glab mr note 7 -m alpha"
                code = self.challenge(host, cmd)
                self.approve(host, code)
                self.assertNotEqual(self.call(host, cmd).get("permissionDecision"), "deny")
                for source in ("compact", "resume"):
                    text = self.event(host, "session-start", "SessionStart", source=source)["additionalContext"]
                    self.assertIn("No live coded approval verified", text)
                    self.assertNotIn(code.split()[-1], text)
                    self.assertIn("Forecasts never set limits", text)
                    self.assertIn("Never claim a new reply", text)

    def test_an_old_checkpoint_cannot_replay_standalone_grants(self):
        from vibecode_bestway import corp as policy

        body = "Original task\n- +publish\n+commit\n- +publish aabbccddeeff\nDo not use +publish here."
        filtered = policy.without_codes(body)
        self.assertNotIn("aabbccddeeff", filtered)
        self.assertEqual(filtered.count("[approval omitted]"), 3)
        self.assertIn("Do not use +publish here.", filtered)

    def test_resource_and_handoff_rules_reach_the_reviewer_and_the_lead(self):
        guide = " ".join((GUIDES / "experiments.md").read_text().split())
        self.assertNotIn("Set a deadline and server-side expiry", guide)
        for clause in ("--changes", "Forecasts never set limits", "cost of restarting",
                       "without a time cap", "any allocation deadline",
                       "stop route", "fresh read", "reference for each hard limit",
                       "team-visible experiment records and a change to live service",
                       "Do not ask per worker or metric", "Check each agreed stop condition",
                       "act without another reply", "queued and running children, retries and actual quota return",
                       "A cancelled parent can still have live workers"):
            self.assertIn(clause, guide)
        delivery = " ".join((GUIDES / "delivery.md").read_text().split())
        for clause in ("original user turn", "supported configuration", "one coherent change",
                       "before asking for approval"):
            self.assertIn(clause, delivery)
        role = (BIN.parent / "agents" / "independent-reviewer.md").read_text()
        for clause in ("challenge each hard limit", "resource release survive client loss"):
            self.assertIn(clause, " ".join(role.split()))
