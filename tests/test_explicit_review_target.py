"""An explicit Git review before a branch has a merge request."""

import os
import subprocess
import sys
from unittest import mock

from helpers import BIN, git
import test_corp_profile as corp
from vibecode_bestway import mergecheck


class TestTarget(corp.CorpCase):
    def setUp(self):
        super().setUp()
        self.cli("vbw", "profile", "corp", "--workspace", str(self.outer))
        env = mock.patch.dict(os.environ, {"VBW_SESSION_ID": "office"})
        env.start()
        self.addCleanup(env.stop)
        git(["update-ref", "refs/remotes/origin/master", "HEAD"], self.repo)
        git(["symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/master"], self.repo)
        self.change("team")
        git(["update-ref", "refs/remotes/origin/develop", "HEAD"], self.repo)
        git(["switch", "-qc", "topic"], self.repo)
        self.change("mine")

    def change(self, name):
        (self.repo / name).write_text(name + "\n")
        git(["add", name], self.repo)
        git(["commit", "-qm", name], self.repo)

    def diff(self, *args, ok=True):
        p = subprocess.run([sys.executable, str(BIN / "vbw"), "diff-id", *args], cwd=self.repo,
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(p.returncode, 0 if ok else 1, p.stderr)
        return p.stdout.strip() if ok else p.stderr

    def review(self, name, agent, message=""):
        return self.event("codex", "subagent-brief", name, agent_type="independent-reviewer",
                          agent_id=agent, last_assistant_message=message).get("additionalContext", "")

    def test_from_the_workspace_to_the_selected_checkout(self):
        default = self.diff()
        branch = self.repo
        actual = self.diff("--base", "develop")
        self.assertNotEqual(default, actual)
        self.assertEqual(actual, self.diff())
        patch = subprocess.check_output(["git", "diff", "-U0", "origin/develop...HEAD"], cwd=branch)
        expected = subprocess.check_output(["git", "patch-id", "--stable"], input=patch, cwd=branch).split()[0]
        self.assertEqual(actual, expected.decode()[:8])
        self.repo = self.outer
        brief = self.review("SubagentStart", "reader")
        for value in (str(branch), "develop", git(["rev-parse", "HEAD^"], branch).strip(),
                      git(["rev-parse", "HEAD"], branch).strip(), actual):
            self.assertIn(value, brief)
        self.repo = branch
        self.assertIn("verdict", self.diff("--check", ok=False))
        self.assertIn("verdict", self.call("codex", "git push origin topic")["permissionDecisionReason"])
        self.repo = self.outer
        self.review("SubagentStop", "reader", "VERDICT: 0 blocking on " + actual)
        self.repo = branch
        self.assertEqual(actual, self.diff("--check"))
        command = "git push origin topic"
        self.approve("codex", self.challenge("codex", command))
        self.assertNotEqual(self.call("codex", command).get("permissionDecision"), "deny")
        git(["commit", "--allow-empty", "-qm", "new head"], branch)
        self.assertIn("HEAD", self.diff("--check", ok=False))
        self.assertNotIn("+publish", self.call("codex", "git push origin topic")["permissionDecisionReason"])

    def test_linked_tree_and_another_clone(self):
        path = self.tmp / "linked"
        git(["worktree", "add", "-qb", "linked", str(path), "topic"], self.repo)
        self.repo = path
        named = self.diff("--base", "develop")
        self.repo = self.outer
        self.assertIn(named, self.review("SubagentStart", "one"))
        self.review("SubagentStop", "one", "VERDICT: 0 blocking on " + named)
        self.repo = path
        self.assertEqual(named, self.diff("--check"))
        other = self.outer / "other"
        git(["clone", "-q", str(path), str(other)], path)
        self.repo = other
        git(["update-ref", "refs/remotes/origin/develop", "HEAD^"], other)
        self.assertEqual(named, self.diff("--base", "develop"))
        self.review("SubagentStop", "one", "VERDICT: 0 blocking on " + named)
        self.assertIn("verdict", self.diff("--check", ok=False))

    def test_another_target_or_source_cannot_use_the_same_verdict(self):
        named = self.diff("--base", "develop")
        self.review("SubagentStart", "reviewer")
        self.review("SubagentStop", "reviewer", "VERDICT: 0 blocking on " + named)
        git(["update-ref", "refs/remotes/origin/other", "HEAD^"], self.repo)
        self.assertIn("base", self.diff("--check", "--base", "other", ok=False))
        self.assertEqual(named, self.diff("--check", "--base", "develop"))
        self.assertIn("HEAD", self.call("codex", "git push origin main:topic")["permissionDecisionReason"])
        self.assertIn("develop", self.call("codex", "glab mr create --target-branch master")["permissionDecisionReason"])
        self.challenge("codex", "glab mr create --target-branch develop")
        wrong_source = "glab mr create --target-branch develop --source-branch other"
        self.assertIn("topic", self.call("codex", wrong_source)["permissionDecisionReason"])
        self.assertEqual(named, self.diff("--base", "other"))
        self.assertIn("base", self.diff("--check", ok=False))

    def test_same_patch_after_target_advanced_requires_review_again(self):
        named = self.diff("--base", "develop")
        self.review("SubagentStart", "first")
        self.review("SubagentStop", "first", "VERDICT: 0 blocking on " + named)
        old = git(["rev-parse", "HEAD^"], self.repo)
        advanced = git(["commit-tree", "HEAD^^{tree}", "-p", old, "-m", "team change"], self.repo)
        git(["update-ref", "refs/remotes/origin/develop", advanced], self.repo)
        self.assertEqual(named, self.diff())
        self.assertIn("base", self.diff("--check", ok=False))
        self.review("SubagentStart", "next")
        self.review("SubagentStop", "next", "VERDICT: 1 blocking on " + named)
        self.assertIn("blocking", self.diff("--check", ok=False))

    def test_target_must_exist_and_match_the_open_request(self):
        for bad in ("missing", "develop~0"):
            self.assertIn("base", self.diff("--base", bad, ok=False))
        self.diff("--base", "develop")
        with mock.patch("vibecode_bestway.pullrequest.outstanding",
                        return_value=[{"branch": "topic", "base": "master"}]):
            self.assertIn("master", mergecheck._record_here(self.ctx())["error"])
