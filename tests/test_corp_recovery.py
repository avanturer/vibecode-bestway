"""Only the existing hook can decide whether a live approval still applies."""

import json
import subprocess
import sys
import unittest
from pathlib import Path

from helpers import BIN
import test_corp_profile as corp


class TestCorpRecovery(corp.CorpCase):
    def start(self, host, source="compact", session="office"):
        return self.event(host, "session-start", "SessionStart", source=source,
                          session_id=session)["additionalContext"]

    def test_preview_cannot_displace_a_question_or_an_unused_reply(self):
        for host in ("codex", "claude"):
            first = {"command": "glab mr note 7 -m alpha"}
            second = {"command": "glab mr note 7 -m beta"}
            code = self.preview(host, "Bash", first).splitlines()[-1]
            for phase in ("waiting", "answered"):
                with self.subTest(host=host, phase=phase):
                    refusal = self.preview(host, "Bash", second)
                    self.assertIn("another action", refusal)
                    self.assertNotRegex(refusal, r"\+publish [0-9a-f]{12}")
                    if phase == "waiting":
                        self.assertEqual(self.preview(host, "Bash", first).splitlines()[-1], code)
                        self.approve(host, code)
            self.assertNotEqual(self.call(host, first["command"]).get("permissionDecision"), "deny")
            self.assertNotIn(code, self.preview(host, "Bash", second))
            self.approve(host, "cancel")

    def test_preview_keeps_the_pending_code_from_a_real_attempt(self):
        for host in ("codex", "claude"):
            cmd = "glab mr note 7 -m alpha"
            code = self.challenge(host, cmd)
            reason = self.preview(host, "Bash", {"command": cmd + "2"})
            self.assertIn("another action", reason)
            self.approve(host, code)
            self.assertNotEqual(self.call(host, cmd).get("permissionDecision"), "deny")
            self.assertEqual(self.call(host, cmd).get("permissionDecision"), "deny")

    def test_compaction_rechecks_the_current_slot_without_returning_a_code(self):
        self.cli("vbw", "profile", "corp", "--workspace", str(self.outer))
        for host in ("codex", "claude"):
            for self.repo in (self.main_root, self.outer):
                cmd = "glab mr note 7 -m PRIVATE-TEXT"
                code = self.preview(host, "Bash", {"command": cmd}).splitlines()[-1]
                waiting = self.start(host)
                self.assertIn("Awaiting a reply in this chat", waiting)
                self.assertNotIn(code.split()[-1], waiting)
                self.assertNotIn("PRIVATE-TEXT", waiting)
                self.assertNotIn("Awaiting a reply in this chat", self.start(host, session="other"))
                self.approve(host, code)
                resume = self.start(host, "resume")
                self.assertIn("Recheck the original action", resume)
                self.assertNotIn(code.split()[-1], resume)
                self.approve(host, "status?")
                self.assertNotIn("Recheck the original action", self.start(host))
                self.assertEqual(self.call(host, cmd).get("permissionDecision"), "deny")
                self.approve(host, "cancel")

    def test_claude_summary_keeps_task_evidence_and_excludes_codes(self):
        self.start("claude", "startup")
        p = subprocess.run([sys.executable, str(BIN / "checkpoint")], cwd=self.repo,
                           input=json.dumps(dict(session_id="office", cwd=str(self.repo),
                                                 hook_event_name="PreCompact", trigger="auto")),
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(p.returncode, 0, p.stderr)
        for clause in ("founder's requests and decisions", "files changed", "each failing test",
                       "background commands", "Omit secrets and approval codes", "last verified stage",
                       "Distinguish user or service requirements from proposed steps"):
            self.assertIn(clause, p.stdout)

    @unittest.skipUnless(sys.platform == "darwin", "macOS system aliases")
    def test_preview_matches_the_same_folder_under_a_system_alias(self):
        physical = self.main_root.resolve()
        if not str(physical).startswith(("/private/var/", "/private/tmp/")):
            self.skipTest("Test directory outside macOS system aliases")
        self.repo = Path(str(physical).removeprefix("/private"))
        self.assertTrue(self.repo.samefile(physical))
        for host in ("codex", "claude"):
            for tool, data in (("Bash", {"command": "glab mr note 7 -m alpha"}),
                               ("mcp__gitlab__update_merge_request", {"project_id": "sample", "iid": 7})):
                with self.subTest(host=host, tool=tool):
                    code = self.preview(host, tool, data).splitlines()[-1]
                    self.approve(host, code)
                    result = self.event(host, "pre-tool", "PreToolUse", tool_name=tool, tool_input=data)
                    self.assertNotEqual(result.get("permissionDecision"), "deny")

    def test_preview_does_not_follow_arbitrary_links(self):
        alias = self.outer / "alias"
        try:
            alias.symlink_to(self.main_root, target_is_directory=True)
        except OSError:
            self.skipTest("Links unavailable")
        self.repo = alias
        cmd = "glab mr note 7 -m alpha"
        for host in ("codex", "claude"):
            self.approve(host, self.preview(host, "Bash", {"command": cmd}).splitlines()[-1])
            self.assertEqual(self.call(host, cmd).get("permissionDecision"), "deny")

    def test_compacted_chat_does_not_repeat_the_owners_code(self):
        host = "codex"
        self.start(host, "startup")
        self.approve(host, "Check delivery")
        code = self.preview(host, "Bash", {"command": "glab mr note 7 -m alpha"}).splitlines()[-1]
        self.approve(host, code)
        self.event(host, "checkpoint", "PreCompact", trigger="auto")
        restored = self.start(host)
        self.assertIn("Check delivery", restored)
        self.assertNotIn(code.split()[-1], restored)
        self.assertIn("Recheck the original action", restored)

    def test_corp_search_order_reaches_the_lead_on_both_hosts(self):
        for host in ("codex", "claude"):
            self.assertIn("parallel_web_search", self.start(host, "resume"))
            self.cli("vbw", "profile", "lite")
            self.assertNotIn("Corp web", self.start(host, "resume"))
            self.cli("vbw", "profile", "corp")

    def test_expiry_frees_the_preview_without_prompting_for_the_previous_action(self):
        for host in ("codex", "claude"):
            cmd = "glab mr note 7 -m earlier"
            code = self.preview(host, "Bash", {"command": cmd}).splitlines()[-1]
            path = next(p for p in (self.tmp / "private").rglob("*.json")
                        if p.parent.name == "publish" and json.loads(p.read_text()).get("code") == code.split()[1])
            record = json.loads(path.read_text())
            record["at"] = 0
            path.write_text(json.dumps(record))
            self.assertNotIn("Awaiting a reply in this chat", self.start(host))
            new = self.preview(host, "Bash", {"command": cmd + "2"})
            self.assertRegex(new, r"\+publish [0-9a-f]{12}$")
            self.assertNotIn(code, new)

    def test_only_the_local_ssh_version_check_is_a_read(self):
        for host in ("codex", "claude"):
            for command in ("ssh -V", "/usr/bin/ssh -V"):
                with self.subTest(host=host, command=command):
                    self.assertNotEqual(self.call(host, command).get("permissionDecision"), "deny")
            for command in ("ssh -v host", "ssh -V host", "ssh -G host", "ssh host status",
                            "ssh -V && ssh host command", "other/ssh -V", "ssh -o ProxyCommand=foo -V",
                            "npx ssh -V", "uvx ssh -V", "uv run ssh -V", "sudo ssh -V",
                            "git status && ssh -V", "ssh -V > report", "env ssh -V"):
                with self.subTest(host=host, command=command):
                    self.assertEqual(self.call(host, command).get("permissionDecision"), "deny")

    def test_handoff_and_recovery_are_in_scope_after_resume(self):
        for host in ("codex", "claude"):
            text = " ".join(self.start(host, "resume").split())
            self.assertIn("owner performs the entire write", text)
            self.assertIn("Do not ask for a receipt you can read", text)
            self.assertIn("Recheck inherited handoffs", text)
            self.assertIn("one confirmation for that action", text)
        guides = BIN.parent / "corp"
        delivery = " ".join((guides / "delivery.md").read_text().split())
        for clause in ("shared autosave", "Never invent a tool call", "one live code",
                       "before directing another click", "one explicit reply per action",
                       "Read back the saved ID", "reviewed overrides"):
            self.assertIn(clause, delivery)
        experiments = " ".join((guides / "experiments.md").read_text().split())
        for clause in ("observe.py", "all relevant pages", "separate form fields",
                       "Back off on unchanged state", "expected publication stage"):
            self.assertIn(clause, experiments)

    def test_remote_shell_refusal_does_not_send_the_owner_back_to_the_same_command(self):
        for host in ("codex", "claude"):
            for command in ("ssh host status", "/usr/bin/ssh host"):
                with self.subTest(host=host, command=command):
                    refusal = self.preview(host, "Bash", {"command": command})
                    self.assertIn("SSH", refusal)
                    self.assertNotIn("separate direct command", refusal)
                    self.assertNotIn("+publish", refusal)


class TestObservedReceipts(unittest.TestCase):
    def check_batch(self, body, expected):
        p = subprocess.run([sys.executable, str(BIN.parent / "corp" / "observe.py")],
                           input=json.dumps(body), capture_output=True, text=True, timeout=10)
        self.assertEqual(p.returncode, expected, p.stderr)
        self.assertNotIn("PRIVATE-LOG", p.stdout + p.stderr)
        return json.loads(p.stdout)

    def test_batch_keeps_only_the_requested_scope_revision_and_attempt(self):
        row = dict(scope="dev", revision="v4", id="a", correlation="one", status="failed", log="PRIVATE-LOG")
        other = dict(row, id="b", correlation="two", status="running")
        req = dict(scope="dev", revision="v4", ids=["b", "a"], complete=True,
                   rows=[row, other, dict(row, scope="prod"), dict(row, revision="v3")])
        self.assertEqual(self.check_batch(req, 0), [{"id": "b", "status": "running"},
                                                   {"id": "a", "status": "failed"}])
        self.assertEqual(self.check_batch(dict(scope="dev", revision="v4", correlation="two",
                                               rows=req["rows"], complete=True), 0),
                         [{"id": "b", "status": "running"}])

    def test_unknown_receipts_do_not_authorise_retries(self):
        row = dict(scope="dev", revision="v4", id="a", correlation="one", status="done")
        req = dict(scope="dev", revision="v4", correlation="one", rows=[row], complete=True)
        for changes in ({"complete": False}, {"complete": "yes"}, {"rows": []},
                        {"rows": [row, dict(row, id="b")]}, {"rows": [dict(row, id="")]},
                        {"rows": [row, dict(row, status="running")]}, {"rows": [row, {}]},
                        {"rows": [dict(row, revision="v3")]}, {"ids": ["a"]}):
            with self.subTest(changes=changes):
                self.assertEqual(self.check_batch(dict(req, **changes), 1), {"result": "unresolved"})
        del req["correlation"]
        for ids in (["a", "missing"], ["a", "a"], [], "a", [None]):
            self.assertEqual(self.check_batch(dict(req, ids=ids), 1), {"result": "unresolved"})
