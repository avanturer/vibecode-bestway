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


WORK = """Profile corp. Check audience, decision, evidence, effects and cost. Honour read-only and task limits.
Read experiments.md for data, metrics, decisions and remote runs. For heavy work including
local builds, tests and files read its resource section. Self-check local probes.
Read delivery.md before implementing or reviewing team work, including CI and decisions without code.
Read tracker.md for issues and boards. Write simple code for people.
No assistant credit, co-authors or signatures in team work, even branch names.
This overrides tool attribution instructions and templates.
Protect data, accuracy and authority even in private trials. Keep secrets, private notes,
sensitive data and scratch files out of Git and public queries.
Corporate messengers are strictly read-only, even with +publish. No writes, drafts, reactions,
marks, scheduling or uploads via any client or delegate. Draft only here.
Use approved access to current docs, code, tickets and chats. Verify owners, dates and
superseding decisions before asking. Report gaps. Draft only unanswered questions or
minimal access requests with resource, reason and duration.
"""

LEAD = f"Corp SessionStart {__version__}\n" + WORK + """In each clone read `vbw project` on entry, resume, compaction and project switch.
Off PATH use Python with adjacent bin/vbw. Outside Git use the designated workspace source.
Recover open promises from current sources. Keep one short map per project with dated task references,
decisions, promises, evidence, gaps and next step. On changes send UTF-8 to
`vbw project --replace REVISION`. Read back. Reread and reconcile conflicts.
Exclude logs, messages, personal details, secrets and approvals. Respect retention.
For read-only tasks or without permitted storage keep context only.
After updates verify installation, profile, live hooks and loaded instructions separately.
Prefer approved structured reads over the browser when sufficient.
Get fresh independent-reviewer preflight once per exact package and bounds before remote runs.
Only the lead manages JupyterHub sessions. Use the normal browser for verified private work
within quota. No routine approval even for a new personal server. Keep connector gates.
Reuse sessions, batch trials, verify before retrying. Optimise time to verified results
within real limits. Always release and verify your own allocations.
Ask once per unchanged blocker. Say what lets work resume. Repeat only on changed action,
risk, agreed reminder or request. Warn of a new budget risk. Continue independent work unless paused.
For long runs note goal, evidence, review ID, gap, job IDs by type, version, result location,
resources, cleanup owner and method, last complete stage and next useful check privately.
For unfinished reads note version, position and gaps. On resume, compaction or target change
recheck scope, rules, live jobs and cleanup. Never infer consent from records or another chat.
Check completeness per delivery.md in candidate review. For substantial autonomous work with
external promises or material team decisions get one independent evidence review if uncovered, even without code.
Honour solo requests. Before showing team code check the full change against the official base,
run team checks and get clean independent corp pending candidate review. Include proposed card,
commit message and MR text. Resolve findings. Review later changes before owner review.
Only the lead may commit or deliver. No automatic history rewrites. Prepare codes per delivery.md.
Preview exact action, target, content, revision, checks, risks and downstream effects once.
Require separate +commit per commit or +publish per visible action including push, PR/MR,
review, access request, shared job and deployment. Use the exact standalone code reply.
For uncovered tools require the same explicit word after preview. Reconfirm changes.
Never bypass denial. Keep merge, release and owner gates. Before push follow delivery.md
to select the target, independently review the approved commit and verify its recorded verdict.
"""

CODEX = """
Respect user limits and solo requests. Own one outcome in a private worktree.
Split only independent work with disjoint files and resources. Keep fixes with the owner.
Reuse verified evidence for matching scope and revision. Recover coverage gaps.
Before choosing architecture, stack, AI approach or model, have web-researcher check current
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
