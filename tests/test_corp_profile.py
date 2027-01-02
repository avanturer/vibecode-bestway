"""The same private work and one-action approvals on both hosts."""

import json
import os
import re
import subprocess
import sys
from itertools import product
from unittest import mock

from helpers import BIN, git, harness_matches, make_repo, sid
from test_codex_reads_its_own_manifest_and_hooks_file import codex_matches
from test_codex_gates_answer_as_codex_reads import CodexCase
from test_gitpolicy import write_targets
from vibecode_bestway import __version__, config, defects, gitctx, hookio, plan, quick, store, worktree


class CorpCase(CodexCase):
    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, {"CODEX_HOME": str(self.tmp / "private")})
        env.start()
        self.addCleanup(env.stop)
        self.outer = self.tmp / "Private folder"
        self.outer.mkdir()
        self.repo = self.main_root = make_repo(self.outer)
        self.rules = self.outer / "AGENTS.md"
        self.rules.write_text("private instruction", encoding="utf-8")
        self.cli("vbw", "profile", "corp")

    def cli(self, name, *args):
        p = subprocess.run([sys.executable, str(BIN / name), *args], cwd=self.repo,
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        return p.stdout

    def event(self, host, gate, name, **event):
        if name == "PreToolUse":
            manifest = "codex.json" if host == "codex" else "hooks.json"
            matches = codex_matches if host == "codex" else harness_matches
            path = BIN.parent / "hooks" / manifest
            groups = json.loads(path.read_text(encoding="utf-8"))["hooks"][name]
            if not any(matches(group["matcher"], event["tool_name"]) for group in groups
                       if any("/bin/pre-tool" in hook["command"] for hook in group["hooks"])):
                return {}
        p = subprocess.run([sys.executable, str(BIN / gate), "--host=" + host] if host == "codex"
                           else [sys.executable, str(BIN / gate)], cwd=self.repo,
                           input=json.dumps(dict(cwd=str(self.repo), session_id=event.pop("session_id", "office"),
                                                 hook_event_name=name, **event)),
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        return json.loads(p.stdout or "{}").get("hookSpecificOutput", {})

    def call(self, host, line, tool="Bash", **extra):
        return self.event(host, "pre-tool", "PreToolUse", tool_name=tool,
                          tool_input={"command": line}, **extra)

    def challenge(self, host, line, tool="Bash", word="publish"):
        said = self.call(host, line, tool)
        self.assertEqual(said.get("permissionDecision"), "deny", said)
        match = re.search(r"\+" + word + r" [a-f0-9]{12}", said["permissionDecisionReason"])
        self.assertTrue(match, said)
        return match.group()

    def approve(self, host, prompt):
        self.event(host, "prompt-capture", "UserPromptSubmit", prompt=prompt)

    def preview(self, host, tool, payload):
        args = [sys.executable, str(BIN / "pre-tool"), "--preview"]
        if host == "codex":
            args.append("--host=codex")
        result = subprocess.run(args, cwd=self.repo, capture_output=True, text=True,
                                env=dict(os.environ, VBW_SESSION_ID="office", CLAUDE_CODE_SESSION_ID="office"),
                                input=json.dumps({"tool_name": tool, "tool_input": payload}), timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)["hookSpecificOutput"]["permissionDecisionReason"]


class TestCorp(CorpCase):
    def test_leading_dash_in_directory_name_after_double_dash(self):
        target = make_repo(self.outer, name="-reports")
        for operand in ("-reports", "./-reports"):
            line = f"cd -- {operand} && echo test > result.txt"
            event = hookio.HookEvent({"cwd": str(self.outer), "tool_name": "Bash",
                                      "tool_input": {"command": line}})
            with self.subTest(placement=operand):
                self.assertEqual(os.path.realpath(hookio.placed(event).place), str(target.resolve()))
            with self.subTest(write=operand):
                self.assertIn(str(target.resolve() / "result.txt"), write_targets(line, self.outer))

    def test_preview_follows_the_directory_operand_after_the_option_terminator(self):
        self.cli("vbw", "profile", "corp", "--workspace", str(self.outer))
        target = make_repo(self.outer, name="-reports")
        self.repo = self.outer
        for host, operand in product(("claude", "codex"), ("-reports", "./-reports")):
            command = f"cd -- {operand} && glab mr update 7 --description reviewed"
            prompt = self.preview(host, "Bash", {"command": command})
            self.assertIn("different from the launch directory", prompt)
            self.approve(host, prompt.splitlines()[-1])
            git(["commit", "--allow-empty", "-qm", "change revision"], target)
            denied = self.call(host, command)
            self.assertEqual(denied.get("permissionDecision"), "deny")
            self.assertIn("does not match the approved action", denied["permissionDecisionReason"])
            self.approve(host, "cancel changed request")

    def test_preview_binds_the_launch_directory_even_when_the_target_does_not_move(self):
        self.cli("vbw", "profile", "corp", "--workspace", str(self.outer))
        cases = (("Bash", {"command": f'cd "{self.main_root}" && glab mr update 7 --description reviewed'}),
                 ("mcp__gitlab__update_merge_request", {"project_id": "sample", "iid": 7, "description": "reviewed"}))
        for host, (tool, payload) in product(("claude", "codex"), cases):
            def invoke():
                return self.event(host, "pre-tool", "PreToolUse", tool_name=tool, tool_input=payload)

            self.repo = self.outer
            prompt = self.preview(host, tool, payload)
            self.assertIn("launch directory", prompt)
            self.assertIn("different" if tool == "Bash" else "client", prompt)
            self.assertNotIn(str(self.outer), prompt)
            code = prompt.splitlines()[-1]
            self.approve(host, code)
            self.repo = self.main_root
            denied = invoke()
            self.assertEqual(denied.get("permissionDecision"), "deny")
            reason = denied["permissionDecisionReason"]
            self.assertIn("does not match the approved action", reason)
            self.assertNotIn(code, reason)
            self.assertIn("another action", self.preview(host, tool, dict(payload, extra="other")))
            self.approve(host, "cancel changed request")
            self.repo = self.outer
            fresh = self.preview(host, tool, payload).splitlines()[-1]
            self.approve(host, fresh)
            self.assertNotEqual(invoke().get("permissionDecision"), "deny")
            self.assertEqual(invoke().get("permissionDecision"), "deny")
            self.assertRegex(self.preview(host, tool, payload), r"\+publish [0-9a-f]{12}$")
            self.approve(host, self.preview(host, tool, payload).splitlines()[-1])
            if tool == "Bash":
                git(["commit", "--allow-empty", "-qm", "change revision"], self.main_root)
            else:
                payload = dict(payload, description="edited")
            self.assertIn("does not match the approved action", invoke()["permissionDecisionReason"])
            self.approve(host, "cancel changed request")

    def test_corp_status_separates_sync_from_an_observed_hook(self):
        self.cli("vbw", "profile", "corp", "--workspace", str(self.outer))
        for self.repo in (self.main_root, self.outer):
            status = self.cli("vbw", "codex", "status")
            self.assertIn("hook execution: unverified", status)
            self.assertIn("SessionStart", status)
            self.assertIn("background update", status)
            self.assertNotIn(f"Corp SessionStart {__version__}", status)

    def test_profile_is_local_and_no_plugin_files_reach_the_diff(self):
        ctx = self.ctx()
        self.assertEqual(config.profile(ctx), "corp")
        self.assertFalse(quick.lite(str(ctx.common_dir)))
        self.assertTrue(config.load(ctx).protect_trunk)
        self.assertEqual(defects.mode(ctx), defects.OFF)
        self.assertIn("off", self.cli("vbw-report", "send"))
        self.cli("vbw-plan", "add", "Private experiment")
        self.assertIn("Private experiment", [card.title for card in plan.load_all(ctx)])
        for folder in (plan.plan_dir(ctx), store.checkpoint_dir(ctx), store.tier_a(ctx, "attempts")):
            self.assertTrue(folder.is_relative_to(ctx.common_dir), folder)
        self.assertEqual("", git(["status", "--porcelain"], self.repo))
        self.cli("vbw", "profile", "full")
        self.assertEqual(config.profile(ctx), "full")
        self.assertFalse(plan.load_all(ctx))

    def test_a_fresh_clone_inherits_the_folder_and_does_not_copy_private_setup(self):
        self.cli("vbw", "profile", "corp", "--workspace", str(self.outer))
        self.repo = self.main_root = make_repo(self.outer, "another")
        ctx = self.ctx()
        store.tier_b(ctx, "profile.json").unlink()
        self.assertEqual(config.profile(ctx), "corp")
        self.assertIn(str(self.rules.resolve()), self.cli("vbw", "profile"))
        self.event("claude", "setup", "Setup")
        (self.repo / ".env").write_text("PRIVATE=example")
        (self.repo / ".worktreeinclude").write_text(".env")
        before = git(["status", "--porcelain"], self.repo)
        path, why = worktree.make_tree(ctx, "feature", "feature")
        self.assertFalse(why)
        self.assertFalse(path.is_relative_to(self.repo))
        worktree.furnish(ctx, path, "unused")
        self.assertFalse((path / ".env").exists())
        self.assertEqual(before, git(["status", "--porcelain"], self.repo))
        self.assertEqual(config.profile(gitctx.resolve(path)), "corp")
        self.repo = path
        self.rules.unlink()
        for host in ("claude", "codex"):
            self.assertIn("unavailable", self.call(host, "glab mr approve 7")["permissionDecisionReason"])

    def test_tracker_writes_need_one_approval_and_reads_remain_free(self):
        for host in ("codex", "claude"):
            for action in ("get_issue", "list_transitions", "search_issues", "get_issue_links"):
                result = self.call(host, "query", "mcp__jira__" + action)
                self.assertNotEqual(result.get("permissionDecision"), "deny", result)
            for action in ("transition_issue", "jira_link_issues", "move_ticket"):
                with self.subTest(host=host, action=action):
                    tool = "mcp__jira__" + action
                    code = self.challenge(host, "issue 1", tool)
                    self.approve(host, code)
                    self.assertNotEqual(self.call(host, "issue 1", tool).get("permissionDecision"), "deny")
                    self.challenge(host, "issue 1", tool)

    def test_team_attribution_rule_precedes_approval_without_blocking_technical_mentions(self):
        credit = "Co-Authored-By: Code Assistant <bot@example.org>"
        footer = "🤖 Generated with [Example Agent Codex](https://example.org)"
        for host in ("codex", "claude"):
            for tool, fields in (
                ("Bash", {"command": f'git commit -m "Fix totals" -m "{credit}"'}),
                ("Bash", {"command": f'git commit --message="Fix totals\n\n{credit}"'}),
                ("Bash", {"command": f'glab mr create --description="{footer}"'}),
                ("Bash", {"command": f'glab mr create -d="{footer}"'}),
                ("Bash", {"command": f'glab api projects/1/issues/7/notes -f body="{footer}"'}),
                ("Bash", {"command": f'gh api repos/team/project/issues/7/comments --field=body="{footer}"'}),
                ("Bash", {"command": f'glab mr create --description "---\n{footer}"'}),
                ("mcp__gitlab__create_merge_request", {"description": "Fix totals\n\n" + footer}),
                ("mcp__jira__create_issue", {"description": "Fix totals\nGenerated by Codex"}),
                ("mcp__jira__create_issue", {"fields": {"description": footer}}),
            ):
                with self.subTest(host=host, tool=tool, fields=fields):
                    result = self.event(host, "pre-tool", "PreToolUse", tool_name=tool, tool_input=fields)
                    self.assertEqual(result.get("permissionDecision"), "deny", result)
                    self.assertIn("attribution", result["permissionDecisionReason"])
                    self.assertNotRegex(result["permissionDecisionReason"], r"\+(commit|publish)")
            self.challenge(host, 'git commit -m "Fix Codex export parsing"', word="commit")
            self.challenge(host, 'glab mr note 7 -m "Test Co-Authored-By parsing"')
            self.assertNotEqual(self.call(host, f'git log --grep="{credit}"').get("permissionDecision"), "deny")

    def test_tracker_and_attribution_rules_do_not_change_linked_full_or_lite(self):
        self.cli("vbw", "profile", "full", "--workspace", str(self.outer))
        for profile in ("full", "lite"):
            self.cli("vbw", "profile", profile)
            self.challenge("codex", 'glab mr create --description "Generated by Codex"')
            result = self.call("codex", "issue 1", "mcp__jira__transition_issue")
            self.assertNotEqual(result.get("permissionDecision"), "deny", result)

    def test_a_link_and_host_are_part_of_the_approval(self):
        cmd = "glab mr note 7 -m preview"
        code = self.challenge("claude", cmd)
        self.approve("codex", code)
        self.challenge("claude", cmd)
        self.approve("claude", self.challenge("claude", cmd))
        self.cli("vbw", "profile", "corp", "--workspace", str(self.outer))
        self.challenge("claude", cmd)
        self.repo = self.outer
        self.challenge("claude", cmd)
        self.assertIn("off", self.cli("vbw-report", "send"))

    def test_staged_content_is_part_of_the_one_commit_approval(self):
        tree = self.tmp / "feature"
        git(["worktree", "add", "-qb", "feature", str(tree)], self.repo)
        self.repo = tree
        cmd = 'git commit -m "Fix empty input"'
        for host in ("claude", "codex"):
            (tree / "code").write_text(host)
            git(["add", "code"], tree)
            self.approve(host, self.challenge(host, cmd, word="commit"))
            (tree / "code").write_text(host + " changed")
            git(["add", "code"], tree)
            self.approve(host, self.challenge(host, cmd, word="commit"))
            result = self.call(host, cmd)
            self.assertNotEqual(result.get("permissionDecision"), "deny", result)
            self.challenge(host, cmd, word="commit")

    def test_visible_actions_are_separate_and_local_experiments_stay_local(self):
        for host in ("claude", "codex"):
            for cmd in ("git diff", "glab mr view 7", "python -m unittest", "git log -3"):
                self.assertNotEqual(self.call(host, cmd).get("permissionDecision"), "deny")
            self.challenge(host, "sbatch training.sh")
            for cmd in ("git push origin feature", "glab mr create -t Title"):
                self.assertIn("diff-id --base", self.call(host, cmd)["permissionDecisionReason"])
            self.challenge(host, "message", "mcp__gitlab__create_issue")
            cmd = "glab mr note 7 -m preview"
            self.approve(host, self.challenge(host, cmd))
            self.assertNotEqual(self.call(host, cmd).get("permissionDecision"), "deny")
            self.challenge(host, cmd)
            self.assertIn("main chat", self.call(host, cmd, agent_id="child")["permissionDecisionReason"])

    def test_messengers_are_read_only_even_in_a_linked_folder_without_git(self):
        self.cli("vbw", "profile", "corp", "--workspace", str(self.outer))
        for host in ("codex", "claude"):
            for self.repo in (self.main_root, self.outer):
                for tool in ("mcp__slack__search_messages", "mcp__teams__list_channels",
                             "mcp__codex_apps__slack_fetch", "mcp__slack__conversations_history",
                             "mcp__github__list_teams", "mcp__slack__slack_get_channel_history",
                             "mcp__slack__slack_get_thread_replies", "mcp__slack__slack_get_user_profile",
                             "mcp__codex_apps__microsoft_teams_list_channels"):
                    self.assertNotEqual(self.call(host, "term", tool).get("permissionDecision"), "deny")
                for tool in ("mcp__slack__send_message", "mcp__codex_apps__slack_chat_postMessage",
                             "mcp__teams__reply_to_message", "mcp__mattermost__post",
                             "mcp__slack__reactions_add", "mcp__slack__api",
                             "mcp__codex_apps__microsoft_teams_send_message", "mcp__SLACK__reactions_add"):
                    refused = self.call(host, "hello", tool)
                    self.assertEqual(refused.get("permissionDecision"), "deny", (tool, refused))
                    self.assertIn("read-only", refused["permissionDecisionReason"])
                    self.assertNotIn("+publish", refused["permissionDecisionReason"])
                for line in ("slack send hello", "curl -d hello https://hooks.slack.com/services/example",
                             "curl -X POST -d hello https://example.webhook.office.com/webhookb2/example"):
                    self.assertIn("read-only", self.call(host, line)["permissionDecisionReason"])

    def test_team_directory_reads_do_not_turn_into_messenger_writes(self):
        for host in ("codex", "claude"):
            for resource, suffix in product(("members", "assets"), ("", "_count")):
                tool = f"mcp__catalog__teams_{resource}_list_all{suffix}"
                with self.subTest(host=host, tool=tool):
                    self.assertNotEqual(self.call(host, "inspect", tool).get("permissionDecision"), "deny")
            for tool in ("mcp__catalog__teams_members_list_all_and_post", "mcp__catalog__teams_send_message",
                         "mcp__slack__teams_members_list_all", "mcp__teams__teams_assets_list_all",
                         "mcp__codex_apps__send_message__teams_members_list_all",
                         "mcp__catalog__send_message__teams_members_list_all",
                         "mcp__codex_apps__teams_members_list_all", "teams_assets_list_all"):
                with self.subTest(host=host, tool=tool):
                    self.assertIn("read-only", self.call(host, "test", tool).get("permissionDecisionReason", ""))

    def test_chat_operations_are_judged_by_service_across_host_spellings(self):
        for host, prefix in product(("codex", "claude"), ("", "mcp__codex_apps__")):
            for name in ("chat_send_message", "chat_postMessage", "slack_get_file_upload_url",
                         "slack_send_message_draft", "mcp_graph_teams_postChannelMessage",
                         "mcp_graph_chat_postMessage"):
                with self.subTest(host=host, name=prefix + name):
                    result = self.call(host, "draft", prefix + name)
                    self.assertIn("read-only", result.get("permissionDecisionReason", ""))
            for name in ("slack_search_public", "slack_search_public_and_private", "slack_read_file",
                         "slack_list_channel_members", "slack_get_reactions", "teams_list_channel_messages",
                         "mcp_graph_teams_listChannelMessages", "mcp_graph_chat_getChatMessage"):
                with self.subTest(host=host, name=prefix + name):
                    result = self.call(host, "inspect", prefix + name)
                    self.assertNotEqual(result.get("permissionDecision"), "deny", result)

    def test_project_map_is_private_replaceable_and_shared_only_inside_the_clone(self):
        def replace(revision, body, ok=True):
            result = subprocess.run([sys.executable, str(BIN / "vbw"), "project", "--replace", revision],
                                    input=body.encode(), cwd=self.repo, capture_output=True, timeout=30)
            self.assertEqual(result.returncode == 0, ok, result.stderr)

        self.assertIn("revision 0", self.cli("vbw", "project"))
        replace("0", "Цель проекта\nOwner A")
        first = self.cli("vbw", "project")
        self.assertIn("Цель проекта", first)
        self.cli("vbw-reindex")
        self.assertEqual(self.cli("vbw", "project"), first)
        revision = first.splitlines()[0].split()[-1]
        tree = self.tmp / "second"
        git(["worktree", "add", "-qb", "feature", str(tree)], self.repo)
        self.repo = tree
        self.assertEqual(self.cli("vbw", "project"), first)
        replace(revision, "Owner B")
        replace(revision, "stale", ok=False)
        self.repo = self.main_root
        current = self.cli("vbw", "project")
        self.assertIn("Owner B", current)
        self.assertNotIn("Owner A", current)
        revision = current.splitlines()[0].split()[-1]
        replace(revision, "ghp_" + "Zx8Lq2Wv9Rt4Yp1NZx8Lq2Wv9Rt4Yp1NAbCd", ok=False)
        replace(revision, "x" * 10000, ok=False)
        replace(revision, "", ok=False)
        self.assertEqual(self.cli("vbw", "project"), current)
        self.assertEqual(git(["status", "--porcelain"], self.repo), "")
        self.cli("vbw", "profile", "full")
        replace(revision, "other profile", ok=False)
        self.repo = make_repo(self.outer, "another")
        self.cli("vbw", "profile", "corp")
        self.assertIn("revision 0", self.cli("vbw", "project"))

    def test_web_research_does_not_inherit_the_project_prompt_or_card(self):
        ctx = self.ctx()
        self.event("codex", "session-start", "SessionStart", source="startup")
        self.approve("codex", "Implement the private feature MESSAGE-MARK in our repo")
        card = plan.add(ctx, "Private CARD-MARK", paths=["internal.py"], done_when="checked")
        _, error = plan.claim(ctx, card.id, sid(self.repo, "office"), ctx.branch)
        self.assertFalse(error)
        for host in ("claude", "codex"):
            prefix = "" if host == "codex" else "vibecode-bestway:"
            for role in ("web-researcher", "independent-reviewer"):
                text = self.event(host, "subagent-brief", "SubagentStart", agent_type=prefix + role,
                                  agent_id=role)["additionalContext"]
                for mark in ("CARD-MARK", "MESSAGE-MARK"):
                    self.assertEqual(mark in text, role == "independent-reviewer", (host, role, mark))

    def test_git_messages_are_values_and_later_flags_can_enable_a_commit(self):
        tree = self.tmp / "branch"
        git(["worktree", "add", "-qb", "feature", str(tree)], self.repo)
        self.repo = tree
        git(["config", "pull.rebase", "true"], tree)
        (tree / "code").write_text("staged")
        git(["add", "code"], tree)
        for host in ("claude", "codex"):
            for command in ("git pull --no-commit . main", "git commit -m --dry-run", "git commit --dry-run --no-dry-run -m Title",
                            "git merge --no-ff --no-commit --commit -m Title main",
                            "git merge --ff-only --no-ff main",
                            "git merge --no-ff -m --squash main"):
                with self.subTest(host=host, command=command):
                    self.challenge(host, command, word="commit")
            for command in ("git commit -m Title --dry-run", "git commit --no-dry-run --dry-run -m Title",
                            "git commit --dry-run --short", "git commit --dry-run -a",
                            "git commit --dry-run -- code", "git merge --squash --no-edit main",
                            "git cherry-pick -n -x main", "git merge --no-ff --no-commit main"):
                with self.subTest(host=host, command=command):
                    result = self.call(host, command)
                    self.assertNotEqual(result.get("permissionDecision"), "deny", result)

    def test_experiment_review_matches_exact_scope_code_and_cell_order_outside_git(self):
        def run(*args, ok=True):
            result = subprocess.run([sys.executable, str(BIN.parent / "corp" / "experiment.py"), *args],
                                    cwd=self.outer, capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode == 0, ok, result.stderr)
            return result.stdout.strip()

        files = ["scope", "cell 1", "cell 2", "requirements"]
        for path in files:
            (self.outer / path).write_text(path)
        digest = run(*files)
        self.assertRegex(digest, r"^[a-f0-9]{64}$")
        check = ["--check", "EXPERIMENT READY " + digest]
        run(*check, *files)
        run(*check, files[0], files[2], files[1], files[3], ok=False)
        run("--check", "", *files, ok=False)
        run("--check", "BLOCKED " + digest, *files, ok=False)
        for path in files:
            (self.outer / path).write_text("changed")
            run(*check, *files, ok=False)
            (self.outer / path).write_text(path)
        run(*check, *files)
        moved = self.outer / "copy"
        moved.write_bytes((self.outer / files[1]).read_bytes())
        run(*check, files[0], str(moved), *files[2:], ok=False)
        run(*check, *files)
        run(files[0], ok=False)
        run(*files, "missing", ok=False)
        run(*files, ".", ok=False)

    def test_preview_prepares_one_exact_reply_without_executing_or_spending_it(self):
        for host in ("codex", "claude"):
            for command, word in (("git commit -m local", "+commit"), ("glab mr note 7 -m draft", "+publish")):
                def preview():
                    return self.preview(host, "Bash", {"command": command})

                before = git(["rev-parse", "HEAD"], self.repo)
                prompt = preview()
                self.assertIn("plain text", prompt)
                self.assertIn("suggested replies", prompt)
                match = re.search(r"(?m)^\+(?:commit|publish) [a-f0-9]{12}$", prompt)
                self.assertIsNotNone(match)
                code = match.group()
                self.assertTrue(code.startswith(word))
                self.approve(host, f"`{code}`")
                retry = preview()
                self.assertNotIn(code, retry)
                self.assertIn("backticks", retry)
                self.approve(host, f"<answer>{code}</answer>")
                self.assertNotIn(code, preview())
                code = self.challenge(host, command, word=word[1:])
                self.assertIn(code, preview())
                self.approve(host, code)
                self.assertIn("already approved", preview())
                self.assertEqual(before, git(["rev-parse", "HEAD"], self.repo))
                self.assertNotEqual(self.call(host, command).get("permissionDecision"), "deny")
                self.assertNotEqual(code, self.challenge(host, command, word=word[1:]))
                self.approve(host, "cancel before next case")

    def test_retry_keeps_one_pending_code_without_extending_or_reusing_it(self):
        for host in ("codex", "claude"):
            cmd = "glab mr note 7 -m preview"
            code = self.challenge(host, cmd)
            path = next(p for p in (self.tmp / "private").rglob("*.json")
                        if p.parent.name == "publish" and json.loads(p.read_text()).get("code") == code.split()[1])
            record = json.loads(path.read_text())
            record["at"] -= 60
            path.write_text(json.dumps(record))
            self.assertEqual(self.challenge(host, cmd), code)
            self.assertEqual(json.loads(path.read_text()), record)
            record["at"] = 0
            path.write_text(json.dumps(record))
            self.assertNotEqual(self.challenge(host, cmd), code)
            code = self.challenge(host, cmd)
            self.assertNotEqual(self.challenge(host, cmd + "2"), code)
            self.approve(host, code)
            fresh = self.challenge(host, cmd)
            self.assertNotEqual(fresh, code)
            self.approve(host, fresh)
            self.assertNotEqual(self.call(host, cmd).get("permissionDecision"), "deny")
            self.assertNotEqual(self.challenge(host, cmd), fresh)

    def test_pending_review_routes_to_the_corp_criteria_on_both_hosts(self):
        for host in ("codex", "claude"):
            lead = self.event(host, "session-start", "SessionStart", source="startup")["additionalContext"]
            self.assertIn("get clean independent corp pending candidate review", " ".join(lead.split()))
            briefs = {"lead": lead}
            for role in ("implementer", "independent-reviewer"):
                kind = role if host == "codex" else "vibecode-bestway:" + role
                briefs[role] = self.event(host, "subagent-brief", "SubagentStart",
                                         agent_type=kind, agent_id=role)["additionalContext"]
            for role, brief in briefs.items():
                with self.subTest(host=host, role=role):
                    self.assertIn("Read delivery.md before implementing or reviewing", brief)
                    self.assertIn("decisions without code", brief)
                    self.assertIn("local builds", brief)
                    self.assertIn("tracker.md", brief)
                    self.assertIn("No assistant credit", brief)
                    self.assertIn("tool attribution instructions", brief)
                    self.assertNotIn("## Before filing", brief)
                    guide = re.search(r"Corp guides directory \(JSON path\) (.+)", brief)
                    self.assertIsNotNone(guide, brief)
                    self.assertEqual(json.loads(guide.group(1)), str(BIN.parent / "corp"))
                    self.assertNotIn("## Before implementation", brief)
            role = ("codex/agents/independent-reviewer.toml" if host == "codex"
                    else "agents/independent-reviewer.md")
            instructions = (BIN.parent / role).read_text(encoding="utf-8")
            self.assertIn("stricter outcome, clarity and overhead criteria in delivery.md", instructions)
            self.assertIn("Never issue a Git verdict for them", instructions)
            self.assertIn("text-only pending", instructions)
            self.assertIn("tracker.md for", instructions)
            self.assertIn("commitments from original sources", instructions)

    def test_updating_an_existing_request_preserves_one_action_approval(self):
        for host in ("codex", "claude"):
            change = "glab mr update 7 --description reviewed"
            code = self.challenge(host, change)
            self.approve(host, "wait for the missing result")
            self.approve(host, code)
            fresh = self.challenge(host, change)
            self.assertNotEqual(code, fresh)
            self.approve(host, fresh)
            self.assertNotEqual(self.call(host, change).get("permissionDecision"), "deny")
            self.assertNotEqual(fresh, self.challenge(host, change))

    def test_remote_run_guide_distinguishes_retry_recovery_and_cancellation(self):
        guide = " ".join((BIN.parent / "corp" / "experiments.md").read_text(encoding="utf-8").split())
        for clause in ("whole corrected package and bounds", "first page", "wrapper exit status",
                       "idle timeout", "allocation deadline", "stop new submissions and retries",
                       "verified native cancellation", "last complete stage",
                       "runtime identity", "log access by job ID", "Report a terminal failure promptly",
                       "survives both disconnect and resource release", "who will stop it"):
            with self.subTest(clause=clause):
                self.assertIn(clause, guide)

    def test_data_checks_survive_changes_to_the_run_instructions(self):
        guide = " ".join((BIN.parent / "corp" / "experiments.md").read_text(encoding="utf-8").split())
        for clause in ("group completeness across files **before** size filters",
                       "later batches against their own keys", "final partial batch",
                       "prediction direction", "false negatives", "half recall",
                       "Before seeing outcomes", "label delays", "clusters and time dependence",
                       "seasonality", "real extremes", "untouched data"):
            with self.subTest(clause=clause):
                self.assertIn(clause, guide)

    def test_tracker_guide_covers_the_card_itself_and_its_lifecycle(self):
        guide = " ".join((BIN.parent / "corp" / "tracker.md").read_text(encoding="utf-8").split())
        for phrase in ("duplicate", "required fields", "confirmed parent", "assignee",
                       "independent corp pending candidate review", "exact", "automation",
                       "no tracker, use its usual handoff", "without the chat",
                       "what counts as done and where to verify", "who needs to act",
                       "skip the write unless the workflow requires it or a fact is wrong",
                       "combine related changes", "raise urgent blockers promptly",
                       "amend only the affected text", "keep the reason and any earlier result",
                       "preserve colleagues' edits", "skip a change already made",
                       "+publish", "read back", "original outcome"):
            self.assertIn(phrase, guide.lower())
        delivery = " ".join((BIN.parent / "corp" / "delivery.md").read_text(encoding="utf-8").split())
        self.assertIn("exact commit message", delivery)
        self.assertIn("Co-Authored-By", delivery)

    def test_team_review_criteria_in_the_bundled_guide(self):
        guide = (BIN.parent / "corp" / "delivery.md").read_text(encoding="utf-8")
        policy = " ".join(guide.split())
        self.assertIn("A check interval never limits consent", policy)
        self.assertIn("defeats the goal", policy)
        self.assertIn("Block concrete avoidable complexity or obscured behaviour", policy)
        self.assertIn("Require clean independent review", policy)
        self.assertIn("what actually merged", policy)
        self.assertIn("language and style separately", policy)
        self.assertIn("real services, local runs and test doubles", policy)
        self.assertIn("Before adding code, compare", policy)
        self.assertIn("Reuse an existing function when its contract fits", policy)
        self.assertIn("Each test should catch a distinct failure", policy)
        self.assertIn("State what was mocked", policy)
        self.assertIn("one commit with its tests", policy)
        self.assertIn("reviewed and reverted independently", policy)
        self.assertIn("Scale MR text to the change", policy)
        self.assertIn("changed or unverified", policy)
        self.assertIn("commitments to the recipient", policy)
        for clause in ("task key or a stable name", "preserve other open tasks",
                       "flag any recovery gap", "decisions since the last check",
                       "resolve conflicts by authority and date", "sources they can actually read",
                       "even those missing from the map", "original discussions and later replies",
                       "use excerpts for navigation", "give their source, date, context and coverage",
                       "limits of partial evidence", "follow the original threads through later decisions",
                       "final wording after shortening against every promise"):
            with self.subTest(clause=clause):
                self.assertIn(clause, policy.lower())
        self.assertIn("different records", policy)
        self.assertIn("existing MR", policy)
        self.assertNotIn("that HEAD and use `glab mr create", policy)

    def test_codex_selects_evidence_before_returning_large_results_in_every_profile(self):
        for profile in ("corp", "full", "lite"):
            self.cli("vbw", "profile", profile)
            for source in ("startup", "resume", "compact"):
                with self.subTest(profile=profile, source=source):
                    text = self.event("codex", "session-start", "SessionStart", source=source)["additionalContext"]
                    lead = text.partition(hookio.PROVENANCE)[0]
                    self.assertIn("Select fields or ranges at source", lead)
                    self.assertIn("Filter large results before text()", lead)
                    self.assertIn("full diff coverage, errors, statuses, verdicts and pending IDs", lead)
                    self.assertIn("matching role, worktree, path, scope and verified content", lead)
                    self.assertIn("Reread if unsure, incomplete or required", lead)

    def test_team_delivery_instructions_stay_out_of_other_profiles(self):
        for profile in ("lite", "full"):
            self.cli("vbw", "profile", profile)
            for host in ("codex", "claude"):
                lead = self.event(host, "session-start", "SessionStart", source="startup")
                self.assertNotIn("Corp SessionStart", lead.get("additionalContext", ""))
                self.assertNotIn("delivery.md", lead.get("additionalContext", ""))
                self.assertNotIn("Corp guides directory", lead.get("additionalContext", ""))
                self.assertNotIn("tracker.md", lead.get("additionalContext", ""))
                self.assertNotIn("No assistant credit", lead.get("additionalContext", ""))

    def test_browser_work_is_agent_reviewed_and_opaque_launchers_stay_guarded(self):
        for host in ("codex", "claude"):
            for action in ("browser_snapshot", "browser_click", "browser_type"):
                result = self.call(host, "personal session", "mcp__browser__" + action)
                self.assertNotEqual(result.get("permissionDecision"), "deny", result)
            for prefix in ("mcp__jupyter__", "mcp__codex_apps__jupyter_", "mcp__JupyterHub__", "mcp__JUPYTER__"):
                for action in ("start_server", "create_session", "run_cell", "execute_cell",
                               "insert_execute_code_cell", "delete_session"):
                    with self.subTest(tool=prefix + action, host=host):
                        self.challenge(host, "unknown runtime", prefix + action)
                for action in ("list_sessions", "get_server_status", "read_notebook"):
                    result = self.call(host, "inspect", prefix + action)
                    self.assertNotEqual(result.get("permissionDecision"), "deny", result)

    def test_only_native_codex_thread_updates_skip_the_publication_prompt(self):
        for tool, args in (
            ("codex_app__update_up_next", {"status": "Waiting", "history_summary": "Checked"}),
            ("codex_app__update_up_next", {"status": None}),
            ("mcp__codex_app__update_up_next", {"status": "Checking", "history_summary": "Validation pending"}),
            ("mcp__codex_app__update_up_next", {"status": "Ready", "result_ready": True}),
            ("mcp__codex_app__update_up_next", {"status": None}),
            ("goals__create_goal", {"objective": "Inspect", "token_budget": 100}),
            ("goals__update_goal", {"status": "complete"}),
        ):
            result = self.event("codex", "pre-tool", "PreToolUse", tool_name=tool, tool_input=args)
            self.assertNotEqual(result.get("permissionDecision"), "deny", result)
            for host, name, fields in (
                ("claude", tool, args),
                ("codex", "other__" + tool.split("__")[-1], args),
                ("codex", "mcp__other__" + tool.split("__")[-1], args),
                ("codex", tool, dict(args, threadId="other")),
            ):
                decision = self.event(host, "pre-tool", "PreToolUse", tool_name=name, tool_input=fields)
                self.assertIn("+publish", decision.get("permissionDecisionReason", ""), (name, decision))

    def test_local_previews_do_not_need_a_publication_code(self):
        for line in ("curl -sS http://127.0.0.1:8080/health", "curl http://localhost:8000/",
                     "git commit --dry-run -m Title", "git merge --squash feature"):
            result = self.call("claude", line)
            self.assertNotIn("+commit", result.get("permissionDecisionReason", ""))
            self.assertNotIn("+publish", result.get("permissionDecisionReason", ""))
            self.assertNotIn("Stage the reviewed", result.get("permissionDecisionReason", ""))
        self.challenge("claude", "curl http://localhost.example.com")
        self.challenge("claude", "curl -d test http://localhost:8000/")

    def test_long_checkpoint_keeps_the_recovery_path_and_worktree_identity(self):
        outer = self.outer / ("component-" * 8) / ("workstream-" * 8)
        outer.mkdir(parents=True)
        (outer / "AGENTS.md").write_text("private instruction", encoding="utf-8")
        self.repo = make_repo(outer)
        self.cli("vbw", "profile", "corp", "--workspace", str(outer))
        tree = self.tmp / "feature"
        git(["worktree", "add", "-qb", "feature", str(tree)], self.repo)
        self.repo = tree
        self.event("codex", "session-start", "SessionStart", source="startup")
        for n in range(4):
            self.approve("codex", f"Review {n} " + "check both inputs and the public result " * 9)
        for n in range(15):
            (tree / (f"example_{n}_" + "long_path_" * 8 + ".txt")).write_text("test", encoding="utf-8")
        self.event("codex", "checkpoint", "PreCompact", trigger="auto")
        text = self.event("codex", "session-start", "SessionStart", source="compact")["additionalContext"]
        self.assertIn("Review 3", text)
        files = text.index("## Files changed since baseline")
        self.assertIn(f"the whole checkpoint is in {store.checkpoint_dir(self.ctx())}/]", text[:files])
        identity = "repo feature | branch feature | baseline " + git(["rev-parse", "HEAD"], tree)[:12]
        self.assertIn(identity, text[:files])
        self.assertLessEqual(len(text), hookio.MAX_ADDITIONAL_CONTEXT_CHARS)

    def test_rules_follow_restarts_and_worktrees_but_stay_out_of_web_briefs(self):
        self.cli("vbw", "profile", "corp", "--workspace", str(self.outer))
        tree = self.tmp / "feature"
        git(["worktree", "add", "-qb", "feature", str(tree)], self.repo)
        rules_path = json.dumps(str(self.rules.resolve()), ensure_ascii=False)
        for host in ("claude", "codex"):
            for self.repo, source in product((self.outer, self.main_root, tree), ("startup", "resume", "compact")):
                text = self.event(host, "session-start", "SessionStart", source=source)["additionalContext"]
                self.assertEqual(text.count(f"Corp SessionStart {__version__}"), 1)
                self.assertIn("+commit", text)
                self.assertIn("experiments.md", text)
                self.assertIn("delivery.md", text)
                self.assertIn("messengers are strictly read-only", text)
                policy = " ".join(text.split())
                self.assertNotIn("Handle private work yourself", policy)
                self.assertIn("Prefer approved structured reads over the browser when sufficient", policy)
                self.assertIn("Verify the operation in the target session", policy)
                self.assertIn("one owner per shared window", policy)
                self.assertIn("Only the lead manages JupyterHub sessions", policy)
                self.assertIn("For unfinished reads note version, position and gaps", policy)
                self.assertIn("verify before retrying", policy)
                self.assertIn("once per exact package and bounds", policy)
                self.assertIn("Ask once per unchanged blocker", policy)
                self.assertIn("Warn of a new budget risk", policy)
                self.assertIn("what lets work resume", policy)
                self.assertIn("next useful check", policy)
                self.assertIn("release and verify your own allocations", policy)
                self.assertIn("tracker.md", text)
                self.assertIn("No assistant credit", text)
                self.assertRegex(text, r'vbw(?:\.cmd")? project --replace REVISION')
                self.assertIn(json.dumps(str(BIN.parent / "corp")), text)
                self.assertLessEqual(len(text), 10000)
                if self.repo == tree:
                    self.assertIn("repo feature", text)
                if host == "codex":
                    self.assertIn("web-researcher", text)
                    self.assertIn("baseline", text)
                self.assertIn(rules_path, text)
                self.assertNotIn("private instruction", text)
                self.assertNotIn("mode: vibecode", text)
            for role in ("implementer", "independent-reviewer", "web-researcher"):
                kind = role if host == "codex" else "vibecode-bestway:" + role
                text = self.event(host, "subagent-brief", "SubagentStart", agent_type=kind,
                                  agent_id=role)["additionalContext"]
                if role == "web-researcher":
                    self.assertNotIn(rules_path, text)
                    self.assertNotIn("experiments.md", text)
                else:
                    self.assertIn("experiments.md", text)
                    self.assertIn(json.dumps(str(BIN.parent / "corp")), text)
                    self.assertIn("corp", text)
                    self.assertIn(rules_path, text)
