"""Read a Codex conversation and its agents on demand, without storing their messages.

The per-response usage already includes cached input in input, reasoning in output and
compactions in the stream. Neither the cumulative counters nor the copy of the last
response inside a compaction is another request.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import sys
from collections import Counter, defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import BinaryIO

from . import codexinstall, hostos, quick, rollout, store

_EARLIEST = datetime.min.replace(tzinfo=timezone.utc)
_LATEST = datetime.max.replace(tzinfo=timezone.utc)


def _utc(value: object) -> datetime:
    if not isinstance(value, str):
        raise ValueError
    stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return stamp.astimezone(timezone.utc) if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)


def _interval(days: float, between: list[str] | None) -> tuple[datetime, datetime]:
    try:
        if between:
            start, end = map(_utc, between)
            if start < end:
                return start, end
        elif days >= 0:
            return (datetime.now(timezone.utc) - timedelta(days=days) if days else _EARLIEST), _LATEST
    except (ValueError, OverflowError) as error:
        raise ValueError("Invalid date or day count") from error
    raise ValueError("Expected non-negative days or an increasing pair of ISO 8601 timestamps")


def _object(value: object) -> dict:
    return value if isinstance(value, dict) else {}


def _id(value: object) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError
    return value


def _label(value: object, fallback: str) -> str:
    """Only print model and role names, never arbitrary transcript text or terminal controls."""
    return value if isinstance(value, str) and re.fullmatch(r"[\w./:-]{1,100}", value) else fallback


@dataclass
class _Thread:
    path: Path
    ident: str
    parent: str
    role: str
    cwd: Path


def _location(value: str) -> Path:
    """A missing, relative or ambiguous recorded cwd cannot establish project membership."""
    path = Path(value)
    if not path.is_absolute() or ".." in path.parts:
        return Path()
    return hostos.system_path(Path(codexinstall._plain(value)))


@contextmanager
def _stream(path: Path) -> Iterator[BinaryIO]:
    """Read both the header and the usage through the same decoder, without a scratch copy."""
    if not stat.S_ISREG(path.lstat().st_mode):
        raise OSError("not a regular session file")
    if path.suffix != ".zst":
        with path.open("rb") as stream:
            yield stream
        return
    if "compression" not in sys.stdlib_module_names:
        raise OSError("zstd unavailable")
    try:
        from compression import zstd
    except ImportError as error:
        raise OSError("zstd unavailable") from error
    try:
        with zstd.open(path, "rb") as stream:
            yield stream
    except (zstd.ZstdError, EOFError) as error:
        raise OSError("invalid zstd stream") from error


def _header(path: Path) -> _Thread | None:
    with _stream(path) as stream:
        entry = rollout._entry(stream.readline())
    meta = _object(entry.get("payload"))
    ident = _id(meta.get("id") or meta.get("session_id"))
    if entry.get("type") != "session_meta":
        raise ValueError
    if meta.get("thread_source") == "guardian_review":
        return None
    agent = _object(_object(meta.get("source")).get("subagent"))
    spawn = _object(agent.get("thread_spawn"))
    parent = meta.get("parent_thread_id") or spawn.get("parent_thread_id") or ""
    role = _label(meta.get("agent_role") or spawn.get("agent_role"), "agent") if parent else "main"
    return _Thread(path, ident, str(parent), role, _location(str(meta.get("cwd") or "")))


@dataclass
class _Totals:
    requests: int = 0
    uncached: int = 0
    cached: int = 0
    output: int = 0

    def add(self, usage: dict) -> None:
        inputs, cached, output = (usage.get(k) for k in ("input_tokens", "cached_input_tokens",
                                                        "output_tokens"))
        if not all(type(n) is int and n >= 0 for n in (inputs, cached, output)) or cached > inputs:
            raise ValueError
        self.requests += 1
        self.uncached += inputs - cached
        self.cached += cached
        self.output += output

    def merge(self, group: _Totals) -> None:
        self.requests += group.requests
        self.uncached += group.uncached
        self.cached += group.cached
        self.output += group.output


def _check_nesting(payload: dict) -> None:
    """The JSON decoder can accept deeper containers than the encoder can safely serialize."""
    stack = [iter(payload.values())]
    while stack:
        for value in stack[-1]:
            if isinstance(value, (dict, list)):
                if len(stack) >= quick.MAX_NESTING:
                    raise ValueError
                stack.append(iter(value.values() if isinstance(value, dict) else value))
                break
        else:
            stack.pop()


def _read_digest(item: dict) -> bytes:
    """Compare complete recorded reads, even when object keys were emitted in a different order."""
    identity = (item["server"], _id(item.get("tool")), item.get("environmentId"),
                item.get("pluginId"), item["arguments"], item["result"])
    return hashlib.sha256(json.dumps(identity, sort_keys=True, separators=(",", ":")).encode()).digest()


@dataclass
class _Operations:
    """Each metric has one source. A nested MCP item is never another top-level call."""

    reviews: dict[str, _Totals] = field(default_factory=dict)
    unclassified: int = 0
    items: set[str] = field(default_factory=set)
    reads: set[bytes] = field(default_factory=set)
    repeats: int = 0
    replies: Counter = field(default_factory=Counter)
    tools: Counter = field(default_factory=Counter)
    pending: dict[str, tuple[str, datetime, bool]] = field(default_factory=dict)
    local: set[str] = field(default_factory=set)
    finished: set[str] = field(default_factory=set)
    seconds: Counter = field(default_factory=Counter)
    output_bytes: int = 0

    def observe(self, kind: str, payload: dict, stamp: datetime) -> None:
        event = payload.get("type")
        if event in ("item_completed", "function_call_output", "custom_tool_call_output"):
            _check_nesting(payload)
        if kind == "response_item":
            self.tool(payload, stamp)
        elif kind == "event_msg" and event == "raw_response_completed" and isinstance(payload.get("guardian"), dict):
            response = _id(payload.get("response_id"))
            if response not in self.reviews:
                usage = _Totals()
                usage.add(_object(payload.get("token_usage")))
                self.reviews[response] = usage
        elif kind == "event_msg" and event == "item_completed":
            self.completed(_object(payload.get("item")))

    def guardian(self, responses: set[str]) -> _Totals:
        """Normal usage records take priority regardless of the order of the raw events."""
        total = _Totals()
        for response, usage in self.reviews.items():
            if response not in responses:
                total.merge(usage)
        return total

    def completed(self, item: dict) -> None:
        if item.get("type") == "UserMessage":
            text = rollout._text_of(item.get("content")).strip()
            match = re.fullmatch(r"(\+publish|\+commit)(?: [a-f0-9]{12})?", text)
            if match and _id(item.get("id")) not in self.items:
                self.replies[match[1]] += 1
                self.items.add(item["id"])
        elif item.get("type") == "McpToolCall":
            self.mcp(item)

    def mcp(self, item: dict) -> None:
        if item.get("status") != "completed" or item.get("error") or _id(item.get("server")) == "cua_repl":
            return
        result = item.get("result")
        if result is None or _object(result).get("isError") or _id(item.get("id")) in self.items:
            return
        self.items.add(item["id"])
        hint = item.get("readOnlyHint")
        if not isinstance(hint, bool):
            self.unclassified += 1
        elif hint and "arguments" in item:
            digest = _read_digest(item)
            self.repeats += digest in self.reads
            self.reads.add(digest)

    def tool(self, payload: dict, stamp: datetime) -> None:
        kind = payload.get("type")
        if kind in ("function_call_output", "custom_tool_call_output"):
            self.output(payload, stamp)
        elif kind in ("function_call", "custom_tool_call"):
            ident = _id(payload.get("call_id"))
            self.local.add(ident)
            if ident in self.pending or ident in self.finished:
                return
            name = _id(payload.get("name"))
            namespace = payload.get("namespace")
            tool = f"{namespace}.{name}" if namespace in ("clock", "mcp__cua_repl") else name
            self.tools[tool] += 1
            self.pending[ident] = (kind + "_output", stamp, tool == "clock.sleep")

    def output(self, payload: dict, stamp: datetime) -> None:
        ident = payload.get("call_id")
        if not isinstance(ident, str) or ident not in self.local or ident not in self.pending:
            return
        expected, start, sleep = self.pending[ident]
        if payload["type"] != expected or stamp < start or payload.get("output") is None:
            return
        encoded = json.dumps(payload["output"], ensure_ascii=False, separators=(",", ":"))
        self.output_bytes += len(encoded.encode("utf-8"))
        self.seconds[sleep] += (stamp - start).total_seconds()
        self.finished.add(ident)
        del self.pending[ident]

    def operation_rows(self) -> list[str]:
        t = self.tools
        missing = sum(sleep for _, _, sleep in self.pending.values())
        sleep_time = f"{self.seconds[True]:.3f}s" if True in self.seconds else "unknown"
        other_time = f"{self.seconds[False]:.3f}s" if False in self.seconds else "unknown"
        return [
            "Observed operations (Guardian excluded from Total)",
            f"CUA calls {t['mcp__cua_repl.js']} | resets {t['mcp__cua_repl.js_reset']}",
            f"Notifications {t['send_message_to_user_async']} | questions {t['request_user_input_async']}",
            f"Confirmation replies | +publish {self.replies['+publish']} | +commit {self.replies['+commit']}",
            f"Successful read-only MCP calls {len(self.reads) + self.repeats} | exact repeats {self.repeats} (CUA excluded)",
            f"Successful non-CUA MCP calls without readOnlyHint {self.unclassified}",
            f"Sleep calls {t['clock.sleep']} | observed duration {sleep_time} | unpaired {missing}",
            f"Time to non-sleep outputs {other_time} | unpaired {len(self.pending) - missing}",
            f"Paired top-level outputs {len(self.finished)} | {self.output_bytes} bytes (compact UTF-8 JSON)",
            "Intervals sum matched pairs and may overlap. Time to a verified outcome is unknown.",
        ]


def _needs_parse(raw: bytes) -> bool:
    """Also check a possible torn write, even if it ended before the type was complete."""
    return not raw.endswith((b"}\n", b"}\r\n")) or b'"token_usage_record"' in raw or b'"compacted"' in raw


@dataclass
class _Report:
    since: datetime
    until: datetime
    operations: _Operations | None = None
    groups: dict[tuple[str, str], _Totals] = field(default_factory=lambda: defaultdict(_Totals))
    responses: set[str] = field(default_factory=set)
    compactions: set[str] = field(default_factory=set)
    threads: set[str] = field(default_factory=set)
    turns: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))
    first: datetime = _LATEST
    last: datetime = _EARLIEST
    incomplete: bool = False
    unreadable_zstd: bool = False

    def unreadable(self, path: Path) -> None:
        self.incomplete = True
        self.unreadable_zstd |= path.suffix == ".zst"

    def compacted(self, payload: dict, stamp: datetime) -> None:
        if self.since <= stamp < self.until:
            self.compactions.add(_id(payload.get("compaction_response_id")))

    def read(self, thread: _Thread) -> None:
        """A child can inherit the parent's history. Attribute only the child's own rows."""
        found = False
        if self.operations:
            self.operations.local.clear()
        with _stream(thread.path) as stream:
            for raw in stream:
                if self.operations is None and not _needs_parse(raw):
                    continue
                try:
                    found |= self.read_entry(thread, rollout._entry(raw))
                except (ValueError, OverflowError):
                    self.incomplete = True
        self.incomplete |= not found

    def read_entry(self, thread: _Thread, entry: dict) -> bool:
        """Return whether the thread supplied a usage record, even outside the selected period."""
        if not entry:
            raise ValueError
        payload = _object(entry.get("payload"))
        kind = entry.get("type")
        if kind == "compacted":
            self.compacted(payload, _utc(entry.get("timestamp")))
        elif payload.get("thread_id", thread.ident) == thread.ident:
            if kind == "token_usage_record":
                self.request(thread, payload, _utc(entry.get("timestamp")))
                return True
            if self.operations and kind in ("event_msg", "response_item"):
                stamp = _utc(entry.get("timestamp"))
                if self.since <= stamp < self.until:
                    self.operations.observe(kind, payload, stamp)
        return False

    def request(self, thread: _Thread, payload: dict, stamp: datetime) -> None:
        if not self.since <= stamp < self.until:
            return
        response = _id(payload.get("response_id"))
        if response in self.responses:
            return
        model = _label(payload.get("model"), "unknown")
        self.groups[thread.role, model].add(_object(payload.get("usage")))
        self.responses.add(response)
        self.threads.add(thread.ident)
        if thread.parent and payload.get("turn_id"):
            self.turns[thread.ident].add(str(payload["turn_id"]))
        self.first, self.last = min(self.first, stamp), max(self.last, stamp)

    def render(self) -> str:
        total = _Totals()
        row = "{:<20} {:<15} {:>8} {:>14} {:>12} {:>9}".format
        rows = [row("Role", "Model", "Requests", "Uncached-input", "Cached-input", "Output")]
        for (role, model), group in sorted(self.groups.items()):
            rows.append(row(role, model, group.requests, group.uncached, group.cached, group.output))
            total.merge(group)
        n = len(self.responses)
        rows.append(row("Total", "-", n, total.uncached, total.cached, total.output))
        tokens = total.uncached + total.cached + total.output
        follows = sum(len(turns) - 1 for turns in self.turns.values())
        lines = [f"Codex (excluding guardian reviews) | {len(self.threads)} threads | {n} requests | {tokens} tokens",
                 f"{len(self.compactions)} compactions | {follows} agent follow-up turns"]
        if n:
            lines.append(f"{self.first.isoformat()} to {self.last.isoformat()}")
        if self.incomplete or self.compactions - self.responses:
            lines.append("Incomplete data. Some rollouts or request records are missing or unreadable.")
        if self.unreadable_zstd:
            lines.append("Cannot read some .jsonl.zst logs. Check for damage or use Python 3.14+ with zstd.")
        if self.operations:
            g = self.operations.guardian(self.responses)
            if g.requests < len(self.operations.reviews):
                lines.append("Overlapping response IDs counted only in Total. Guardian attribution unknown.")
            rows.append(row("Guardian", "-", g.requests, g.uncached, g.cached, g.output) if g.requests
                        else row("Guardian", "-", "unknown", "unknown", "unknown", "unknown"))
            rows.extend(self.operations.operation_rows())
        return "\n".join(lines + rows)


def _files(sessions: Path | None, result: _Report) -> list[_Thread]:
    """Resolve parent links across stores before selecting a thread. An explicit path stands alone."""
    if sessions is None:
        home = codexinstall.codex_home()
        roots = [home / "sessions", home / "archived_sessions"]
    else:
        roots = [sessions]

    def failed(error: OSError) -> None:
        # Either default store can be absent, especially on a fresh install.
        if not (isinstance(error, FileNotFoundError) and error.filename in map(os.fspath, roots)):
            result.incomplete = True

    files = []
    for root in roots:
        for path in store.files_under(root, onerror=failed):
            if not path.name.endswith((".jsonl", ".jsonl.zst")):
                continue
            try:
                item = _header(path)
            except (ValueError, OSError):
                result.unreadable(path)
                continue
            if item is not None:
                files.append(item)
    if not files:
        result.incomplete = True
    return files


def _scope(files: list[_Thread], roots: list[Path] | None, thread: str | None) -> set[str]:
    """Follow parent links independently of file order, date and each agent's own directory."""
    children = defaultdict(set)
    selected = set()
    for item in files:
        children[item.parent].add(item.ident)
        if thread and item.ident == thread:
            selected.add(item.ident)
        elif roots is not None and not item.parent and any(item.cwd.is_relative_to(root) for root in roots):
            selected.add(item.ident)
    pending = list(selected)
    while pending:
        more = children[pending.pop()] - selected
        pending.extend(more)
        selected.update(more)
    return selected


def report(sessions: Path | None, roots: list[Path] | None, thread: str | None,
           days: float, between: list[str] | None, *, operations: bool = False) -> str:
    result = _Report(*_interval(days, between), operations=_Operations() if operations else None)
    files = _files(sessions, result)
    selected = _scope(files, roots, thread) if thread or roots is not None else None
    if thread and not selected:
        result.incomplete = True
    for item in files:
        if selected is None or item.ident in selected:
            try:
                result.read(item)
            except OSError:
                result.unreadable(item.path)
    return (result.render() + "\nSaved rollouts only. Runs without logs (e.g. --ephemeral) are missing. "
            "Thread totals exclude unlinked CLI runs.")
