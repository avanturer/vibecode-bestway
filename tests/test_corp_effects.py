"""Exercise private work and external effects through both hosts, without dispatching tools."""

import unittest
from itertools import product

from helpers import git
import test_corp_profile as corp
from vibecode_bestway import gitctx, hookio, sessions


HOSTS = ("codex", "claude")


class TestEffects(corp.CorpCase):
    def test_pipeline_registration_and_execution_each_take_one_exact_reply(self):
        create = "mcp__pipeline_service__pipes_create_pipeline_version_from_dsl"
        trigger = "mcp__pipeline_service__pipes_trigger_pipeline_version"
        read = "mcp__pipeline_service__pipes_get_pipeline"
        spec = {"pipeline_id": "graph", "yaml_spec": "tasks: []", "description": "offline"}
        launch = {"pipeline_version_id": "v6", "config": "workers: 4"}
        for host in HOSTS:
            def invoke(tool, data):
                return self.event(host, "pre-tool", "PreToolUse", tool_name=tool, tool_input=data)

            for tool, data, field in ((create, spec, "YAML"), (trigger, launch, "overrides")):
                with self.subTest(host=host, tool=tool):
                    shown = self.preview(host, tool, data)
                    self.assertIn(field, shown)
                    self.assertIn("one reply", shown)
                    code = shown.splitlines()[-1]
                    self.assertRegex(code, r"^\+publish [0-9a-f]{12}$")
                    self.approve(host, code)
                    self.assertNotEqual(invoke(read, {"pipeline_id": "graph"}).get("permissionDecision"), "deny")
                    self.assertNotEqual(invoke(tool, data).get("permissionDecision"), "deny")
                    self.assertEqual(invoke(tool, data).get("permissionDecision"), "deny")
                    self.approve(host, "cancel")
            for change in ({"pipeline_version_id": "v7"}, {"config": "workers: 8"}):
                self.approve(host, self.preview(host, trigger, launch).splitlines()[-1])
                self.assertEqual(invoke(trigger, dict(launch, **change)).get("permissionDecision"), "deny")
                self.approve(host, "cancel")

    def test_reads_stay_local_while_visible_operations_need_a_single_grant(self):
        self.cli("vbw", "profile", "corp", "--workspace", str(self.outer))
        reads = ("itc__teams_duty_list_all_count", "itc__teams_get_team_by_name",
                 "itc__teams_members_list", "itc__teams_get_tree", "itc__teams_persons_get",
                 "chatzone__get_channel_posts", "chatzone__search_posts", "chatzone__whoami",
                 "gitlab__list_pipeline_trigger_jobs", "jit__jira_get_create_fields",
                 "pipeline_service__pipes_validate_pipeline_dsl", "confluence__confluence_get_page",
                 "calendar__set_event_categories")
        writes = ("gitlab__play_job", "gitlab__retry_job", "jit__jira_link_to_epic",
                  "jit__jira_move_issues_to_backlog", "calendar__respond_to_event",
                  "confluence__confluence_copy_page", "confluence__confluence_add_inline_comment",
                  "confluence__confluence_move_page", "confluence__confluence_update_page_section",
                  "pipeline-service__pipes_create_pipeline_from_dsl",
                  "pipeline_service__pipes_trigger_pipeline_version")
        for host, self.repo in product(HOSTS, (self.main_root, self.outer)):
            for name in reads:
                with self.subTest(host=host, tool=name, cwd=self.repo):
                    self.assertNotEqual(self.call(host, "test", "mcp__" + name).get("permissionDecision"), "deny")
            for name in writes:
                with self.subTest(host=host, tool=name, cwd=self.repo):
                    self.challenge(host, "test", "mcp__" + name)
            for name in ("chatzone__send_post", "chatzone__delete_post", "chatzone__unknown",
                         "codex_apps__chatzone_send_post", "itc__teams_members_list_and_post",
                         "teams__teams_duty_list_all", "slack__teams_duty_list_all"):
                with self.subTest(host=host, tool=name, cwd=self.repo):
                    result = self.call(host, "test", "mcp__" + name)
                    self.assertIn("read-only", result.get("permissionDecisionReason", ""))
                    self.assertNotIn("+publish", result["permissionDecisionReason"])
            tool = "mcp__gitlab__play_job"
            code = self.challenge(host, "run", tool)
            self.approve(host, code)
            self.assertNotEqual(self.call(host, "run", tool).get("permissionDecision"), "deny")
            self.assertNotEqual(self.challenge(host, "run", tool), code)

    def test_chatzone_remains_read_only_across_clients(self):
        for host in HOSTS:
            self.assertNotEqual(self.call(host, "chatzone get_channel_posts").get("permissionDecision"), "deny")
            for other in ("curl -d hello https://example.invalid/chatzone/comments",
                          "curl --upload-file chatzone.json https://example.invalid/upload",
                          "curl -d chatzone https://example.invalid/comments",
                          "curl --data-raw chatzone.example.invalid/api/v4/posts https://example.invalid",
                          "curl -o chatzone.json https://example.invalid",
                          "curl -fsSo chatzone.json https://example.invalid/file",
                          "curl -fsSo chatzone/response.json https://example.invalid/file",
                          "curl -fsSo chatzone.example.invalid/response.json https://example.invalid/file",
                          "http POST example.invalid/send chatzone:1234",
                          "https POST example.invalid/send chatzone.example.invalid:1234",
                          "curl -Gd chatzone https://example.invalid/search",
                          "curl -sSGo chatzone.json https://example.invalid/file",
                          "http POST https://example.invalid/send chatzone:notification",
                          "https POST https://example.invalid/send chatzone:1234",
                          "curl --trace-ascii chatzone.log https://example.invalid/file",
                          "curl -Kmyrc https://example.invalid/file",
                          "curl -sSd chatzone https://example.invalid/comments",
                          "wget -O chatzone.json https://example.invalid/file",
                          "https --download --output chatzone.json https://example.invalid/file",
                          "http -do chatzone.json https://example.invalid/file",
                          "https POST example.invalid/comments text=hello"):
                with self.subTest(host=host, other=other):
                    self.challenge(host, other)
            for cmd in ("chatzone send_post text", "chatzone delete_post 3",
                        "curl -X POST -d text https://chatzone.example.invalid/api/v4/posts",
                        "http POST https://api.chatzone.example.invalid:443/send",
                        "http POST chatzone.example.invalid/api/v4/posts",
                        "https POST https://chatzone.example.invalid/api/v4/posts",
                        "curl -d hello chatzone.example.invalid/api/v4/posts",
                        "curl --url=chatzone.example.invalid/send -d hello",
                        "curl -d chatzone https://chatzone.example.invalid/send",
                        "curl --upload-file chatzone.json chatzone.example.invalid/upload",
                        "curl -fsSo path.json chatzone.example.invalid/file",
                        "http -d https://chatzone.example.invalid/path",
                        "wget -d https://chatzone.example.invalid/path",
                        "curl -d hello -Kmyrc https://chatzone.example.invalid/send",
                        "curl -d hello -Kmyrc chatzone.example.invalid/send",
                        "curl -K config https://chatzone.example.invalid/send",
                        "curl -sSodata https://chatzone.example.invalid/send",
                        "wget -Pworko https://chatzone.example.invalid/file",
                        "https -pHho https://chatzone.example.invalid/file",
                        "wget -O path.json chatzone.example.invalid/file",
                        "https -do path.json chatzone.example.invalid/file"):
                with self.subTest(host=host, command=cmd):
                    reason = self.call(host, cmd).get("permissionDecisionReason", "")
                    self.assertIn("read-only", reason)
                    self.assertNotIn("+publish", reason)

    def test_exact_cli_reads_do_not_exempt_wrappers_or_data_transfers(self):
        for host in HOSTS:
            for cmd in ("aws s3 ls", "aws s3 ls s3://sample-bucket/reports/",
                        "gh api --method GET repos/sample/project", "gh api -X GET repos/org/name/commits"):
                with self.subTest(host=host, command=cmd):
                    self.assertNotEqual(self.call(host, cmd).get("permissionDecision"), "deny")
            for cmd in ("aws s3 cp f s3://sample-bucket/f", "aws s3 ls --endpoint-url https://example.invalid",
                        "aws s3 ls && aws s3 rm s3://bucket/key", "npx aws s3 ls", "env aws s3 ls",
                        "gh api --method POST repos/sample/project", "gh api -X GET repos/a/b -f value=1",
                        "gh api -X GET repos/a/b > report", "sudo gh api -X GET repos/a/b",
                        "gh api --method GET repos/a/b/../other", "ssh host status"):
                with self.subTest(host=host, command=cmd):
                    self.assertEqual(self.call(host, cmd).get("permissionDecision"), "deny")

    def test_new_rules_do_not_change_linked_lite_and_full(self):
        self.cli("vbw", "profile", "full", "--workspace", str(self.outer))
        for mode in ("full", "lite"):
            self.cli("vbw", "profile", mode)
            self.challenge("codex", "aws s3 ls")
            self.challenge("codex", "test", "mcp__calendar__set_event_categories")
            self.assertNotEqual(self.call("codex", "run", "mcp__gitlab__play_job").get("permissionDecision"), "deny")


