"""A query leaves the machine: nothing of the project's goes with it (decision 0049).

The plugin ships Parallel's and Exa's search servers and sends WebSearch through them. Every
query, whichever tool carries it, is read by whoever runs the engine.
"""

from __future__ import annotations

import json

from helpers import REPO_ROOT, RepoCase, harness_matches
from test_corp_profile import CorpCase

from vibecode_bestway import search

KEY = "gh" + "p_" + "Zr8Kq2Wm5Np7Tx3Lv9BcXa4Yd6Fh1Jk0Qs5U"
PARALLEL = "mcp__plugin_vibecode-bestway_parallel__web_search"
EXA = "mcp__plugin_vibecode-bestway_exa__web_search_exa"


class TestWhatIsJudged(RepoCase):
    def test_the_search_and_page_tools_of_every_kind_are_judged(self):
        for tool in ("WebSearch", PARALLEL, EXA, "mcp__Parallel_Search__web_fetch",
                     "mcp__codex_apps__parallel_web_search", "mcp__codex_apps__parallel_web_fetch",
                     "mcp__Exa__web_fetch_exa", "mcp__exa__web_search_advanced_exa"):
            self.assertTrue(search.judged(tool), tool)
        for tool in ("Bash", "Read", "WebFetch", "mcp__github__search_code", "mcp__x__web_searcher"):
            self.assertFalse(search.judged(tool), tool)

    def test_only_parallel_and_exa_run_unasked(self):
        for tool in (PARALLEL, EXA, "mcp__Parallel_Search__web_search", "mcp__Exa__web_fetch_exa"):
            self.assertTrue(search.vouched(tool), tool)
        for tool in ("WebSearch", "WebFetch", "mcp__tavily__web_search", "mcp__complex__web_search"):
            self.assertFalse(search.vouched(tool), tool)

    def test_the_hook_is_wired_for_every_one_of_them(self):
        hooks = json.loads((REPO_ROOT / "plugin" / "hooks" / "hooks.json").read_text())
        matcher = hooks["hooks"]["PreToolUse"][0]["matcher"]
        for tool in ("WebSearch", PARALLEL, EXA, "mcp__Exa__web_fetch_exa"):
            self.assertTrue(harness_matches(matcher, tool), tool)


class TestTheGate(RepoCase):
    def call(self, tool: str, tool_input: dict):
        return self.run_hook("pre-tool", {"session_id": "s1", "hook_event_name": "PreToolUse",
                                          "tool_name": tool, "tool_input": tool_input})

    def test_a_credential_in_a_query_is_refused_whichever_tool_carries_it(self):
        for tool, tool_input in (("WebSearch", {"query": f"why does {KEY} fail"}),
                                 (PARALLEL, {"objective": "x", "search_queries": [f"auth {KEY}"]}),
                                 (EXA, {"query": "error", "objective": f"with key {KEY}"})):
            proc = self.call(tool, tool_input)
            self.assertEqual("deny", self.hook_decision(proc), tool)
            self.assertIn("credential", self.hook_reason(proc))

    def test_a_clean_query_to_parallel_runs_unasked(self):
        proc = self.call(PARALLEL, {"objective": "uv run flags", "search_queries": ["uv run frozen"]})
        self.assertEqual("allow", self.hook_decision(proc))

    def test_the_harnesss_own_search_keeps_its_own_prompts(self):
        proc = self.call("WebSearch", {"query": "uv run frozen flag"})
        self.assertNotIn(self.hook_decision(proc), ("allow", "deny"))


