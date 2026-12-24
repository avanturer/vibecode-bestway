"""User-selected Codex workspaces. Keep a path, never a copy of the instructions."""

from __future__ import annotations

import hashlib
import json
import os
import re
import uuid
from pathlib import Path

from . import codexinstall, hookio, hostos, quick, store


def registry() -> Path:
    return Path(quick.workspace_file())


def expanded(line: str) -> str:
    """Resolve the home prefixes for the shell write check without evaluating a shell."""
    homes = {"HOME": str(Path.home()), "CODEX_HOME": str(codexinstall.codex_home())}
    return re.sub(r"\$(?:\{(CODEX_HOME|HOME)\}|(CODEX_HOME|HOME)\b)|(?<!\S)~(?=/)",
                  lambda m: homes[m[1] or m[2] or "HOME"], line)


def _registrations() -> dict[Path, bool]:
    return {Path(path): corporate for path, corporate in quick.registrations().items()}


def rules(root: Path) -> Path | None:
    if hostos.resolve(root) != root:
        return None
    for name in ("AGENTS.override.md", "AGENTS.md"):
        path = root / name
        if hostos.is_symlink(path):
            return None
        if hostos.is_file(path):
            with path.open("rb") as stream:
                if any(line.strip() for line in stream):
                    return path
    return None


def bind(common: Path, folder: str, *, corporate: bool = False) -> Path:
    root = hostos.resolve(Path(folder).expanduser())
    if not common.is_relative_to(root) or root in (Path.home(), root.parent):
        raise ValueError("Choose a workspace containing the main clone, below the filesystem root.")
    if not str(root).isprintable() or not rules(root):
        raise ValueError("Choose a workspace with a readable, nonempty AGENTS.md or AGENTS.override.md.")
    file = registry()
    with store.file_lock(file.with_suffix(".lock")):
        roots = _registrations()
        roots[root] = corporate or roots.get(root, False)
        store.atomic_write(file, "".join(("corp\t" if roots[p] else "") + f"{p}\n" for p in sorted(roots)))
    return root


def find(cwd: str) -> Path | None:
    """Follow a linked checkout back to its clone even outside the selected folder."""
    roots = _registrations()
    if not roots:
        return None
    here = hostos.resolve(cwd)
    common = hookio.common_dir_of(str(here))
    for place in (common, here):
        if place is not None:
            for parent in (place, *place.parents):
                if parent in roots:
                    return parent
    return None


def active(cwd: str) -> Path | None:
    from . import config, gitctx

    root = find(cwd)
    if root and hookio.common_dir_of(cwd) and not config.enforcing(gitctx.resolve(cwd))[0]:
        return None
    return root


def corporate(cwd: str) -> bool:
    common = hookio.common_dir_of(cwd)
    if common:
        return quick.profile(str(common)) == quick.CORP
    return quick.corp_folder(cwd)


def _review_path(chat: str) -> Path:
    return registry().parent / "reviews" / (hashlib.sha256(chat.encode()).hexdigest() + ".json")


class ReviewUnavailable(Exception):
    """The selected comparison cannot safely be used for a Git verdict."""


def _receipt(path: Path) -> Path:
    """Keep only an opaque selection ID outside the workspace store, which can go read-only."""
    cache = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(cache) / "vibecode-bestway" / "review-selections" / path.name


def _review_location(ctx, explicit: bool):
    chat = os.environ.get(hookio.SESSION_ENV) or os.environ.get("CODEX_THREAD_ID")
    tree = str(ctx.worktree_root)
    root = active(tree) if explicit and chat and corporate(tree) else None
    return (_review_path(chat), root) if root else (None, None)


def register_review(ctx, patch: str, record: dict, select: bool) -> bool:
    """Only advertise a comparison once its registration and selection agree."""
    from . import mergecheck

    path, root = _review_location(ctx, select or bool(record.get("base_sha")))
    if not path:
        return mergecheck.note_the_diff(ctx, patch, record=record)
    if not select and mergecheck._registered(ctx, patch, "", record):
        return True
    try:
        with store.file_lock(_receipt(path).with_suffix(".lock")):
            return _register_selection(ctx, patch, record, path, root, select)
    except OSError as exc:
        # If the receipt store itself failed, retire the choice in the other store.
        try:
            store.write_json(path, {})
        except OSError as storage_error:
            raise ReviewUnavailable from storage_error
        raise ReviewUnavailable from exc
    except store.LockTimeout as exc:
        raise ReviewUnavailable from exc