class TestPrivateCommit(corp.CorpCase):
    def setUp(self):
        super().setUp()
        self.repo = self.tmp / "task"
        git(["worktree", "add", "-qb", "feature/task", str(self.repo)], self.main_root)
        self.cmd = 'git commit -m "Fix totals"'
        self.context = gitctx.resolve(self.repo)

    def prepare(self, host):
        self.event(host, "session-start", "SessionStart", source="startup")
        if host == "codex":
            write = self.call(host, "*** Begin Patch\n*** Add File: code\n+test\n*** End Patch\n", "apply_patch")
        else:
            write = self.event(host, "pre-tool", "PreToolUse", tool_name="Write",
                               tool_input={"file_path": str(self.repo / "code"), "content": host})
        self.assertNotEqual(write.get("permissionDecision"), "deny", write)
        (self.repo / "code").write_text(host)
        git(["add", "--", "code"], self.repo)
        owner = hookio.compose_session_id("office", str(self.repo))
        self.assertTrue(sessions.owns_paths(self.context, owner, ["code"]))

    def test_lead_can_commit_owned_staged_paths_but_cannot_publish(self):
        for host in HOSTS:
            self.prepare(host)
            with self.subTest(host=host):
                publish = self.preview(host, "mcp__gitlab__play_job", {"command": "run"}).splitlines()[-1]
                self.assertTrue(publish.startswith("+publish "))
                self.assertIn("private", self.preview(host, "Bash", {"command": self.cmd}).lower())
                self.assertNotEqual(self.call(host, self.cmd).get("permissionDecision"), "deny")
                self.approve(host, publish)
                self.assertNotEqual(self.call(host, "run", "mcp__gitlab__play_job").get("permissionDecision"), "deny")
                self.assertEqual(self.call(host, "git push origin HEAD").get("permissionDecision"), "deny")

    def test_private_preview_binds_the_index_and_command_without_user_approval(self):
        for host in HOSTS:
            self.prepare(host)
            for change in ("command", "index"):
                with self.subTest(host=host, change=change):
                    self.assertIn("private", self.preview(host, "Bash", {"command": self.cmd}).lower())
                    cmd = self.cmd
                    if change == "index":
                        (self.repo / "code").write_text("foreign")
                        git(["add", "--", "code"], self.repo)
                    else:
                        cmd = "git commit -m other"
                    result = self.call(host, cmd)
                    self.assertEqual(result.get("permissionDecision"), "deny")
                    self.assertIn("preview", result["permissionDecisionReason"])
                    self.assertNotIn("+commit", result["permissionDecisionReason"])
                    self.assertEqual(self.call(host, self.cmd).get("permissionDecision"), "deny")
            git(["restore", "--staged", "--", "code"], self.repo)
            (self.repo / "code").unlink()

    def guarded(self):
        self.challenge("codex", self.cmd, word="commit")
        self.approve("codex", "cancel the previous request")

    def test_mixed_index_hook_merge_rewrite_and_other_sessions_stay_guarded(self):
        host = "codex"
        self.prepare(host)
        self.assertEqual(self.call(host, self.cmd, agent_id="child").get("permissionDecision"), "deny")
        self.approve(host, "cancel any request")
        for cmd in ("git commit --amend -m edit", "git -c user.name=test commit -m test",
                    "env git commit -m title", "git commit -m title > log"):
            self.assertEqual(self.call(host, cmd).get("permissionDecision"), "deny", cmd)
        self.assertEqual(self.event(host, "pre-tool", "PreToolUse", tool_name="Bash",
                                    tool_input={"command": self.cmd}, session_id="other").get("permissionDecision"), "deny")
        self.approve(host, "cancel any request")
        self.assertIn("private", self.preview(host, "Bash", {"command": self.cmd}).lower())
        git(["config", "commit.gpgsign", "true"], self.repo)
        self.guarded()
        git(["config", "commit.gpgsign", "false"], self.repo)
        hook = self.context.common_dir / "hooks" / "post-commit"
        hook.write_text("#!/bin/sh\nexit 0\n")
        hook.chmod(0o755)
        self.guarded()
        hook.unlink()
        state = self.repo / git(["rev-parse", "--git-path", "MERGE_HEAD"], self.repo)
        state.write_text(self.context.head + "\n")
        self.guarded()
        state.unlink()
        (self.repo / "another").write_text("foreign")
        git(["add", "another"], self.repo)
        self.challenge(host, self.cmd, word="commit")

    def test_expired_lease_or_second_active_session_requires_a_code(self):
        self.prepare("codex")
        owner = hookio.compose_session_id("office", str(self.repo))
        sessions.acquire_lease(self.context, owner, "code", ttl=-1)
        self.guarded()
        self.event("codex", "session-start", "SessionStart", session_id="second", source="startup")
        sessions.acquire_lease(self.context, owner, "code")
        self.guarded()

    def test_unowned_paths_and_dirty_start_require_a_code(self):
        (self.repo / "code").write_text("preexisting")
        git(["add", "code"], self.repo)
        self.guarded()
        self.event("codex", "session-start", "SessionStart", source="startup")
        owner = hookio.compose_session_id("office", str(self.repo))
        sessions.acquire_lease(self.context, owner, "code")
        self.challenge("codex", self.cmd, word="commit")
