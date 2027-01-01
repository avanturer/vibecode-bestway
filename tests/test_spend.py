"""`vbw spend`: what sessions spent, read off transcripts whose answer is known.

Every transcript here is written by hand, so each number the report gives can be worked out
on paper: a request's context is what it read, wrote and sent fresh, and its spend is those
at list-price ratios.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from helpers import BIN, RepoCase, sid

from vibecode_bestway import spend, store


def line(ident: str, read: int = 0, written: int = 0, out: int = 0, fresh: int = 0,
         hour: bool = True, model: str = "claude-sonnet-5-5", **extra) -> str:
    """One transcript line of a reply, as Claude Code writes it."""
    usage = {"input_tokens": fresh, "cache_read_input_tokens": read,
             "cache_creation_input_tokens": written, "output_tokens": out,
             "cache_creation": {"ephemeral_1h_input_tokens": written if hour else 0,
                                "ephemeral_5m_input_tokens": 0 if hour else written}}
    return json.dumps({"type": "assistant", "message": {
        "id": ident, "model": model, "usage": usage}, **extra})


def growing(requests: int, floor: int = 50_000, step: int = 10_000) -> list[str]:
    """A conversation that starts at `floor` and adds `step` on every request."""
    lines = [line("m0", written=floor)]
    lines += [line(f"m{n}", read=floor + step * (n - 1), written=step, out=100)
              for n in range(1, requests)]
    return lines


class TranscriptCase(unittest.TestCase):
    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.dir = Path(scratch.name)

    def transcript(self, lines: list[str], name: str = "session.jsonl") -> Path:
        path = self.dir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return path


class TestARequestIsCountedOnce(TranscriptCase):
    def test_a_reply_written_as_three_lines_is_one_request(self):
        """One line per block of a reply, each under the same message id and usage."""
        path = self.transcript([line("m1", read=1000, out=10)] * 3 + [line("m2", read=2000)])
        self.assertEqual([1000, 2000], [turn.read for turn in spend.turns(path)])

    def test_what_is_no_request_is_left_out(self):
        path = self.transcript([
            json.dumps({"type": "user", "message": {"content": "the usage of it"}}),
            json.dumps({"type": "assistant", "message": {
                "id": "s", "model": "<synthetic>", "usage": {"input_tokens": 9}}}),
            "not json at all, with \"usage\" in it",
            line("m1", read=500),
        ])
        self.assertEqual([500], [turn.read for turn in spend.turns(path)])

    def test_a_usage_is_priced_by_what_it_says(self):
        path = self.transcript([line("m1", read=1000, written=200, out=30, fresh=4),
                                line("m2", written=200, hour=False)])
        first, second = spend.turns(path)
        self.assertEqual(1204, first.context)
        self.assertEqual(4 + 200 * 2.0 + 1000 * 0.1 + 30 * 5.0, first.spend)
        self.assertEqual(200 * 1.25, second.spend)

    def test_a_subagents_requests_are_its_own(self):
        own = self.transcript([line("m1", read=100)])
        agent = self.transcript([line("a1", read=100)], "subagents/agent-1.jsonl")
        report = spend.measure([own, agent])
        self.assertEqual((2, 1), (report.requests, report.by_agents))

    def test_a_subagents_conversation_is_replayed_under_the_ceiling_too(self):
        agent = self.transcript([json.dumps({**json.loads(text), "isSidechain": True})
                                 for text in growing(60)], "subagents/agent-1.jsonl")
        report = spend.measure([agent])
        self.assertGreater(report.compactions[300_000], 0)
        self.assertLess(report.replayed[300_000], report.replayed[0])


class TestAModelIsPricedByItsTier(TranscriptCase):
    def test_a_request_costs_what_its_model_costs(self):
        """Sonnet-input-token equivalents: Haiku a twentieth, Opus twice, Fable four times."""
        path = self.transcript([line(f"m{n}", fresh=1000, model=model) for n, model in enumerate(
            ("claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-5", "claude-fable-5-2",
             "some-future-model"))])
        self.assertEqual([50.0, 1000.0, 2000.0, 4000.0, 1000.0],
                         [turn.spend for turn in spend.turns(path)])

    def test_the_replay_prices_each_request_by_its_model(self):
        history = spend.turns(self.transcript(growing(40)))
        opus = spend.turns(self.transcript([text.replace("claude-sonnet-5-5", "claude-opus-5-5")
                                            for text in growing(40)], "opus.jsonl"))
        self.assertAlmostEqual(2 * spend.replay(history, 300_000)[0], spend.replay(opus, 300_000)[0])


class TestTheWeek(RepoCase):
    """One line at a session start, once a week, read off every project's transcripts on the
    machine with no call to the model: what the week would have cost at each ceiling."""

    def setUp(self) -> None:
        super().setUp()
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.home = Path(scratch.name)
        for name, where in (("a.jsonl", "-home-x-one"), ("b.jsonl", "-home-x-two")):
            path = self.home / ".claude" / "projects" / where / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("\n".join(growing(80)) + "\n", encoding="utf-8")
        patcher = mock.patch.dict(os.environ, {
            "CLAUDE_CONFIG_DIR": "", "CLAUDE_PLUGIN_DATA": str(self.home / "data"),
            "CLAUDE_CODE_AUTO_COMPACT_WINDOW": "", "CLAUDE_AUTOCOMPACT_PCT_OVERRIDE": ""})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_a_ceiling_above_the_one_in_effect_is_not_replayed(self):
        """Sessions that compacted at 600k in fact cannot say what they would have held at 800k:
        replayed anyway, 800k read as dearer than no ceiling."""
        report = spend.measure(spend.transcripts(self.ctx(), home=self.home, everywhere=True))
        text = spend.render(report, (600_000, "settings"))
        self.assertIn("at 800k: not replayed", text)
        self.assertIn("at 500k:", text)
        self.assertNotIn("at 500k: not replayed", text)

    def test_every_project_is_read_when_asked(self):
        self.assertEqual(2, len(spend.transcripts(self.ctx(), home=self.home, everywhere=True)))

    def test_the_line_names_each_ceiling_against_the_one_in_effect(self):
        (self.home / ".claude" / "settings.json").write_text(
            json.dumps({"autoCompactWindow": 600000}), encoding="utf-8")
        text = spend.weekly_line(self.ctx(), home=self.home)
        self.assertIn("600k", text)
        for ceiling in ("500k", "400k", "300k"):
            self.assertIn(ceiling, text)
        self.assertIn("no model call", text)

    def test_said_once_a_week(self):
        first = spend.weekly_line(self.ctx(), home=self.home)
        self.assertTrue(first)
        self.assertEqual("", spend.weekly_line(self.ctx(), home=self.home))
        week = store.read_json(spend.week_file(self.home), default={})
        week["at"] -= 8 * 86400
        store.write_json(spend.week_file(self.home), week)
        self.assertTrue(spend.weekly_line(self.ctx(), home=self.home))

    def test_only_the_weeks_requests_are_counted(self):
        """A file touched this week holds older requests too: those are left out."""
        path = self.home / ".claude" / "projects" / "-home-x-one" / "a.jsonl"
        old = line("old", read=900_000, out=100, timestamp="2020-01-01T00:00:00.000Z")
        path.write_text("\n".join([old, *growing(80)]) + "\n", encoding="utf-8")
        files = spend.transcripts(self.ctx(), home=self.home, everywhere=True)
        everything = spend.measure(files)
        week = spend.measure(files, since=time.time() - spend.WEEK)
        self.assertLess(week.replayed[0], everything.replayed[0])

    def test_a_conversation_begun_before_the_week_is_replayed_from_its_start(self):
        """Cut at the window, its first request in it was taken for the always-on part: 450k
        of floor, compacted on every request under 600k, and 300k read as dearer than 600k."""
        old, new = "2020-01-01T00:00:00.000Z", time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime())
        lines = [line("m0", written=50_000, timestamp=old)]
        lines += [line(f"m{n}", read=50_000 + 10_000 * (n - 1), written=10_000, out=100,
                       timestamp=old if n < 40 else new) for n in range(1, 80)]
        path = self.home / ".claude" / "projects" / "-home-x-one" / "a.jsonl"
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        files = spend.transcripts(self.ctx(), home=self.home, everywhere=True)[:1]
        week = spend.measure([path], since=time.time() - spend.WEEK)
        self.assertLess(week.replayed[300_000], week.replayed[600_000])
        self.assertEqual(40, week.requests)
        self.assertTrue(files)

    def test_a_ceiling_off_the_list_is_the_base(self):
        """A founder at 700k: the deltas are measured from 700k, not from no ceiling."""
        (self.home / ".claude" / "settings.json").write_text(
            json.dumps({"autoCompactWindow": 700000}), encoding="utf-8")
        report = spend.measure(spend.transcripts(self.ctx(), home=self.home, everywhere=True),
                               ceiling=700_000)
        self.assertIn(700_000, report.replayed)
        self.assertIn("700k", spend.weekly_line(self.ctx(), home=self.home))

    def test_this_trees_ceiling_is_not_the_weeks(self):
        """The week is every project's, so the ceiling is the founder's, not this checkout's."""
        (self.home / ".claude" / "settings.json").write_text(
            json.dumps({"autoCompactWindow": 600000}), encoding="utf-8")
        local = self.ctx().worktree_root / ".claude" / "settings.json"
        local.parent.mkdir(parents=True, exist_ok=True)
        local.write_text(json.dumps({"autoCompactWindow": 850000}), encoding="utf-8")
        self.assertEqual(600_000, spend.ceiling_in_effect(self.ctx(), self.home, project=False)[0])
        self.assertIn("ceiling in effect 600k", spend.weekly_line(self.ctx(), home=self.home))

    def test_a_start_cut_off_mid_scan_does_not_scan_again(self):
        """The week is claimed before the scan: a start killed by its timeout leaves it claimed."""
        with mock.patch.object(spend, "measure", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                spend.weekly_line(self.ctx(), home=self.home)
        self.assertEqual("", spend.weekly_line(self.ctx(), home=self.home))

    def test_no_transcripts_say_nothing(self):
        empty = self.home / "empty"
        empty.mkdir()
        self.assertEqual("", spend.weekly_line(self.ctx(), home=empty))


class TestTheReplayIsCheckedAgainstWhatWasSpent(TranscriptCase):
    def test_with_no_ceiling_it_gives_what_was_spent(self):
        history = spend.turns(self.transcript(growing(40)))
        spent, compactions = spend.replay(history, 0)
        self.assertAlmostEqual(sum(turn.spend for turn in history), spent)
        self.assertEqual(0, compactions)

    def test_a_ceiling_nothing_reached_changes_nothing(self):
        history = spend.turns(self.transcript(growing(10)))
        self.assertEqual(spend.replay(history, 0), spend.replay(history, 400_000))

    def test_a_ceiling_compacts_and_what_is_read_after_it_is_less(self):
        """50k growing by 10k a request: past 300k on the twenty-seventh, where the context
        falls back to the floor and what a compaction leaves."""
        history = spend.turns(self.transcript(growing(60)))
        whole, _ = spend.replay(history, 0)
        capped, compactions = spend.replay(history, 300_000)
        self.assertGreater(compactions, 0)
        self.assertLess(capped, whole)
        every = (300_000 - 50_000 - spend.KEPT) // 10_000
        self.assertAlmostEqual(compactions, (60 - 26) // every + 1, delta=1)

    def test_a_conversation_compacted_in_fact_is_followed_down(self):
        lines = growing(30) + [line("after", read=50_000, written=20_000, out=100)]
        history = spend.turns(self.transcript(lines))
        spent, _ = spend.replay(history, 0)
        self.assertAlmostEqual(sum(turn.spend for turn in history), spent)


class TestWhatTheReportSays(TranscriptCase):
    def test_spend_is_split_by_kind_and_by_how_full_the_context_was(self):
        report = spend.measure([self.transcript(growing(60))])
        self.assertAlmostEqual(report.spend, sum(report.kinds.values()))
        self.assertAlmostEqual(report.spend, sum(report.bands.values()))
        self.assertGreater(report.bands[(400_000, 0)], report.bands[(0, 100_000)])
        self.assertEqual([50_000], report.floors)
        self.assertEqual([50_000 + 59 * 10_000], report.peaks)

    def test_a_prefix_written_again_mid_session_is_counted(self):
        lines = growing(20) + [line("back", read=10_000, written=230_000, out=50)]
        report = spend.measure([self.transcript(lines)])
        self.assertEqual((1, 230_000), (report.rewrites, report.rewritten))

    def test_it_reads_as_a_page(self):
        said = spend.render(spend.measure([self.transcript(growing(60))]), (0, ""))
        self.assertIn("1 conversation(s), a subagent's among them, 60 requests", said)
        self.assertIn("at 300k:", said)
        self.assertIn("is not counted", said)
        self.assertIn("Ceiling in effect here: none", said)
        self.assertIn("autoCompactWindow", said)

    def test_the_cache_share_is_said(self):
        said = spend.render(spend.measure([self.transcript(growing(60))]), (0, ""))
        report = spend.measure([self.transcript(growing(60))])
        self.assertAlmostEqual(report.cached / report.sent, spend.cache_share(
            spend.turns(self.dir / "session.jsonl")))
        self.assertIn("Read from the cache: ", said)
        self.assertNotIn("Conversations whose last", said)
        self.assertNotIn("five-minute cache:", said)

    def test_a_conversation_whose_cache_went_cold_at_the_end_is_named(self):
        lines = growing(30) + [line(f"cold{n}", read=1_000, written=400_000, out=10)
                               for n in range(spend.CACHE_WINDOW)]
        report = spend.measure([self.transcript(growing(30), "warm.jsonl"),
                                self.transcript(lines, "cold.jsonl")])
        self.assertEqual(2, len(report.recent_hits))
        said = spend.render(report, (0, ""))
        self.assertIn(f"Conversations whose last {spend.CACHE_WINDOW} requests read under 90% "
                      "from the cache: 1 of 2 (lowest 0.2%)", said)

    def test_a_conversation_too_short_to_judge_is_not_judged(self):
        report = spend.measure([self.transcript(growing(spend.CACHE_WINDOW))])
        self.assertEqual([], report.recent_hits)

    def test_the_five_minute_cache_is_named(self):
        lines = growing(5) + [line("api", read=90_000, written=10_000, hour=False)]
        said = spend.render(spend.measure([self.transcript(lines)]), (0, ""))
        self.assertIn("Written to the five-minute cache: 1 conversation(s).", said)

    def test_nothing_found_says_so(self):
        self.assertIn("No requests", spend.render(spend.measure([]), (0, "")))


class TestWhereItLooks(RepoCase):
    def home(self) -> Path:
        home = self.repo.parent / "home"
        (home / ".claude" / "projects").mkdir(parents=True, exist_ok=True)
        return home

    def project(self, home: Path, where: Path, name: str = "s.jsonl") -> Path:
        key = "".join(char if char.isalnum() else "-" for char in where.as_posix())
        path = home / ".claude" / "projects" / key / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(line("m1", read=1000) + "\n", encoding="utf-8")
        return path

    def test_the_checkouts_sessions_and_its_trees_and_nobody_elses(self):
        home = self.home()
        mine = self.project(home, self.repo)
        tree = self.project(home, self.repo / ".claude" / "worktrees" / "feat-x")
        beside = self.project(home, self.repo.parent / f"{self.repo.name}-topic")
        self.project(home, self.repo.parent / "another-project")
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": ""}):
            found = spend.transcripts(self.ctx(), home=home)
        self.assertEqual(sorted([mine, tree, beside]), sorted(found))

    def test_a_session_that_worked_here_is_counted_where_it_was_started(self):
        """#433: with no card held, a session started a folder above the repository read as none
        of its own, and the start's skill listing came from no transcript. A record here names it."""
        from vibecode_bestway import sessions as records

        from helpers import session_record_for

        home = self.home()
        above = self.repo.parent
        own = self.project(home, above, "s2.jsonl")
        agent = self.project(home, above, "s2/subagents/agent-1.jsonl")
        self.project(home, above, "somebody-else.jsonl")
        records.register(self.ctx(), session_record_for(self.ctx(), sid(self.repo, "s2"), os.getpid()))
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": ""}):
            self.assertEqual(sorted([own, agent]), sorted(spend.transcripts(self.ctx(), home=home)))
            self.assertEqual(sorted([own, agent]), sorted(spend.session_files("s2", home=home)))

    def test_only_the_days_asked_for(self):
        home = self.home()
        old = self.project(home, self.repo, "old.jsonl")
        new = self.project(home, self.repo, "new.jsonl")
        long_ago = time.time() - 40 * 86400
        os.utime(old, (long_ago, long_ago))
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": ""}):
            self.assertEqual([new], spend.transcripts(self.ctx(), days=14, home=home))

    def test_the_ceiling_is_read_where_claude_code_reads_it(self):
        home = self.home()
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_AUTO_COMPACT_WINDOW": "",
                                          "CLAUDE_AUTOCOMPACT_PCT_OVERRIDE": ""}):
            self.assertEqual((0, ""), spend.ceiling_in_effect(self.ctx(), home))
            (home / ".claude" / "settings.json").write_text(
                json.dumps({"autoCompactWindow": 400000}), encoding="utf-8")
            self.assertEqual(400_000, spend.ceiling_in_effect(self.ctx(), home)[0])
            self.write(".claude/settings.json", json.dumps({"autoCompactWindow": "300k"}))
            size, where = spend.ceiling_in_effect(self.ctx(), home)
            self.assertEqual(300_000, size)
            self.assertTrue(where.endswith(".claude/settings.json"))
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_AUTO_COMPACT_WINDOW": "200000"}):
            self.assertEqual((200_000, "CLAUDE_CODE_AUTO_COMPACT_WINDOW"),
                             spend.ceiling_in_effect(self.ctx(), home))

    def test_a_percentage_override_is_the_share_of_the_window(self):
        """The founder runs a million-token window at 60%: compaction at 600k, which `spend`
        reported as the million."""
        home = self.home()
        (home / ".claude" / "settings.json").write_text(
            json.dumps({"env": {"CLAUDE_AUTOCOMPACT_PCT_OVERRIDE": "60"}}), encoding="utf-8")
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_AUTO_COMPACT_WINDOW": "1000000",
                                          "CLAUDE_AUTOCOMPACT_PCT_OVERRIDE": ""}):
            size, where = spend.ceiling_in_effect(self.ctx(), home)
        self.assertEqual(600_000, size)
        self.assertIn("60%", where)
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_AUTO_COMPACT_WINDOW": "",
                                          "CLAUDE_AUTOCOMPACT_PCT_OVERRIDE": "40"}):
            # No window set: the share is of the model's own.
            self.assertEqual(400_000, spend.ceiling_in_effect(self.ctx(), home)[0])

    def test_the_command_prints_the_report(self):
        home = self.home()
        self.project(home, self.repo)
        env = {**os.environ, "HOME": str(home), "CLAUDE_CONFIG_DIR": "",
               "CLAUDE_CODE_AUTO_COMPACT_WINDOW": ""}
        out = subprocess.run([sys.executable, str(BIN / "vbw"), "spend", "--days", "0"],
                             cwd=self.repo, env=env, capture_output=True, text=True, timeout=120)
        self.assertEqual(0, out.returncode, out.stderr)
        self.assertIn("1 conversation(s), a subagent's among them, 1 requests", out.stdout)