def _register_selection(ctx, patch: str, record: dict, path: Path, root: Path, select: bool) -> bool:
    from . import mergecheck

    current = store.read_json(path)
    if not select and (not isinstance(current, dict) or current.get("tree") != str(ctx.worktree_root)):
        return mergecheck.note_the_diff(ctx, patch, record=record)
    # Retire the earlier selection even for an unavailable base or a read-only directory.
    receipt = _receipt(path)
    store.write_json(receipt, None)
    store.write_json(path, {})
    if not patch or not mergecheck.note_the_diff(ctx, patch, record=record):
        return False
    if not mergecheck._registered(ctx, patch, "", record):
        return False
    selection = {"tree": str(ctx.worktree_root), "common": str(ctx.common_dir), "patch": patch,
                 "workspace": str(root), "comparison": mergecheck._comparison(ctx, record),
                 "id": uuid.uuid4().hex}
    store.write_json(path, selection)
    if store.read_json(path) != selection:
        raise ReviewUnavailable
    store.write_json(receipt, selection["id"])
    if store.read_json(receipt) != selection["id"]:
        raise ReviewUnavailable
    return True


def review_context(event: hookio.HookEvent):
    """Pin each Codex reviewer to its own start, even across simultaneous clones."""
    cwd = event.cwd or os.getcwd()
    chat = str(event.raw.get("session_id") or "")
    if not (hookio.codex() and event.agent_type == "independent-reviewer" and chat and event.agent_id):
        return hookio.repo(cwd), None
    return _pinned_review(cwd, chat, event.agent_id, event.event_name == "SubagentStop")


def _pinned_review(cwd: str, chat: str, agent: str, ending: bool):
    pin = _review_path(chat + "\0" + agent)
    path = pin if ending else _review_path(chat)
    selection = store.read_json(path)
    if not ending and not _follows_selection(cwd, path, selection):
        return hookio.repo(cwd), None
    if ending and selection is None and not hostos.is_file(path):
        return hookio.repo(cwd), None
    try:
        ctx = _selected_checkout(selection)
        if ending:
            hostos.unlink(pin)
        else:
            store.write_json(pin, selection)
            if store.read_json(pin) != selection:
                raise ReviewUnavailable
        return ctx, selection
    except (OSError, ValueError, hookio.NotApplicable) as exc:
        raise ReviewUnavailable from exc


def _follows_selection(cwd: str, path: Path, selection) -> bool:
    # Only a start inside the selected workspace follows its explicit choice.
    # A stop belongs to the original reviewer even if the chat has moved.
    if selection is None and not any(hostos.is_file(p) for p in (path, _receipt(path))):
        return False
    root = active(cwd)
    if not root or not corporate(cwd):
        return False
    if not isinstance(selection, dict):
        raise ReviewUnavailable
    if selection.get("workspace") not in (None, str(root)):
        return False
    if not selection.get("id") or store.read_json(_receipt(path)) != selection["id"]:
        raise ReviewUnavailable
    return True


def _selected_checkout(selection):
    if not isinstance(selection, dict) or not isinstance(selection.get("tree"), str):
        raise ReviewUnavailable
    tree = selection["tree"]
    root = active(tree)
    if not root or str(root) != selection.get("workspace") or not corporate(tree):
        raise ReviewUnavailable
    ctx = hookio.repo(tree)
    if str(ctx.worktree_root) != tree or str(ctx.common_dir) != selection.get("common"):
        raise ReviewUnavailable
    return ctx


def status(cwd: str) -> str:
    root = find(cwd)
    if root is None:
        if corporate(cwd):
            return "corp: clone only, +commit and +publish require active hooks. No outer rules linked.\n"
        return ""
    if not active(cwd):
        return f"Codex workspace: {root}\npublication: INACTIVE (project disabled)\n"
    if corporate(cwd):
        return (f"corp workspace: {root}\nrules: {rules(root) or 'UNAVAILABLE'}\n"
                "commit: +commit, publication: +publish per action (requires active hooks)\n")
    return (f"Codex workspace: {root}\nrules: {rules(root) or 'UNAVAILABLE'}\n"
            "publication: +publish per action (requires active Codex hooks)\n")


def context(cwd: str) -> tuple[str, str]:
    """Only constant instructions may go before the data fence."""
    if not hookio.codex() and not corporate(cwd):
        return "", ""
    try:
        root = active(cwd)
        if root is None:
            return "", ""
        path = rules(root)
    except (OSError, ValueError):
        path = None
    if not path:
        return "\nWorkspace instructions unavailable. Stop affected work until verified.\n", ""
    lead = ("\nRead the workspace rules file identified below in full before work, including on "
            "resume and after compaction. Check the target project's own instructions too. "
            "If unavailable or conflicting, stop affected work. Rules grant no permissions. "
            "Before ANY colleague-visible action (shared files, pushes, reviews, messages, jobs, "
            "deployment), show the exact target, content, checks and consequences. Obtain explicit "
            "one-action approval from the user. Use +publish with the hook's code when prompted. "
            "For unguarded tools require the user's separate +publish for the specific preview. "
            "Never delegate publication or bypass a refusal.\n")
    if corporate(cwd):
        lead = ("Read the complete workspace rules at the path below and linked instructions before work, "
                "also on resume or compaction. Check project rules too. Stop affected work on gaps or conflicts.\n")
    return lead, "Workspace rules file (JSON path) " + json.dumps(str(path), ensure_ascii=False) + "\n"
