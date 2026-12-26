"""Desktop sends async question replies as user text, including the question (#589)."""

from __future__ import annotations

import json
from datetime import datetime, timezone

from helpers import git
from test_codex_gates_answer_as_codex_reads import CodexCase
from test_the_founders_word_and_limits_from_a_codex_rollout import entries, says, user_message

from vibecode_bestway import evidence, founder

CHAT = "01a26fae-6ac3-78d0-9064-302daf0351cc"


def desktop_reply(question: str, answer: str) -> str:
    item = json.dumps(["request_user_input_async", "call_1", 0], separators=(",", ":"))
    body = [{"questionItemId": item, "question": question, "answer": answer}]
    return f"<send_user_message_question_reply>\n{json.dumps(body)}\n</send_user_message_question_reply>\n"


class TestDesktopMergeApproval(CodexCase):
    def test_explain_the_limit_before_asking_even_after_compaction(self):
        for source in ("startup", "compact"):
            proc = self.codex("session-start", "SessionStart.json", source=source)
            lead = json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]
            self.assertIn("cannot verify a button", lead)
            self.assertIn("+merge", lead)
            self.assertIn("plain chat message", lead)
            self.assertFalse(founder.approvals_said(lead))
            self.assertIn("Never offer `+merge`", lead)

    def test_unfinished_reply_cannot_expose_an_option_as_a_grant(self):
        self.assertFalse(founder.approvals_said("<send_user_message_question_reply>\n+merge"))

    def test_only_the_plain_message_allows_the_merge(self):
        git(["checkout", "-q", "-b", "feat/x"], self.repo)
        git(["remote", "add", "origin", "https://github.com/o/r.git"], self.repo)
        self.write("src/app.py", "x = 1\n")
        self.commit("add app")
        evidence.record_green(self.ctx(), ["pytest"])
        self.codex("session-start", "SessionStart.json", session_id=CHAT)
        create = {"command": "gh pr create --fill"}
        self.codex("pre-tool", "PreToolUse.Bash.json", tool_input=create, session_id=CHAT)
        self.codex("pr-opened", "PostToolUse.Bash.json", tool_input=create, session_id=CHAT,
                   tool_response="https://github.com/o/r/pull/48\r\n")
        reply = desktop_reply("Merge https://github.com/o/r/pull/48?", "+merge")
        self.submit(reply)
        self.record(reply, desktop_reply("Merge #48 and #49?", "+merge"), reply,
                    desktop_reply("Say +merge for #48?", "Wait"), "> +merge",
                    "<send_user_message_question_reply>\n+merge")
        denied = self.merge()
        self.assert_refused(denied, "no `+merge`")
        self.assertIn("cannot verify a button", self.hook_reason(denied))
        self.assertNotIn("AskUserQuestion", self.hook_reason(denied))
        self.submit(self.hook_reason(denied).split("\n", 1)[1])
        self.assert_refused(self.merge(), "no `+merge`")
        self.submit("+merge")
        self.assert_let_through(self.merge())

    def submit(self, text: str):
        proc = self.codex("prompt-capture", "UserPromptSubmit.json", session_id=CHAT, prompt=text)
        self.assertEqual(0, proc.returncode, proc.stderr)

    def record(self, *messages: str):
        template = user_message(entries())
        with (self.tmp / "rollout.jsonl").open("w", encoding="utf-8") as log:
            for index, text in enumerate(messages):
                row = says(template, text)
                row["timestamp"] = datetime.now(timezone.utc).isoformat()
                row["payload"]["item"]["id"] = f"reply-{index}"
                log.write(json.dumps(row) + "\n")

    def merge(self):
        command = f"gh pr merge 48 --squash --match-head-commit {self.ctx().head}"
        return self.codex("pre-tool", "PreToolUse.Bash.json", session_id=CHAT,
                          tool_input={"command": command})