class TestCorpSearch(CorpCase):
    def decision(self, host, tool, payload, **extra):
        result = self.event(host, "pre-tool", "PreToolUse", tool_name=tool, tool_input=payload, **extra)
        return result.get("permissionDecision")

    def test_exa_is_refused_even_when_connected_for_the_lead_or_researcher(self):
        for host in ("claude", "codex"):
            for tool in (EXA, "mcp__claude_ai_Exa__web_fetch_exa", "mcp__exa__authenticate",
                         "mcp__codex_apps__exa_web_search", "mcp__codex_apps__exa_get_contents",
                         "mcp__codex_apps__web_search_exa"):
                with self.subTest(host=host, tool=tool):
                    self.assertEqual(self.decision(host, tool, {"query": "uv flags"}), "deny")
            with self.subTest(host=host, agent="research"):
                self.assertEqual(self.decision(host, EXA, {"query": "uv flags"}, agent_id="research"), "deny")

    def test_exa_cannot_request_or_replace_a_publication_code(self):
        def approvals():
            return {p: p.read_bytes() for p in (self.tmp / "private").rglob("publish/*.json")}

        self.cli("vbw", "profile", "corp", "--workspace", str(self.outer))
        for self.repo in (self.main_root, self.outer):
            for host in ("claude", "codex"):
                command = "glab mr note 7 -m draft"
                code = self.challenge(host, command)
                before = approvals()
                for tool in ("mcp__exa__request_auth", "mcp__exa__create_research_task",
                             "mcp__codex_apps__exa_request_auth"):
                    with self.subTest(host=host, folder=self.repo, tool=tool):
                        result = self.event(host, "pre-tool", "PreToolUse", tool_name=tool, tool_input={})
                        self.assertEqual(result.get("permissionDecision"), "deny")
                        self.assertNotIn("+publish", result["permissionDecisionReason"])
                        self.assertEqual(approvals(), before)
                    with self.subTest(host=host, folder=self.repo, preview=tool):
                        self.assertNotIn("+publish", self.preview(host, tool, {}))
                        self.assertEqual(approvals(), before)
                self.assertEqual(self.challenge(host, command), code)

    def test_app_and_native_fallback_keep_host_permissions_and_scan_queries_and_pages(self):
        cases = (("claude", "WebSearch"), ("claude", "WebFetch"), ("codex", "web_search"),
                 ("codex", "webrun"), ("codex", "mcp__codex_apps__parallel_web_search"),
                 ("codex", "mcp__codex_apps__parallel_web_fetch"), ("claude", PARALLEL),
                 ("claude", "mcp__unrelated_parallel_service__web_search"))
        for host, tool in cases:
            with self.subTest(host=host, tool=tool):
                self.assertIsNone(self.decision(host, tool, {"query": "uv flags"}))
                payload = {"urls": ["https://example.org/" + KEY]} if "fetch" in tool.lower() else {"query": KEY}
                self.assertEqual(self.decision(host, tool, payload, agent_id="research"), "deny")

    def test_linked_folder_checks_search_even_without_a_repository(self):
        self.cli("vbw", "profile", "corp", "--workspace", str(self.outer))
        self.repo = self.outer
        for host, tool in (("claude", "WebFetch"), ("codex", "mcp__codex_apps__parallel_web_fetch")):
            with self.subTest(host=host):
                brief = self.event(host, "subagent-brief", "SubagentStart", agent_type="web-researcher",
                                   agent_id="research")["additionalContext"]
                self.assertIn("parallel_web_search", brief)
                self.assertNotIn(str(self.outer), brief)
                self.assertEqual(self.decision(host, EXA, {}), "deny")
                self.assertEqual(self.decision(host, tool, {"url": "https://example.org/" + KEY}), "deny")
                self.assertIsNone(self.decision(host, tool, {"url": "https://example.org/"}))

    def test_profile_switch_changes_the_gate_and_static_researcher_brief_together(self):
        for profile in ("lite", "full", "corp"):
            self.cli("vbw", "profile", profile)
            for host in ("claude", "codex"):
                role = "web-researcher" if host == "codex" else "vibecode-bestway:web-researcher"
                brief = self.event(host, "subagent-brief", "SubagentStart", agent_type=role,
                                   agent_id="research")["additionalContext"]
                with self.subTest(host=host, profile=profile):
                    self.assertEqual("parallel_web_search" in brief, profile == "corp")
                    self.assertEqual("parallel_web_fetch" in brief, profile == "corp")
                    expected = "deny" if profile == "corp" else ("allow" if host == "claude" else None)
                    self.assertEqual(self.decision(host, EXA, {"query": "uv flags"}), expected)
                    if profile != "corp" and host == "claude":
                        self.assertIsNone(self.decision(host, "WebFetch", {"url": "https://example.org/"}))
                    if profile == "corp":
                        self.assertNotIn(str(self.outer), brief)
