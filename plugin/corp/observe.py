"""Match a complete native status read to exact attempts. No network or state."""

from __future__ import annotations

import json
import sys
import time


def _identifier(value: object) -> str:
    if not isinstance(value, str) or not value.isprintable() or not value or value.strip() != value:
        raise ValueError
    return value


def _unique(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError
    return result


def _targets(batch: dict[str, object]) -> list[str]:
    if ("ids" in batch) == ("correlation" in batch):
        raise ValueError
    wanted = batch.get("ids", [batch.get("correlation")])
    if not isinstance(wanted, list) or not wanted:
        raise ValueError
    ids = [_identifier(value) for value in wanted]
    if len(set(ids)) != len(ids):
        raise ValueError
    return ids


def _snapshot(batch: dict[str, object]) -> list[dict[str, object]]:
    if not isinstance(batch, dict) or batch.get("complete") is not True:
        raise ValueError
    scope = _identifier(batch.get("scope"))
    revision = _identifier(batch.get("revision"))
    rows = batch.get("rows")
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ValueError
    return [row for row in rows
            if (_identifier(row.get("scope")), _identifier(row.get("revision"))) == (scope, revision)]


def observe(batch: dict[str, object]) -> list[dict[str, str]]:
    """One scope includes the service, account and environment. Use a single live
    snapshot. Repeated rows are ambiguous even when the status values agree.
    """
    rows = _snapshot(batch)
    wanted = _targets(batch)
    keys = set(wanted)
    matched: dict[str, dict[str, str]] = {}
    seen: set[str] = set()
    for row in rows:
        attempt = _identifier(row.get("id"))
        key = attempt if "ids" in batch else _identifier(row.get("correlation"))
        if attempt in seen or key in matched:
            raise ValueError
        seen.add(attempt)
        if key in keys:
            matched[key] = {"id": attempt, "status": _identifier(row.get("status"))}
    if matched.keys() != keys:
        raise ValueError
    return [matched[key] for key in wanted]


def _sample(batch: object) -> tuple[tuple[str, str], int, dict[str, str]]:
    if not isinstance(batch, dict) or set(batch) != {"scope", "revision", "ids", "rows", "complete", "observed_at"}:
        raise ValueError
    stamp = batch["observed_at"]
    if type(stamp) is not int or stamp <= 0:
        raise ValueError
    statuses = {row["id"]: row["status"] for row in observe(batch)}
    return (batch["scope"], batch["revision"]), stamp, statuses


def changes(data: dict[str, object], now: int) -> list[dict[str, str]]:
    """Compare two complete reads of the same attempts. Read times come from the caller."""
    if not isinstance(data, dict) or set(data) != {"current", "previous", "max_age_s"}:
        raise ValueError
    age = data["max_age_s"]
    scope, stamp, current = _sample(data["current"])
    prior, last, before = _sample(data["previous"])
    if type(age) is not int or age <= 0 or not 0 <= now - stamp <= age or last >= stamp:
        raise ValueError
    if scope != prior or before.keys() != current.keys():
        raise ValueError
    return [{"id": key, "status": state} for key, state in current.items() if before[key] != state]


def main() -> int:
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8"), object_pairs_hook=_unique)
        if sys.argv[1:] == ["--changes"]:
            receipts = changes(data, int(time.time()))
        elif not sys.argv[1:]:
            receipts = observe(data)
        else:
            raise ValueError
    except (ValueError, RecursionError, OSError):
        print('{"result": "unresolved"}')
        return 1
    print(json.dumps(receipts))
    return 0


if __name__ == "__main__":
    sys.exit(main())