class TestCodexSpend(RepoCase):
    def setUp(self):
        super().setUp()
        self.sessions = self.repo.parent / "codex" / "sessions"
        self.sessions.mkdir(parents=True)

    def rollout(self, thread, rows, parent="", cwd=None, kind="user"):
        meta = {"id": thread, "cwd": str(cwd or self.repo), "thread_source": kind}
        if parent:
            meta["parent_thread_id"] = parent
            meta["source"] = {"subagent": {"thread_spawn": {
                "parent_thread_id": parent, "agent_role": "implementer"}}}
        path = self.sessions / (thread + ".jsonl")
        records = [("session_meta", meta), *rows]
        path.write_text("".join(json.dumps({"timestamp": "2020-01-02T03:04:05Z",
                                            "type": k, "payload": p}) + "\n"
                                for k, p in records), encoding="utf-8")

    def usage(self, thread, response, model="m1"):
        return "token_usage_record", {
            "thread_id": thread, "turn_id": response, "response_id": response, "model": model,
            "usage": {"input_tokens": 10, "cached_input_tokens": 7, "output_tokens": 5,
                      "reasoning_output_tokens": 3, "total_tokens": 15},
            "thread_token_usage": {"total_tokens": 900}}

    def report(self, *args, cwd=None):
        out = subprocess.run([sys.executable, str(BIN / "vbw"), "spend", "--codex", *args],
                             cwd=cwd or self.repo, capture_output=True, text=True, timeout=120,
                             env={**os.environ, "CODEX_HOME": str(self.sessions.parent)})
        self.assertEqual(0, out.returncode, out.stderr)
        return out.stdout

    def test_operations_separate_guardian_from_main_and_never_report_message_contents(self):
        main = self.usage("root", "r")
        review = ("event_msg", {"type": "raw_response_completed", "response_id": "review",
                                "guardian": {"parent_turn_id": "r"}, "token_usage": main[1]["usage"]})
        message = ("event_msg", {"type": "item_completed", "item": {
            "id": "p", "type": "UserMessage", "content": [{"type": "text", "text": "+publish abcdef123456"}]}})
        self.rollout("root", [("event_msg", {**review[1], "response_id": "r"}),
                              main, review, review, message, message,
                              ("event_msg", {**review[1], "guardian": None, "response_id": "r"}),
                              ("response_item", {"type": "message", "role": "user", "content": "PRIVATE"}),
                              ("response_item", {"type": "function_call", "call_id": "a",
                                                 "name": "send_message_to_user_async", "arguments": "PRIVATE"}),
                              ("response_item", {"type": "function_call", "call_id": "b",
                                                 "name": "request_user_input_async", "arguments": "PRIVATE"})])
        self.rollout("other", [("event_msg", {**review[1], "response_id": "unrelated"})])
        args = ("--thread", "root", "--days", "0")
        normal = self.report(*args)
        self.assertNotIn("Guardian ", normal)
        report = " ".join(self.report(*args, "--operations").split())
        self.assertIn("Total - 1 3 7 5", report)
        self.assertIn("Guardian - 1 3 7 5", report)
        self.assertIn("Notifications 1 | questions 1", report)
        self.assertIn("+publish 1 | +commit 0", report)
        self.assertNotIn("abcdef123456", report)
        self.assertNotIn("PRIVATE", report)

    def test_operations_count_standalone_confirmation_replies_with_surrounding_whitespace(self):
        replies = [" \t+publish  \n", "\n+commit 123456abcdef\t", "about +publish", "+publish again"]
        messages = [("event_msg", {"type": "item_completed", "item": {
            "id": str(i), "type": "UserMessage", "content": [{"type": "text", "text": text}]}})
                    for i, text in enumerate(replies)]
        self.rollout("root", [self.usage("root", "r"), *messages])
        report = self.report("--thread", "root", "--days", "0", "--operations")
        self.assertIn("+publish 1 | +commit 1", report)
        self.assertNotIn("123456abcdef", report)

    def test_repeated_reads_require_distinct_successes_and_matching_inputs_and_outputs(self):
        read = {"type": "McpToolCall", "status": "completed", "readOnlyHint": True, "server": "s",
                "tool": "get", "arguments": {"a": 1, "b": "PRIVATE"}, "result": {"content": "PRIVATE"}}
        variants = [dict(id="a"), dict(id="a"), dict(id="b", arguments={"b": "PRIVATE", "a": 1}),
                    dict(id="c", result={"content": "changed"}), dict(id="d", arguments={"a": 2}),
                    dict(id="e", status="failed"), dict(id="f", readOnlyHint=False),
                    dict(id="g", error="PRIVATE"), dict(id="h", result=None), dict(id="i", server="other"),
                    dict(id="j", server="cua_repl"), dict(id="k", readOnlyHint=None),
                    dict(id="l", readOnlyHint=None, status="failed"), dict(id="m", readOnlyHint=None, server="cua_repl")]
        rows = [("event_msg", {"type": "item_completed", "item": {**read, **v}}) for v in variants]
        self.rollout("root", [self.usage("root", "r"), *rows])
        self.rollout("agent", [self.usage("agent", "a"), *rows], parent="root")
        report = self.report("--thread", "root", "--days", "0", "--operations")
        self.assertIn("Successful read-only MCP calls 5 | exact repeats 1", report)
        self.assertIn("Successful non-CUA MCP calls without readOnlyHint 1", report)
        self.assertNotIn("PRIVATE", report)

    def test_operations_pair_outputs_by_id_in_the_window_and_separate_sleep(self):
        self.rollout("root", [self.usage("root", "r")])
        path = self.sessions / "root.jsonl"
        events = [(5, "function_call", "s", "clock", "sleep"), (6, "custom_tool_call", "j", "mcp__cua_repl", "js"),
                  (7, "custom_tool_call_output", "j", "", ""), (8, "function_call_output", "s", "", ""),
                  (9, "function_call", "lost", "clock", "sleep"), (10, "function_call_output", "lost", "", "")]
        with path.open("a", encoding="utf-8") as stream:
            for sec, kind, ident, namespace, name in events:
                payload = {"type": kind, "namespace": namespace, "name": name, "call_id": ident, "output": "PRIVATE"}
                stream.write(json.dumps({"timestamp": f"2020-01-02T03:04:{sec:02}Z",
                                         "type": "response_item", "payload": payload}) + "\n")
        (self.sessions / "copy.jsonl").write_bytes(path.read_bytes())
        report = self.report("--operations", "--between", "2020-01-02T03:04:05Z", "2020-01-02T03:04:10Z")
        self.assertIn("CUA calls 1 | resets 0", report)
        self.assertIn("Sleep calls 2 | observed duration 3.000s | unpaired 1", report)
        self.assertIn("Time to non-sleep outputs 1.000s", report)
        self.assertIn("Guardian - unknown", " ".join(report.split()))
        self.assertNotIn("PRIVATE", report)

    def test_orphan_outputs_cannot_complete_a_different_threads_sleep(self):
        call = {"type": "function_call", "namespace": "clock", "name": "sleep", "call_id": "id"}
        self.rollout("root", [self.usage("root", "r"), ("response_item", call)])
        self.rollout("agent", [self.usage("agent", "a"), ("response_item", {
            "type": "function_call_output", "call_id": "id", "output": "PRIVATE"})], parent="root")
        report = self.report("--thread", "root", "--days", "0", "--operations")
        self.assertIn("Sleep calls 1 | observed duration unknown | unpaired 1", report)
        self.assertIn("Paired top-level outputs 0", report)
        self.assertNotIn("PRIVATE", report)

    def test_help_names_both_default_stores(self):
        self.assertIn("archived_sessions", self.report("--help"))

    def test_a_thread_can_span_both_stores_without_expanding_an_explicit_directory(self):
        archive = self.sessions.parent / "archived_sessions"
        archive.mkdir()
        self.rollout("root", [self.usage("root", "r")])
        self.rollout("child", [self.usage("child", "c")], parent="root")
        self.rollout("nested", [self.usage("nested", "n")], parent="child")
        args = ("--thread", "root", "--days", "0")
        (self.sessions / "child.jsonl").rename(archive / "child.jsonl")
        self.assertIn("45 tokens", self.report(*args))
        self.assertIn("15 tokens", self.report(*args, "--sessions", str(self.sessions)))
        (self.sessions / "root.jsonl").rename(archive / "root.jsonl")
        (archive / "copy.jsonl").write_bytes((self.sessions / "nested.jsonl").read_bytes())
        self.assertIn("45 tokens", self.report(*args))
        self.assertIn("0 threads", self.report(*args, "--sessions", str(self.sessions)))

    def test_session_files_cannot_link_out_of_the_selected_directory(self):
        self.rollout("root", [self.usage("root", "r")])
        self.rollout("agent", [self.usage("agent", "a")], parent="root")
        archive = self.sessions.parent / "archived_sessions"
        archive.mkdir()
        target = (self.sessions / "agent.jsonl").rename(archive / "agent.jsonl")
        args = ("--sessions", str(self.sessions), "--thread", "root", "--days", "0")
        for suffix in (".jsonl", ".jsonl.zst"):
            if suffix.endswith(".zst"):
                try:
                    from compression import zstd
                except ImportError:
                    continue
                target.write_bytes(zstd.compress(target.read_bytes()))
            alias = self.sessions / ("alias" + suffix)
            try:
                alias.symlink_to(target)
            except OSError as error:
                self.skipTest(str(error))
            with self.subTest(suffix=suffix):
                report = self.report(*args)
                self.assertIn("15 tokens", report)
                self.assertIn("Incomplete", report)
            alias.unlink()

    def test_an_unreadable_archive_is_not_an_empty_one(self):
        self.rollout("root", [self.usage("root", "r")])
        args = ("--thread", "root", "--days", "0")
        self.assertNotIn("Incomplete", self.report(*args))
        (self.sessions.parent / "archived_sessions").touch()
        self.assertIn("Incomplete", self.report(*args))

    def test_compressed_children_count_once_or_report_the_gap(self):
        self.rollout("root", [self.usage("root", "r")])
        self.rollout("agent", [self.usage("agent", "a")], parent="root")
        args = ("--thread", "root", "--days", "0")
        plain = self.sessions / "agent.jsonl"
        zipped = plain.with_suffix(".jsonl.zst")
        try:
            from compression import zstd
        except ImportError:
            plain.rename(zipped)
            report = self.report(*args)
            self.assertIn("Incomplete", report)
            self.assertIn("zstd", report)
            return
        zipped.write_bytes(zstd.compress(plain.read_bytes()))
        self.assertIn("30 tokens", self.report(*args))
        plain.unlink()
        report = self.report(*args)
        self.assertIn("30 tokens", report)
        self.assertNotIn("Incomplete", report)
        zipped.write_bytes(zipped.read_bytes()[:-3])
        self.assertIn("Incomplete", self.report(*args))

    def test_bad_compressed_header_does_not_hide_the_readable_requests(self):
        self.rollout("root", [self.usage("root", "r")])
        (self.sessions / "bad.jsonl.zst").write_bytes(b"not compressed")
        report = self.report("--thread", "root", "--days", "0")
        self.assertIn("15 tokens", report)
        self.assertIn("Incomplete", report)

    def test_a_tree_counts_only_its_own_responses_once_and_splits_the_cache(self):
        main = self.usage("root", "r")
        self.rollout("root", [main, main, ("compacted", {"compaction_response_id": "r",
                                                        "latest_token_usage_record": main[1]}),
                              ("response_item", {"text": "PRIVATE"})], cwd="C:/other")
        self.rollout("agent", [main, self.usage("agent", "a", "m2"),
                               self.usage("agent", "b", "m2")], parent="root")
        self.rollout("nested", [self.usage("nested", "c")], parent="agent")
        self.rollout("guardian", [self.usage("guardian", "d")], parent="root", kind="guardian_review")
        self.rollout("other", [self.usage("other", "o")])
        report = self.report("--thread", "root", "--days", "0", "--sessions", str(self.sessions),
                             cwd=self.sessions.parent)
        self.assertIn("3 threads", report)
        self.assertIn("--ephemeral", report)
        self.assertIn("unlinked", report)
        self.assertIn("60 tokens", report)
        self.assertIn("1 compaction", report)
        self.assertIn("1 agent follow-up", report)
        self.assertIn("2020-01-02", report)
        self.assertIn("implementer m2 2 6 14 10", " ".join(report.split()))
        self.assertIn("main m1 1 3 7 5", " ".join(report.split()))
        self.assertNotIn("PRIVATE", report)
        self.assertNotIn("incomplete", report.lower())

    def test_scope_and_days_use_the_chat_directory_and_each_response_time(self):
        self.rollout("mine", [self.usage("mine", "m")], cwd=self.repo / "subdir")
        self.rollout("agent", [self.usage("agent", "a")], parent="mine", cwd=self.repo.parent)
        self.rollout("other", [self.usage("other", "o")], cwd=self.repo.parent / "other")
        self.assertIn("30 tokens", self.report("--days", "0"))
        self.assertIn("45 tokens", self.report("--days", "0", "--all"))
        self.assertIn("0 requests", self.report("--days", "1"))

    @unittest.skipUnless(sys.platform == "darwin", "macOS temporary directory aliases")
    def test_system_aliases_select_the_project_but_retargetable_links_do_not(self):
        physical = self.repo.resolve()
        if not (physical.is_relative_to("/private/var") or physical.is_relative_to("/private/tmp")):
            self.skipTest("temporary directory outside the macOS aliases")
        alias = Path("/") / physical.relative_to("/private")
        self.assertTrue(alias.samefile(physical))
        link = physical.parent / "custom-link"
        link.symlink_to(physical, target_is_directory=True)
        self.rollout("mine", [self.usage("mine", "m", "owned")], cwd=alias)
        self.rollout("other", [self.usage("other", "o")], cwd=alias.parent / "other")
        self.rollout("linked", [self.usage("linked", "l")], cwd=link)
        self.rollout("ambiguous", [self.usage("ambiguous", "u")], cwd=link / ".." / physical.name)
        report = self.report("--days", "0", "--operations")
        self.assertIn("15 tokens", report)
        self.assertIn("main owned 1 3 7 5", " ".join(report.split()))
        self.assertIn("60 tokens", self.report("--days", "0", "--all"))

    def test_partial_data_never_silently_looks_like_a_complete_report(self):
        self.rollout("old", [("event_msg", {"type": "token_count"})])
        self.rollout("mine", [self.usage("mine", "m"), ("token_usage_record", {"usage": {}})])
        report = self.report("--days", "0")
        self.assertIn("15 tokens", report)
        self.assertIn("incomplete", report.lower())
        self.assertIn("incomplete", self.report("--thread", "missing").lower())

    def test_windows_drive_and_unc_long_paths_belong_to_their_git_roots(self):
        import ntpath
        from pathlib import PureWindowsPath

        from vibecode_bestway import codexinstall, codexspend

        self.rollout("drive", [self.usage("drive", "a")], cwd=r"\\?\C:\Users\Me\Repo\sub")
        self.rollout("unc", [self.usage("unc", "b")], cwd=r"\\?\UNC\server\share\repo")
        self.rollout("other", [self.usage("other", "c")], cwd=r"\\?\UNC\server\share\repo2")
        roots = [PureWindowsPath(r"C:\Users\me\repo"), PureWindowsPath(r"\\server\share\repo")]
        # Keep the temporary files native while comparing the recorded locations as Windows does.
        with mock.patch.object(codexspend, "Path", PureWindowsPath), \
                mock.patch.object(codexinstall, "os", path=ntpath):
            report = codexspend.report(self.sessions, roots, None, 0, None)
        self.assertIn("30 tokens", report)

    def test_only_absolute_working_directories_can_select_a_project(self):
        self.rollout("relative", [self.usage("relative", "a")], cwd="subdir")
        self.rollout("missing", [self.usage("missing", "b")])
        path = self.sessions / "missing.jsonl"
        lines = path.read_text(encoding="utf-8").splitlines()
        header = json.loads(lines[0])
        del header["payload"]["cwd"]
        path.write_text(json.dumps(header) + "\n" + lines[1], encoding="utf-8")
        self.assertIn("0 requests", self.report("--days", "0"))

    def test_a_partial_last_record_warns_but_a_missing_final_newline_is_fine(self):
        self.rollout("mine", [self.usage("mine", "m")])
        path = self.sessions / "mine.jsonl"
        path.write_bytes(path.read_bytes().rstrip())
        self.assertNotIn("incomplete", self.report("--days", "0").lower())
        with path.open("ab") as stream:
            stream.write(b'\n{"note":"PRIVATE","type":"token_usag')
        report = self.report("--days", "0")
        self.assertIn("15 tokens", report)
        self.assertIn("incomplete", report.lower())
        self.assertNotIn("PRIVATE", report)

    def test_excessively_nested_rollout_rows_are_skipped_and_reported(self):
        self.rollout("mine", [self.usage("mine", "m")])
        path = self.sessions / "mine.jsonl"
        with path.open("a", encoding="utf-8") as stream:
            row = {"timestamp": "2020-01-02T03:04:05Z", "type": "token_usage_record",
                   "payload": self.usage("mine", "deep")[1]}
            # The C JSON decoder can read 3,000 levels on Python 3.13, past Python's frame limit.
            depth = 100_000
            stream.write(json.dumps(row)[:-1] + ', "extra": ' + "[" * depth + "]" * depth + "}\n")
        report = self.report("--days", "0")
        self.assertIn("15 tokens", report)
        self.assertIn("incomplete", report.lower())

    def test_deep_operations_do_not_hide_readable_outputs_or_inflate_repeat_counts(self):
        nested = "PRIVATE"
        for _ in range(100):
            nested = [{"value": nested}]
        rows = [self.usage("mine", "m")]
        for ident, value in (("too-deep", nested), ("valid", {"value": "ok"})):
            rows.extend([
                ("response_item", {"type": "function_call", "name": "lookup", "call_id": ident}),
                ("response_item", {"type": "function_call_output", "call_id": ident, "output": value}),
                ("event_msg", {"type": "item_completed", "item": {
                    "type": "McpToolCall", "id": ident, "server": "s", "tool": "get", "arguments": {},
                    "readOnlyHint": True, "status": "completed", "result": value}})])
        self.rollout("mine", rows)
        report = self.report("--thread", "mine", "--days", "0", "--operations")
        self.assertIn("15 tokens", report)
        self.assertIn("Incomplete", report)
        self.assertIn("Paired top-level outputs 1", report)
        self.assertIn("Successful read-only MCP calls 1 | exact repeats 0", report)
        self.assertNotIn("PRIVATE", report)

    def test_explicit_interval_is_utc_and_excludes_the_upper_bound(self):
        self.rollout("mine", [self.usage("mine", "m")])
        report = self.report("--between", "2020-01-02T03:04:05", "2020-01-02T03:05:00Z")
        self.assertIn("15 tokens", report)
        before = self.report("--between", "2020-01-02T00:00:00Z", "2020-01-02T06:04:05+03:00")
        self.assertIn("0 requests", before)

    def test_bad_rows_do_not_erase_readable_requests_or_manufacture_compactions(self):
        broken = self.usage("mine", "bad")
        broken[1]["usage"]["cached_input_tokens"] = 11
        self.rollout("mine", [broken, self.usage("mine", "good"), ("compacted", {"message": "PRIVATE"})])
        path = self.sessions / "mine.jsonl"
        with path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps({"timestamp": "9999-12-31T23:59:59-05:00",
                                     "type": "token_usage_record", "payload": self.usage("mine", "badtime")[1]}))
        report = self.report("--days", "0")
        self.assertIn("15 tokens", report)
        self.assertIn("0 compactions", report)
        self.assertIn("incomplete", report.lower())
        self.assertNotIn("PRIVATE", report)


