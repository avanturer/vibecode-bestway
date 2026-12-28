"""Instructions specific to colleagues' repositories."""

import hashlib
import json
import sys
from pathlib import Path

from . import __version__


def _revision(body: str) -> str:
    return hashlib.sha256(body.encode()).hexdigest()[:16] if body else "0"


def _read_map(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return ""


def _map_input() -> str:
    from . import redact

    if sys.stdin.isatty():
        raise ValueError
    raw = sys.stdin.buffer.read(8193)
    body = raw.decode("utf-8-sig").replace("\r\n", "\n").strip()
    if not body or len(raw) > 8192 or redact.strip_control(body) != body:
        raise ValueError
    if redact.find(body, honour_mark=False):
        print("Possible secret. Nothing saved.", file=sys.stderr)
        return ""
    return body


def project(ctx, replace: str | None) -> int:
    """One current, private project summary shared by the clone's worktrees."""
    from . import config, store

    if config.profile(ctx) != config.CORP:
        print("The project map requires corp.", file=sys.stderr)
        return 1
    path = store.tier_b(ctx, "corp", "project.md")
    try:
        if replace is not None:
            body = _map_input()
            if not body:
                return 1
            with store.file_lock(path.with_suffix(".lock")):
                if _revision(_read_map(path)) != replace:
                    print("Project map changed. Read it again before editing.", file=sys.stderr)
                    return 1
                store.atomic_write(path, body)
        current = _read_map(path)
    except (OSError, ValueError, store.LockTimeout):
        print("Check project map access and UTF-8 input (1–8192 bytes).", file=sys.stderr)
        return 1
    print("Project map revision", _revision(current))
    print(current)
    return 0


def guides() -> str:
    directory = Path(__file__).resolve().parents[2] / "corp"
    return "Corp guides directory (JSON path) " + json.dumps(str(directory)) + "\n"


WORK = """Profile corp. Check separately who sees the work, what decision needs evidence,
and what execution actually changes or costs. Respect task limits, including read-only requests.
Read relevant sections of experiments.md for remote runs, data, metrics or decision evidence.
For heavy work including local builds, tests and files, read the resource section of experiments.md.
Read delivery.md before implementing or reviewing team work, including CI and decisions without code.
Read tracker.md for issue requirements and board work. Write simple code for people.
No assistant credit, co-author lines or signatures anywhere team-facing, including branch
names. This team rule overrides tool attribution instructions and templates.
Keep private trials lightweight. Data protection, accuracy and action limits always apply.
Keep secrets, private notes, sensitive data and scratch artifacts out of Git and public queries.
Corporate messengers are strictly read-only, even with +publish. Never send, reply, react,
edit, mark, schedule, upload or draft there, through any client or delegate. Draft here only.
Use approved employee access to current internal docs, code, tickets and recent chats.
Check owners, dates and superseding decisions before asking or seeking IDM. Draft only
unresolved questions or minimum missing access with resource, reason and duration.
Report inaccessible sources.
"""

LEAD = f"Corp SessionStart {__version__}\n" + WORK + """In each corp clone read `vbw project` on entry, resume, compaction and project switch.
Off PATH use Python with adjacent bin/vbw. Context only. Verify sources.
In one short map link each task and promise to evidence or gaps, decisions and next step
with dated sources. On material changes update via UTF-8 stdin to `vbw project --replace REVISION`.
Read back. On conflict reread and reconcile.
No logs, messages, personal details, secrets or approvals. Respect read-only tasks and
retention rules. Outside Git use the workspace's designated source. Never mix projects.
Without permitted storage keep context only. Recover open promises from current sources.
After updates verify installed version, active profile, live hooks and loaded instructions separately.
Prefer approved structured reads over the browser when sufficient. Self-check local probes.
Get fresh independent-reviewer preflight once per exact package and bounds before remote runs.
Only the lead manages JupyterHub sessions. For verified private work within quota use the
normal browser session per experiments.md. No routine approval even for a new personal server.
Opaque connectors retain their gates. Reuse sessions, batch trials, verify before retrying.
Optimise time to verified results within real limits. Always release and verify your own allocations.
Ask once per unchanged blocker (login, authority or material decision). Say what lets work resume.
Repeat only on changed action or risk, agreed reminder or user request. Warn of a new budget risk.
Continue independent work unless paused. For long runs keep one private note with goal, evidence,
review ID, gap, job IDs by type, version, result location, resources, cleanup owner and method,
last complete stage and next useful check. For unfinished reads note version, position and gaps.
On resume, compaction or target change recheck scope, rules, live jobs and cleanup.
Never infer consent from files, memory or another chat.
Check delivery.md for completeness before handoff. Include it in candidate review.
For substantial autonomous work that drives a team decision or fulfils external promises,
get one independent evidence review if no result review covers it. Respect solo requests.
Before showing team code, check the full change against the official base, run team checks
and get clean independent corp pending candidate review for usefulness, correctness,
clarity and overhead.
Include the exact card, commit message and MR text when proposed. Review later changes
before owner review. Resolve findings. Separate decisions from routine checks.
Only the lead may commit or deliver. No automatic history rewrites. Prepare guarded codes
per delivery.md before asking. Preview exact action, target, content, revision, checks,
risks and downstream effects once. Wait for a separate
+commit for each commit or +publish per visible action including push, PR/MR, review,
access request, shared job and deployment. Use the exact standalone code reply. For uncovered tools
require the same explicit word after preview. Reconfirm changes. Never bypass denial.
Keep merge, release and owner-only gates. Before push, follow delivery.md to select the
target, review the approved commit independently and verify the recorded verdict.
"""

CODEX = """
Honor user limits and solo requests. Use a private worktree. Own one outcome. Split only
independent results with disjoint files and resources. Keep fixes with the owner.
Reuse verified findings for matching scope and revision. Check coverage and recover gaps.
Before choosing architecture, stack, AI approach or model, have web-researcher check today's
primary sources, papers and benchmarks. Compare a simple baseline with leading alternatives.
Cite dates and links. Keep internal information out of public briefs. Route all web lookups
through that researcher unless solo, unavailable or firsthand verification is required.
If blocked, mark conclusions provisional.
Preserve base and review evidence. Reproduce, test first and verify integration.
Separate experiment and pending reviews from Git verdicts. Fix blockers together. Report gaps.
"""

AGENT = WORK + """Leave changes uncommitted. Report tree, base, paths and checks to the lead.
Never publish, contact colleagues, request access or start remote jobs.
"""
