"""An explicit Git review before a branch has a merge request."""

import json
import os
import subprocess
import sys
from unittest import mock

from helpers import BIN, git, make_repo
import test_corp_profile as corp
from vibecode_bestway import mergecheck, pullrequest, workspace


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
        self.issued = ""
        self.assignments = {}

    def change(self, name):
        (self.repo / name).write_text(name + "\n")
        git(["add", name], self.repo)
        git(["commit", "-qm", name], self.repo)

    def diff(self, *args, ok=True):
        p = subprocess.run([sys.executable, str(BIN / "vbw"), "diff-id", *args], cwd=self.repo,
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(p.returncode, 0 if ok else 1, p.stderr)
        ids = [line.split()[-1] for line in p.stderr.splitlines() if line.startswith("REVIEW-ID ")]
        if "--check" not in args and ("--base" in args or ids):
            self.issued = ids[0] if ids else ""
        if not ok:
            self.assertFalse(ids)
        return p.stdout.strip() if ok else p.stderr

    def finish(self, agent, blocking):
        assigned = self.assignments[agent]
        self.assertTrue(assigned)
        self.review("SubagentStop", agent, f"VERDICT: {blocking} blocking on {assigned}")

    def review(self, name, agent, message=""):
        if name == "SubagentStart":
            self.assignments[agent] = self.issued
        return self.event("codex", "subagent-brief", name, agent_type="independent-reviewer",
                          agent_id=agent, last_assistant_message=message).get("additionalContext", "")

    def full_tree(self, name):
        self.repo = self.main_root
        workspace.registry().unlink(missing_ok=True)
        self.cli("vbw", "profile", "full")
        tree = self.tmp / name
        git(["worktree", "add", "-qb", name, str(tree), "origin/develop"], self.repo)
        self.repo = tree
        self.change("auth.py")
        return tree

    def test_full_parallel_reviews_are_bound_to_their_own_tree_and_revisions(self):
        for agent in ("first", "second"):
            tree = self.full_tree(agent)
            pullrequest.opened(self.ctx(), agent, "develop", "office")
            named = self.diff("--base", "develop")
            self.repo = self.main_root
            self.assertIn(str(tree), self.review("SubagentStart", agent))
            self.assertIn(mergecheck.UNREVIEWED, " ".join(pullrequest.blockers(self.ctx(), "develop", agent)))
        self.finish("first", 0)
        self.finish("second", 1)
        self.repo = self.tmp / "second"
        self.assertIn("blocking", self.diff("--check", ok=False))
        self.repo = self.tmp / "first"
        self.assertEqual(named, self.diff("--check"))
        self.repo = self.main_root
        self.assertEqual([], pullrequest.blockers(self.ctx(), "develop", "first"))
        original = git(["rev-parse", "origin/develop"], self.repo)
        git(["update-ref", "refs/remotes/origin/develop", "HEAD"], self.repo)
        self.assertIn(mergecheck.UNREVIEWED, " ".join(pullrequest.blockers(self.ctx(), "develop", "first")))
        git(["update-ref", "refs/remotes/origin/develop", original], self.repo)
        self.repo = self.tmp / "first"
        git(["commit", "--allow-empty", "-qm", "same patch"], self.repo)
        self.assertIn("HEAD", self.diff("--check", ok=False))
        self.assertIn(mergecheck.UNREVIEWED, " ".join(pullrequest.blockers(self.ctx(), "develop")))

    def test_full_rejects_unassigned_and_cross_session_verdicts(self):
        tree = self.full_tree("feature")
        named = self.diff("--base", "develop")
        self.repo = self.main_root
        self.assertTrue(self.issued)
        self.repo = make_repo(self.tmp, "unrelated")
        self.cli("vbw", "profile", "full")
        self.assertNotIn(str(tree), self.review("SubagentStart", "stranger"))
        self.repo = self.main_root
        self.review("SubagentStart", "reader")
        self.review("SubagentStop", "stranger", "VERDICT: 0 blocking on " + self.issued)
        self.event("codex", "subagent-brief", "SubagentStop", agent_type="independent-reviewer",
                   agent_id="reader", last_assistant_message="VERDICT: 0 blocking on " + self.issued,
                   session_id="unrelated")
        self.review("SubagentStop", "reader", "VERDICT: 0 blocking on " + named)
        self.repo = tree
        self.assertIn("verdict", self.diff("--check", ok=False))

    def test_full_selection_ends_when_the_reviewer_starts(self):
        tree = self.full_tree("feature")
        self.diff("--base", "develop")
        self.repo = self.main_root
        self.assertIn(str(tree), self.review("SubagentStart", "selected"))
        self.change("auth.py")
        named = self.diff()
        self.assertIn(named, self.review("SubagentStart", "ordinary"))
        self.review("SubagentStop", "ordinary", "VERDICT: 0 blocking on " + named)
        self.finish("selected", 0)
        self.assertTrue(mergecheck._review_data(self.ctx()).get(mergecheck.VERDICTS))
        self.repo = tree
        self.assertTrue(self.diff("--check"))

    def test_full_requires_a_session_at_start_even_in_the_selected_tree(self):
        self.full_tree("feature")
        named = self.diff("--base", "develop")
        self.event("codex", "subagent-brief", "SubagentStart", agent_type="independent-reviewer",
                   agent_id="unknown", session_id="")
        self.review("SubagentStop", "unknown", "VERDICT: 0 blocking on " + named)
        self.assertIn("verdict", self.diff("--check", ok=False))

    def test_full_restoring_the_base_cannot_revive_a_superseded_verdict(self):
        self.full_tree("feature")
        original = git(["rev-parse", "origin/develop"], self.repo)
        for agent, base, blocking in (("old", original, 1), ("new", "topic", 0)):
            git(["update-ref", "refs/remotes/origin/develop", base], self.repo)
            self.diff("--base", "develop")
            self.review("SubagentStart", agent)
            self.finish(agent, blocking)
        self.assertTrue(self.diff("--check"))
        git(["update-ref", "refs/remotes/origin/develop", original], self.repo)
        self.assertIn("base", self.diff("--check", ok=False))
        self.assertIn(mergecheck.UNREVIEWED, " ".join(pullrequest.blockers(self.ctx(), "develop")))

    def test_full_missing_refs_block_both_merge_checks(self):
        tree = self.full_tree("feature")
        pullrequest.opened(self.ctx(), "feature", "develop", "office")
        self.diff("--base", "develop")
        record = mergecheck._record_here(self.ctx())
        self.repo = self.main_root
        ctx = self.ctx()
        for ref in ("refs/remotes/origin/develop", "refs/heads/feature"):
            with self.subTest(ref=ref):
                original = git(["rev-parse", ref], tree)
                git(["update-ref", "-d", ref], tree)
                try:
                    status = pullrequest.blockers(ctx, "develop", "feature")
                    final, _ = pullrequest.final_check(ctx, ctx, record, "develop", "feature")
                    for problems in (status, final):
                        self.assertIn(mergecheck.UNREVIEWED, " ".join(problems))
                finally:
                    git(["update-ref", ref, original], tree)

    def test_full_pinned_reviewer_cannot_replay_an_ordinary_patch(self):
        self.full_tree("feature")
        named = self.diff("--base", "develop")
        self.repo = self.main_root
        self.review("SubagentStart", "pinned")
        second = make_repo(self.tmp, "other")
        for self.repo in (self.main_root, second):
            self.cli("vbw", "profile", "full")
            git(["switch", "-qc", "ordinary", "origin/master" if self.repo == self.main_root else "HEAD"], self.repo)
            self.change("auth.py")
            self.assertEqual(named, self.diff())
            reply = "VERDICT: 0 blocking on " + named
            self.waited("pinned", reply)
            self.event("codex", "subagent-brief", "SubagentStop", agent_type="independent-reviewer",
                       agent_id="pinned", last_assistant_message=reply, session_id="unrelated")
            self.assertFalse(mergecheck._review_data(self.ctx()).get(mergecheck.VERDICTS))

    def test_full_similar_branch_names_keep_their_own_review_and_legacy_record(self):
        tree = self.full_tree("feature-a")
        git(["rm", "auth.py"], tree)
        self.change("example.py")
        pullrequest.opened(self.ctx(), "feature-a", "develop", "office")
        named = self.diff("--base", "develop")
        record = mergecheck._record_here(self.ctx())
        review = mergecheck._reviews_file(self.ctx(), "feature-a")
        legacy = review.with_name("feature-a.json")
        if review != legacy:
            review.rename(legacy)
        self.repo = self.main_root
        git(["switch", "-qc", "feature/a"], self.repo)
        self.change("another.py")
        self.diff()
        ctx = self.ctx()
        self.assertIn(mergecheck.UNREVIEWED, " ".join(pullrequest.blockers(ctx, "develop", "feature-a")))
        problems, _ = pullrequest.final_check(ctx, ctx, record, "develop", "feature-a")
        self.assertIn(mergecheck.UNREVIEWED, " ".join(problems))
        self.assertIn(str(tree), self.review("SubagentStart", "selected"))
        self.finish("selected", 0)
        self.assertFalse(pullrequest.blockers(ctx, "develop", "feature-a"))
        self.repo = tree
        self.assertEqual(named, self.diff("--check"))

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
        self.finish("reader", 0)
        self.repo = branch
        self.assertEqual(actual, self.diff("--check"))
        command = "git push origin HEAD"
        self.approve("codex", self.challenge("codex", command))
        self.assertNotEqual(self.call("codex", command).get("permissionDecision"), "deny")
        git(["commit", "--allow-empty", "-qm", "new head"], branch)
        self.assertIn("HEAD", self.diff("--check", ok=False))
        self.assertNotIn("+publish", self.call("codex", "git push origin topic")["permissionDecisionReason"])

    def test_review_follows_its_reader_across_simultaneous_clone_selections(self):
        first = self.repo
        second = self.outer / "second"
        git(["clone", "-q", str(first), str(second)], first)
        git(["update-ref", "refs/remotes/origin/develop", "HEAD^"], second)
        for tree, agent in ((first, "one"), (second, "two")):
            self.repo = tree
            named = self.diff("--base", "develop")
            self.repo = self.outer
            self.assertIn(str(tree), self.review("SubagentStart", agent))
        self.repo = second
        self.finish("one", 0)
        self.assertIn("verdict", self.diff("--check", ok=False))
        self.repo = first
        self.assertEqual(named, self.diff("--check"))
        self.repo = self.outer
        self.finish("two", 1)
        self.repo = second
        self.assertIn("blocking", self.diff("--check", ok=False))

    def identical_clones(self):
        first = self.repo
        second = self.outer / "second"
        git(["clone", "-q", str(first), str(second)], first)
        git(["update-ref", "refs/remotes/origin/develop", "HEAD^"], second)
        self.repo = second
        named = self.diff("--base", "develop")
        self.repo = first
        self.assertEqual(named, self.diff("--base", "develop"))
        return first, second, named

    def test_conflicting_clone_cannot_claim_an_identical_patch(self):
        first, second, named = self.identical_clones()
        self.repo = second
        conflict = self.review("SubagentStart", "conflict")
        self.assertNotIn(str(first), conflict)
        self.assertIn("selection unavailable", conflict)
        self.repo = self.outer
        brief = self.review("SubagentStart", "reader")
        self.assertIn(str(first), brief)
        self.repo = first
        self.assertEqual(named, self.diff())
        self.repo = second
        self.finish("reader", 0)
        self.assertIn("verdict", self.diff("--check", ok=False))
        self.repo = first
        self.assertEqual(named, self.diff("--check"))

    def test_an_existing_pin_survives_leaving_the_workspace(self):
        first = self.repo
        named = self.diff("--base", "develop")
        self.repo = self.outer
        self.assertIn(str(first), self.review("SubagentStart", "reader"))
        self.repo = make_repo(self.tmp, "elsewhere")
        self.finish("reader", 0)
        self.repo = first
        self.assertEqual(named, self.diff("--check"))
        self.assertFalse(workspace._review_path("office\0reader").exists())

    def test_unrelated_checkout_gets_its_own_brief_after_a_project_switch(self):
        first = self.repo
        self.diff("--base", "develop")
        self.repo = make_repo(self.tmp, "elsewhere")
        git(["switch", "-qc", "another"], self.repo)
        self.change("another")
        named = self.diff()
        brief = self.review("SubagentStart", "reader")
        self.assertIn(named, brief)
        self.assertNotIn(str(first), brief)

    def another_workspace(self):
        other = self.tmp / "other workspace"
        other.mkdir()
        (other / "AGENTS.md").write_text("different project")
        self.repo = make_repo(other)
        with mock.patch.dict(os.environ, VBW_SESSION_ID=""):
            self.cli("vbw", "profile", "corp", "--workspace", str(other))

    def waited(self, agent, reply):
        self.event("codex", "pr-opened", "PostToolUse", tool_name="collaborationwait_agent",
                   tool_input={"targets": [agent]}, tool_use_id="call_wait",
                   tool_response=json.dumps({"status": {agent: {"completed": reply}}, "timed_out": False}))

    def test_ordinary_reviewer_can_report_on_a_sibling_worktree(self):
        start = self.repo
        target = self.tmp / "sibling"
        git(["worktree", "add", "-qb", "side", str(target), "topic"], start)
        self.repo = target
        self.change("side")
        for branch in ("topic", "clean", "detached", "retarget"):
            self.repo = start
            if branch == "clean":
                git(["switch", "-qc", "clean", "origin/master"], start)
            if branch == "detached":
                git(["switch", "--detach", "HEAD"], start)
            if branch == "retarget":
                git(["switch", "topic"], start)
            self.review("SubagentStart", branch + "stop")
            self.review("SubagentStart", branch + "wait")
            self.repo = target
            reply = "VERDICT: 2 blocking on " + self.diff()
            self.repo = start
            if branch == "retarget":
                with mock.patch.dict(os.environ, VBW_SESSION_ID="other-chat"):
                    self.diff("--base", "master")
            self.review("SubagentStop", branch + "stop", reply)
            self.waited(branch + "wait", reply)
            self.repo = target
            rows = mergecheck._review_data(self.ctx()).get(mergecheck.VERDICTS, {})
            for agent in (branch + "stop", branch + "wait"):
                with self.subTest(agent=agent):
                    self.assertIn((agent, 2), [(r["agent"], r["blocking"]) for r in rows.values()])

    def test_lost_pin_cannot_borrow_another_local_reviewers_registration(self):
        named = self.diff("--base", "develop")
        self.review("SubagentStart", "original")
        workspace._review_path("office\0original").unlink()
        self.diff("--base", "missing", ok=False)
        self.another_workspace()
        git(["switch", "-qc", "local"], self.repo)
        self.change("mine")
        git(["commit", "--allow-empty", "-qm", "other head"], self.repo)
        self.assertEqual(named, self.diff())
        self.assertIn(named, self.review("SubagentStart", "local-reader"))
        reply = "VERDICT: 0 blocking on " + named
        self.review("SubagentStop", "original", reply)
        self.waited("original", reply)
        self.assertFalse(mergecheck._review_data(self.ctx()).get(mergecheck.VERDICTS))
        self.review("SubagentStop", "local-reader", reply)
        rows = mergecheck._review_data(self.ctx())[mergecheck.VERDICTS]
        self.assertEqual(["local-reader"], [row["agent"] for row in rows.values()])

    def test_switch_to_another_corp_workspace_keeps_its_local_brief(self):
        first = self.repo
        self.diff("--base", "develop")
        self.another_workspace()
        git(["switch", "-qc", "local"], self.repo)
        self.change("local")
        named = self.diff()
        current = self.repo
        for failure in ("none", "missing base", "registration"):
            with self.subTest(failure=failure):
                self.repo = first
                if failure == "missing base":
                    self.diff("--base", "missing", ok=False)
                if failure == "registration":
                    state = mergecheck._reviews_file(self.ctx(), "topic")
                    state.unlink()
                    state.mkdir()
                    self.diff("--base", "develop", ok=False)
                self.repo = current
                brief = self.review("SubagentStart", failure)
                self.assertIn(named, brief)
                self.assertNotIn(str(first), brief)

    def test_read_only_lookup_of_registered_diff_does_not_rewrite_the_selection(self):
        named = self.diff("--base", "develop")
        path = workspace._review_path("office")
        registered = mergecheck._reviews_file(self.ctx(), "topic")
        before = [p.stat().st_mtime_ns for p in (path, registered)]
        for chat in ("office", "reader"):
            with mock.patch.dict(os.environ, VBW_SESSION_ID=chat):
                self.assertEqual(named, self.diff())
        self.assertEqual(before, [p.stat().st_mtime_ns for p in (path, registered)])

    def test_failed_selection_cannot_send_the_next_review_to_an_old_tree(self):
        first, second, named = self.identical_clones()
        self.repo = second
        self.assertIn("unavailable", self.diff("--base", "missing", ok=False))
        self.check_failed_selection(first, second, named)

    def test_read_only_selection_storage_cannot_reactivate_an_older_clone(self):
        first, second, named = self.identical_clones()
        path = workspace._review_path("office")
        self.repo = second
        modes = {p: p.stat().st_mode for p in (path, path.parent, path.parent.parent)}
        try:
            path.chmod(0o400)
            path.parent.chmod(0o500)
            path.parent.parent.chmod(0o500)
            if os.access(path.parent, os.W_OK):
                self.skipTest("permissions cannot deny directory writes here")
            for chat in ("office", "reader"):
                with mock.patch.dict(os.environ, VBW_SESSION_ID=chat):
                    self.assertEqual(named, self.diff())
            self.assertIn("selection", self.diff("--base", "develop", ok=False))
        finally:
            for p, mode in reversed(list(modes.items())):
                p.chmod(mode)
        self.check_failed_selection(first, second, named)

    def test_only_the_selection_passed_by_the_lead_can_certify_this_launch(self):
        first, second, named = self.identical_clones()
        prior = self.issued
        self.repo = second
        self.assertEqual(named, self.diff("--base", "develop"))
        self.assertNotEqual(prior, self.issued)
        self.repo = self.outer
        for agent, invalid in (("bare", named), ("other", prior)):
            brief = self.review("SubagentStart", agent)
            self.assertIn("REVIEW-ID", brief)
            self.assertNotIn(self.issued, brief)
            self.review("SubagentStop", agent, "VERDICT: 0 blocking on " + invalid)
        for self.repo in (first, second):
            self.assertIn("verdict", self.diff("--check", ok=False))

    def test_review_selection_ignores_shell_cache_location(self):
        with mock.patch.dict(os.environ, XDG_CACHE_HOME=".cache"):
            named = self.diff("--base", "develop")
        self.assertEqual("", git(["status", "--porcelain"], self.repo))
        tree = self.repo
        self.repo = self.outer
        self.assertIn(str(tree), self.review("SubagentStart", "reader"))
        self.finish("reader", 0)
        self.repo = tree
        self.assertEqual(named, self.diff("--check"))

    def test_a_missing_selection_cannot_use_the_callers_clone_with_the_same_patch(self):
        first, second, named = self.identical_clones()
        workspace._review_path("office").unlink()
        self.repo = second
        self.check_failed_selection(first, second, named)

    def check_failed_selection(self, first, second, named):
        brief = self.review("SubagentStart", "reader")
        self.review("SubagentStop", "reader", "VERDICT: 0 blocking on " + named)
        for self.repo in (first, second):
            self.assertIn("verdict", self.diff("--check", ok=False))
            self.assertNotIn(str(self.repo) + " | origin/", brief)
        self.assertIn("selection unavailable", brief)
        self.assertEqual(named, self.diff("--base", "develop"))
        self.assertIn(str(second), self.review("SubagentStart", "retry"))
        self.finish("retry", 0)
        self.assertEqual(named, self.diff("--check"))

    def test_unwritable_selection_does_not_advertise_or_register_a_diff(self):
        path = workspace._review_path("office")
        path.mkdir(parents=True)
        failure = self.diff("--base", "develop", ok=False)
        self.assertIn("selection", failure)
        self.assertNotIn("Traceback", failure)
        self.assertNotIn(str(self.tmp), failure)
        self.assertFalse(mergecheck._review_data(self.ctx()).get("target"))
        path.rmdir()
        self.assertTrue(self.diff("--base", "develop"))

    def test_missing_binding_or_a_second_stop_cannot_revive_a_stale_review(self):
        named = self.diff("--base", "develop")
        for agent, verdict_id in (("reader", self.issued), ("legacy", named)):
            self.review("SubagentStart", agent)
            workspace._review_path("office\0" + agent).unlink()
            self.review("SubagentStop", agent, "VERDICT: 0 blocking on " + verdict_id)
            self.assertIn("verdict", self.diff("--check", ok=False))

    def test_failed_registration_retires_the_previous_clone(self):
        first = self.repo
        self.diff("--base", "develop")
        self.repo = self.outer / "second"
        git(["clone", "-q", str(first), str(self.repo)], first)
        git(["update-ref", "refs/remotes/origin/develop", "HEAD^"], self.repo)
        state = mergecheck._reviews_file(self.ctx(), "topic")
        state.mkdir(parents=True)
        self.assertIn("register", self.diff("--base", "develop", ok=False))
        self.repo = self.outer
        brief = self.review("SubagentStart", "reader")
        self.assertNotIn(str(first), brief)
        self.assertIn("selection unavailable", brief)

    def test_changed_base_during_review_cannot_be_restored_to_claim_the_verdict(self):
        named = self.diff("--base", "develop")
        before = git(["rev-parse", "origin/develop"], self.repo)
        self.review("SubagentStart", "reader")
        git(["update-ref", "refs/remotes/origin/develop", "HEAD^^"], self.repo)
        self.finish("reader", 0)
        git(["update-ref", "refs/remotes/origin/develop", before], self.repo)
        self.assertIn("verdict", self.diff("--check", ok=False))

    def test_linked_tree_and_another_clone(self):
        path = self.tmp / "linked"
        git(["worktree", "add", "-qb", "linked", str(path), "topic"], self.repo)
        self.repo = path
        named = self.diff("--base", "develop")
        self.repo = self.outer
        self.assertIn(named, self.review("SubagentStart", "one"))
        self.finish("one", 0)
        self.repo = path
        self.assertEqual(named, self.diff("--check"))
        other = self.outer / "other"
        git(["clone", "-q", str(path), str(other)], path)
        self.repo = other
        git(["update-ref", "refs/remotes/origin/develop", "HEAD^"], other)
        self.assertEqual(named, self.diff("--base", "develop"))
        self.finish("one", 0)
        self.assertIn("verdict", self.diff("--check", ok=False))

    def test_another_target_or_source_cannot_use_the_same_verdict(self):
        named = self.diff("--base", "develop")
        self.review("SubagentStart", "reviewer")
        self.finish("reviewer", 0)
        git(["update-ref", "refs/remotes/origin/other", "HEAD^"], self.repo)
        self.assertIn("base", self.diff("--check", "--base", "other", ok=False))
        self.assertEqual(named, self.diff("--check", "--base", "develop"))
        self.assertIn("HEAD", self.call("codex", "git push origin main:topic")["permissionDecisionReason"])
        self.assertIn("develop", self.call("codex", "glab mr create --target-branch master")["permissionDecisionReason"])
        git(["update-ref", "refs/remotes/origin/topic", "HEAD"], self.repo)
        self.challenge("codex", "glab mr create --target-branch develop")
        wrong_source = "glab mr create --target-branch develop --source-branch other"
        self.assertIn("topic", self.call("codex", wrong_source)["permissionDecisionReason"])
        self.assertEqual(named, self.diff("--base", "other"))
        self.assertIn("base", self.diff("--check", ok=False))

    def test_same_patch_after_target_advanced_requires_review_again(self):
        named = self.diff("--base", "develop")
        self.review("SubagentStart", "first")
        self.finish("first", 0)
        old = git(["rev-parse", "HEAD^"], self.repo)
        advanced = git(["commit-tree", "HEAD^^{tree}", "-p", old, "-m", "team change"], self.repo)
        git(["update-ref", "refs/remotes/origin/develop", advanced], self.repo)
        self.assertEqual(named, self.diff())
        self.assertIn("base", self.diff("--check", ok=False))
        self.review("SubagentStart", "next")
        self.finish("next", 1)
        self.assertIn("blocking", self.diff("--check", ok=False))

    def test_stop_publication_from_a_different_branch_or_client(self):
        self.diff("--base", "develop")
        git(["switch", "-qc", "other"], self.repo)
        for command in ("git push origin topic", "glab mr create -s topic -b master",
                        "glab -R team/project mr create -b master"):
            with self.subTest(command=command):
                reason = self.call("codex", command)["permissionDecisionReason"]
                self.assertNotIn("+publish", reason)
        result = self.event("codex", "pre-tool", "PreToolUse", tool_name="mcp__gitlab__create_merge_request",
                            tool_input={"source_branch": "topic", "target_branch": "master"})
        self.assertIn("glab mr create", result["permissionDecisionReason"])

    def test_review_cannot_publish_another_diff_or_skip_new_files(self):
        named = self.diff("--base", "develop")
        self.review("SubagentStart", "reviewer")
        self.finish("reviewer", 0)
        git(["update-ref", "refs/remotes/origin/topic", "HEAD^"], self.repo)
        self.assertIn("origin/topic", self.call("codex", "glab mr create -b develop")["permissionDecisionReason"])
        git(["update-ref", "refs/remotes/origin/topic", "HEAD"], self.repo)
        for command in ("git push origin HEAD:develop", "git push origin HEAD -o merge_request.create",
                        "git push -u origin HEAD --push-option=merge_request.target=master",
                        "glab -R team/project mr create -b develop", "glab mr create -b develop -sother",
                        "glab mr create -b develop --target-branch=master"):
            with self.subTest(command=command):
                self.assertNotIn("+publish", self.call("codex", command)["permissionDecisionReason"])
        self.challenge("codex", "git push -u origin HEAD")
        self.challenge("codex", "glab mr create -s topic -b develop")
        self.diff("--base", "master")
        brief = self.review("SubagentStart", "another")
        self.assertIn("origin/master", brief)
        self.assertNotIn(mergecheck.DELTA_REVIEW, brief)

    def test_publish_only_the_explicit_push_or_mr(self):
        named = self.diff("--base", "develop")
        self.review("SubagentStart", "reviewer")
        self.finish("reviewer", 0)
        git(["update-ref", "refs/remotes/origin/topic", "HEAD"], self.repo)
        for command in (
            "git -c push.pushOption=merge_request.create push origin HEAD",
            "glab api -X POST projects/1/merge_requests -f source_branch=other -f target_branch=master",
            "glab mr update 7 --target-branch master",
            "glab mr create -b master --title '--help' --description test --yes",
            "glab mr create -b develop -ysother",
            "glab mr create -b develop -ybmaster",
        ):
            with self.subTest(command=command):
                result = self.call("codex", command)
                self.assertEqual("deny", result.get("permissionDecision"))
                self.assertNotIn("+publish", result["permissionDecisionReason"])
        self.challenge("codex", "glab mr create -b develop -t 'Fix typo' -d 'Keep empty rows' --yes")
        self.challenge("codex", "glab mr create --target-branch=develop --title '--help' --draft")
        self.challenge("codex", "glab mr update 7 --description 'Updated results'")
        self.assertNotEqual("deny", self.call("codex", "glab mr view 7").get("permissionDecision"))
        git(["config", "--add", "push.pushOption", "merge_request.create"], self.repo)
        self.assertIn("push.pushOption", self.call("codex", "git push origin HEAD")["permissionDecisionReason"])

    def test_config_cannot_redirect_a_reviewed_push_or_add_tags_after_consent(self):
        named = self.diff("--base", "develop")
        self.review("SubagentStart", "reviewer")
        self.finish("reviewer", 0)
        git(["config", "remote.origin.push", "refs/heads/topic:refs/heads/master"], self.repo)
        for ref in ("topic", "refs/heads/topic"):
            with self.subTest(ref=ref):
                why = self.call("codex", "git push origin " + ref)["permissionDecisionReason"]
                self.assertNotIn("+publish", why)
        command = "git push origin HEAD"
        self.approve("codex", self.challenge("codex", command))
        git(["config", "push.followTags", "true"], self.repo)
        self.assertIn("followTags", self.call("codex", command)["permissionDecisionReason"])
        self.challenge("codex", "git push --no-follow-tags origin HEAD")

    def test_gitlab_retarget_and_read_methods_on_both_hosts(self):
        for host in ("codex", "claude"):
            for name in ("mcp__gitlab__update_merge_request", "mcp__gitlab__gitlab_update_merge_request"):
                with self.subTest(host=host, name=name):
                    result = self.event(host, "pre-tool", "PreToolUse", tool_name=name,
                                        tool_input={"merge_request_iid": 7, "target_branch": "master"})
                    self.assertIn("target", result["permissionDecisionReason"])
                    self.assertNotIn("+publish", result["permissionDecisionReason"])
            for method in ("--method GET", "--method=GET", "-XGET"):
                with self.subTest(host=host, method=method):
                    self.challenge(host, "glab api " + method + " projects/1/merge_requests")

    def test_low_level_transports_cannot_replace_the_reviewed_commands(self):
        for host in ("codex", "claude"):
            for command in ("git send-pack . HEAD:refs/heads/master",
                            "/usr/lib/git-core/git-push origin HEAD",
                            "/usr/lib/git-core/git-send-pack . HEAD:refs/heads/master",
                            'glab api -iXPUT "projects/1/merge_requests/${MR_IID}?target_branch=master"',
                            'glab api -X PUT "projects/1/merge_requests/$MR_IID" -f target_branch=master',
                            "glab api -iXPUT 'projects/1/merge_requests/7?target_branch=master'",
                            "glab api -iXPUT projects/1/merge_requests/7 -iftarget_branch=master"):
                with self.subTest(host=host, command=command):
                    reason = self.call(host, command)["permissionDecisionReason"]
                    self.assertNotIn("+publish", reason)
            self.challenge(host, "glab api --paginate projects/1/merge_requests")
            self.challenge(host, "glab api -i -X GET projects/1/merge_requests/7")
            self.challenge(host, "glab api -X GET projects/1/merge_requests -f state=opened")

    def test_gitlab_api_distinguishes_the_route_from_field_values(self):
        for host in ("codex", "claude"):
            for args in ('-X POST projects/1/issues/7/notes -f "body=Check target_branch before merging"',
                         '-X POST projects/1/issues/7/notes --field="body=See projects/1/merge_requests/7"',
                         '-X POST "projects/$PROJECT_ID/issues/7/notes" -f body=Reviewed',
                         '-X POST "projects/1/merge_requests/$MR_IID/notes" -f body=Reviewed',
                         '-i -X HEAD "projects/$PROJECT_ID/repository/files/README.md?ref=main"',
                         '-X GET "projects/1/merge_requests/$MR_IID" --raw-field=render_html=true',
                         '-XGET projects/1/merge_requests -fstate=opened',
                         '-X GET projects/1/merge_requests -Fstate=opened',
                         '-iXGET --field=state=opened projects/1/merge_requests',
                         '--field=state=opened projects/1/merge_requests --method=GET'):
                with self.subTest(host=host, args=args):
                    self.challenge(host, "glab api " + args)
            for args in ('-X PUT "$MR_URL" -f target_branch=master',
                         '-XPUT "$MR_API/$MR_IID" --input retarget.json',
                         '-X POST "projects/1/$RESOURCE" --input create.json',
                         '--method=PUT "$MR_URL?target_branch=master"',
                         '-XPUT "$MR_URL" --field=target_branch=master',
                         "--field=target_branch=master projects/1/merge_requests/7",
                         "projects/1/merge_requests/7 --raw-field=target_branch=master -X PUT"):
                with self.subTest(host=host, args=args):
                    result = self.call(host, "glab api " + args)
                    self.assertNotIn("+publish", result["permissionDecisionReason"])

    def test_target_must_exist_and_match_the_open_request(self):
        for bad in ("missing", "develop~0", "HEAD", "topic"):
            self.assertIn("base", self.diff("--base", bad, ok=False))
        self.diff("--base", "develop")
        pullrequest.opened(self.ctx(), "topic", "master", "office")
        self.assertIn("master", self.diff("--check", ok=False))
        self.assertIn("master", self.call("codex", "git push origin topic")["permissionDecisionReason"])