class TestOldCheckpointsGo(RepoCase):
    def checkpoint(self, name: str, age_days: float = 0) -> Path:
        path = store.checkpoint_dir(self.ctx()) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("# checkpoint\n", encoding="utf-8")
        when = time.time() - age_days * 86400
        os.utime(path, (when, when))
        return path

    def test_a_sessions_older_checkpoints_go_and_its_newest_stays(self):
        older = self.checkpoint("20261101-100000-aaaaaaaa.md", 2)
        newest = self.checkpoint("20261102-100000-aaaaaaaa.md", 1)
        anothers = self.checkpoint("20261101-090000-bbbbbbbb.md", 2)

        removed = store.prune_checkpoints(self.ctx(), "aaaaaaaa-1111")

        self.assertEqual(1, removed)
        self.assertEqual([False, True, True],
                         [path.exists() for path in (older, newest, anothers)])
        self.assertIn("checkpoint", store.newest_checkpoint(self.ctx(), "aaaaaaaa-1111"))

    def test_a_checkpoint_nobody_came_back_to_for_a_month_goes(self):
        stale = self.checkpoint("20260901-090000-cccccccc.md", 45)
        mine_and_stale = self.checkpoint("20260901-080000-aaaaaaaa.md", 45)

        store.prune_checkpoints(self.ctx(), "aaaaaaaa-1111")

        self.assertFalse(stale.exists())
        self.assertTrue(mine_and_stale.exists())

    def test_the_hook_prunes_as_it_writes(self):
        self.run_hook("session-start", {"session_id": "aaaaaaaa-1111",
                                        "hook_event_name": "SessionStart", "source": "startup"})
        older = self.checkpoint("20261101-100000-aaaaaaaa.md", 2)
        self.run_hook("checkpoint", {"session_id": "aaaaaaaa-1111",
                                     "hook_event_name": "PreCompact", "trigger": "auto"})
        left = sorted(path.name for path in store.checkpoint_dir(self.ctx()).glob("*.md"))
        self.assertFalse(older.exists())
        self.assertEqual(1, len(left), left)


if __name__ == "__main__":
    unittest.main()
