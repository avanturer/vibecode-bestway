"""Confirm visible workspace actions and non-routine corporate history changes."""

from __future__ import annotations

import copy
import getopt
import hashlib
import json
import os
import re
import secrets
import time
from pathlib import Path

from . import config, founder, gitctx, gitpolicy, hookio, hostos, shellcmd, store, workspace

_TTL = 600
_READS = {"view", "list", "diff", "status", "checks", "show", "get", "describe", "logs", "ls"}
_REMOTE = {"gh", "glab", "kubectl", "helm", "docker", "aws", "gcloud", "az", "gsutil",
           "jira", "slack", "huggingface-cli", "hf", "wandb", "mlflow", "dvc"}
_SEND = {"ssh", "scp", "sftp", "rsync", "sbatch", "srun", "qsub", "sendmail", "mail",
         "vbw-ship", "twine", "curl", "wget", "http", "httpie", "grpcurl", "rclone"}
_PUBLIC = re.compile(
    r"(github_|gitlab_|slack_|gmail_|jira_)?((add|create|update|edit|delete|send|post|publish"
    r"|submit|merge|approve|close|reopen|assign|invite|upload|share|deploy|trigger|start|run|reply|comment|request|resolve"
    r"|cancel|rerun|enable|disable|push|set|remove|mark|lock|unlock|label|dismiss|convert|unresolve|forward|schedule"
    r"|archive|react|write)_.*|chat_post.*|.*_write)"
)


def _path(event: hookio.HookEvent) -> Path:
    host = "codex" if hookio.codex() else "claude"
    key = hashlib.sha256(f"{host}:{event.harness_id}".encode()).hexdigest()
    return workspace.registry().parent / "publish" / f"{key}.json"


def _fresh(record) -> bool:
    return (isinstance(record, dict) and isinstance(record.get("at"), int)
            and 0 <= time.time() - record["at"] < _TTL)


def reminder(event: hookio.HookEvent) -> str:
    """A restart hint only. The gate checks the live binding under lock before use."""
    if not event.harness_id or event.agent_id:
        return ""
    record = store.read_json(_path(event))
    if not _fresh(record):
        if event.raw.get("source") in ("resume", "compact"):
            return "No live coded approval verified. Check prior effects before asking.\n"
        return ""
    if record.get("approved") is True:
        return "Recheck the original action and live outcome before use. This hint grants nothing.\n"
    if record.get("code"):
        return "Awaiting a reply in this chat. Recover the exact preview before asking again.\n"
    return ""


def capture(event: hookio.HookEvent) -> None:
    """Only a standalone user reply can arm the pending action. Another turn cancels it."""
    if event.agent_id or not event.harness_id:
        return
    path = _path(event)
    if not hostos.is_file(path):
        return
    with store.file_lock(path.with_suffix(".lock")):
        record = store.read_json(path)
        prompt = event.prompt.strip()
        if (_fresh(record) and record.get("code") and prompt == founder.founders_word(prompt).strip()
                and prompt == record.get("word", "+publish") + " " + record["code"]):
            del record["code"]
            record["approved"] = True
            store.write_json(path, record)
        else:
            hostos.unlink(path)


def _reuse(path: Path, record: dict[str, object], event: hookio.HookEvent, corporate: bool) -> str | None:
    if record.get("approved") is True:
        if event.event_name == "ApprovalPreview":
            hookio.deny_tool("This exact action is already approved. Preview spent no approval.")
        hostos.unlink(path)
        return ""
    code = record.get("code")
    if corporate and isinstance(code, str) and code:
        if event.event_name == "ApprovalPreview" and not record.get("preview"):
            store.write_json(path, {**record, "preview": True})
        return code
    return None


def _other_request(record: dict[str, object], preview: bool) -> None:
    # A speculative preview must not cancel an unused answer. A real attempt
    # with a different fingerprint still invalidates it and needs a new review.
    if preview or (record.get("preview") and record.get("code")):
        hookio.deny_tool("This chat has a live preview for another action. No new code issued. "
                         "Check the original request and outcome. Never execute it to free the slot.")


def _claim(event: hookio.HookEvent, action: str, word: str, *, corporate: bool) -> tuple[str, bool]:
    """Return the challenge and whether it replaced a live grant for a different action."""
    path = _path(event)
    with store.file_lock(path.with_suffix(".lock")):
        record = store.read_json(path)
        fresh = _fresh(record)
        preview = corporate and event.event_name == "ApprovalPreview"
        if fresh and record.get("action") == action:
            reply = _reuse(path, record, event, corporate)
            if reply is not None:
                return reply, False
        elif corporate and fresh:
            _other_request(record, preview)
        code = secrets.token_hex(6)
        issued = {"at": int(time.time()), "word": word, "code": code, "action": action}
        if preview:
            issued["preview"] = True
        store.write_json(path, issued)
        return code, fresh and record.get("approved") is True


def _remote(program: str, args: list[str]) -> bool:
    if program == "glab":
        return _glab_action(args) not in _READS
    if program == "gh":
        return len(args) < 2 or args[0] == "api" or args[1] not in _READS
    if program == "docker":
        return bool({"push", "login", "--push", "deploy", "publish"} & set(args))
    if program in _REMOTE:
        return not args or args[0] not in _READS
    if program in ("npm", "pnpm", "yarn", "uv", "cargo", "poetry", "make", "gmake", "just"):
        return bool({"publish", "deploy", "release", "push", "ship"} & set(args))
    return program in _SEND


# Options which consume a separate word before the command in `uv run --help`.
_UV_VALUES = frozenset("""
    --extra --no-extra --group --no-group --only-group --no-editable-package --env-file
    -w --with --with-editable --with-requirements --package --python-platform --index
    --default-index -i --index-url --extra-index-url -f --find-links --index-strategy
    --keyring-provider -P --upgrade-package --upgrade-group --resolution --prerelease
    --prerelease-package --fork-strategy --exclude-newer --exclude-newer-package
    --no-sources-package --reinstall-package --link-mode -C --config-setting
    --config-settings-package --no-build-isolation-package --no-build-package
    --no-binary-package --cache-dir --refresh-package -p --python --color
    --allow-insecure-host --directory --project --config-file
""".split())
_UV_TOOL_VALUES = _UV_VALUES | {
    "--from", "-c", "--constraints", "-b", "--build-constraints", "--overrides", "--torch-backend",
}
_PACKAGE_VALUES = frozenset("""
    --cache --prefix --registry --userconfig --globalconfig --package -p --workspace -w
    --loglevel --logs-dir --logs-max --tag --scope --access --auth-type --cache-min --cache-max
    --proxy --https-proxy --cafile --cert --key --fetch-retries --fetch-timeout --script-shell
    --location --before --os --cpu --libc --include --omit --node-options --otp --call -c
""".split())
_RUNNER_VALUES = {"-C", "--cwd", "--directory", "--project", "--package", "-p", "--prefix"}
_RUNNERS = {"uv": _UV_VALUES, "uvx": _UV_TOOL_VALUES,
            "pnpx": _PACKAGE_VALUES, "bunx": _PACKAGE_VALUES}


# npx-cli stops at the first positional word. Unknown npm options take a value
# unless another option follows. Keep Boolean settings and their aliases together.
_NPX_SWITCHES = frozenset("""
    all allow-same-version audit bin-links browser bypass-2fa color commit-hooks
    dangerously-allow-all-scripts description dev diff-ignore-all-space diff-name-only diff-no-prefix
    diff-text dry-run engine-strict expect-results force foreground-scripts format-package-lock fund
    git-tag-version global global-style if-present ignore-scripts include-staged include-workspace-root
    include-attestations init-private install-links json legacy-bundling legacy-peer-deps link long
    offline omit-lockfile-registry-resolved optional package-lock package-lock-only parseable
    allow-scripts-pending allow-scripts-pin prefer-dedupe prefer-offline prefer-online production
    progress provenance read-only rebuild-bundle save save-bundle save-dev save-exact save-optional
    save-peer save-prod packages-all shrinkwrap sign-git-commit sign-git-tag strict-peer-deps
    strict-allow-scripts strict-ssl timing unicode update-notifier usage version versions workspaces
    workspaces-update yes always-spawn ignore-existing shell-auto-fallback no-install quiet q v help h
    d dd ddd s silent verbose desc local no porcelain readonly iwr ws a f g l S B D E O P ? H y
""".split())
_NPX_REQUIRED = {"package", "p", "cache", "userconfig", "call", "c", "shell", "npm", "node-arg", "n"}


def _npx_key(key: str) -> str:
    """npm expands a group only if every letter is a shorthand. The last can take a value."""
    if key in _NPX_SWITCHES or key in _NPX_REQUIRED or key == "ca":
        return {"no": "no-yes", "local": "no-global"}.get(key, key)
    if re.fullmatch(r"[dqsnacfgLlmpCSBDEOP?Hhvwy]{2,}", key):
        # Inside a group p and n expand to parseable and no-yes, unlike standalone npx options.
        return {"p": "parseable", "n": "no-yes"}.get(key[-1], key[-1])
    return key


# Extra literal values in npm's Boolean union types. Browser also accepts a string.
_NPX_LITERALS = {
    "color": {"always"}, "expect-results": {"null"}, "optional": {"null"},
    "production": {"null"}, "workspaces": {"null"}, "yes": {"null"},
}


def _npx_literal(raw: str, key: str, word: str) -> bool:
    """Only groups and negated settings reach npm with a separate Boolean value."""
    if raw == key and not raw.startswith("no-"):
        return False
    if key in {"q", "s", "d", "no-install"}:
        return False
    name = "yes" if key == "y" else key.removeprefix("no-")
    if name == "browser":
        # npm's string union excludes short options. Even "--" can be the string itself.
        return bool(word) and not re.match(r"^-[^-]", word)
    return word in {"true", "false"} or word in _NPX_LITERALS.get(name, ())


def _npx_option(argv: list[str], i: int) -> tuple[str, str, int]:
    raw, sep, value = argv[i].lstrip("-").partition("=")
    key = _npx_key(raw)
    i += 1
    if sep or i == len(argv):
        return key, value, i
    if key.removeprefix("no-") in _NPX_SWITCHES or key == "no-install":
        return key, "", i + int(_npx_literal(raw, key, argv[i]))
    if key in _NPX_REQUIRED or not argv[i].startswith("-"):
        return key, argv[i], i + 1
    return key, "", i


def _npx(argv: list[str]) -> tuple[list[str], list[str]]:
    """--call runs a shell script instead of a positional executable."""
    scripts = []
    i = 1
    while i < len(argv):
        if argv[i] == "--" or not argv[i].startswith("-"):
            return (argv if scripts else argv[i + (argv[i] == "--"):]), scripts
        key, value, i = _npx_option(argv, i)
        if key in ("call", "c") and value:
            scripts.append(value)
    return argv, scripts


def _takes_value(word: str, valued: set | frozenset) -> bool:
    """A short option consumes the remainder of its group before taking a separate word."""
    if not word.startswith("-") or word.startswith("--"):
        return word in valued
    for i, letter in enumerate(word[1:], 1):
        if "-" + letter in valued:
            return i == len(word) - 1
    return False


def _launched(argv: list[str]) -> list[str]:
    """The first positional command after the runner's options, regardless of its name."""
    name = shellcmd.program_name(argv[0])
    ready = name in ("pnpx", "bunx", "uvx")
    valued = _RUNNERS.get(name, _RUNNER_VALUES)
    words = iter(enumerate(argv[1:], 1))
    for index, word in words:
        if _takes_value(word, valued):
            next(words, None)
        elif word == "--" and ready:
            return argv[index + 1:]
        elif not word.startswith("-"):
            if ready:
                return argv[index:]
            if word == "tool" and name == "uv":
                valued = _UV_TOOL_VALUES
            elif word == "run":
                ready = True
            else:
                break
    return argv


def _program(argv: list[str]) -> list[str]:
    """Identify the executable behind a launcher, including the plugin's own CLIs."""
    name = shellcmd.program_name(argv[0])
    if name == "npx":
        return _npx(argv)[0]
    if name in {"uv", "uvx", "poetry", "pipenv", "pdm", "hatch", "rye", "pnpx", "bunx"}:
        return _launched(argv)
    if name.startswith("python"):
        for i, word in enumerate(argv[1:], 1):
            if not word.startswith("-"):
                return argv[i:] if shellcmd.program_name(word) in ("vbw-ship", "vbw-report") else argv
    return argv


def _local_read(argv: list[str]) -> bool:
    """Plain loopback reads only. Redirects, uploads and extra URLs still need approval."""
    if len(argv) < 2 or shellcmd.program_name(argv[0]) != "curl":
        return False
    if not all(re.fullmatch(r"-[fsSIi]+|--silent|--show-error|--fail|--head", arg) for arg in argv[1:-1]):
        return False
    return bool(re.fullmatch(r"https?://(?:localhost|127\.0\.0\.1|\[::1\])(?::\d+)?(?:/[^\s]*)?", argv[-1]))


# Only recognise preparation when every option is a known switch without a value.
# In particular, what follows -m can look exactly like a switch.
_PREPARE = {
    "merge": ({"--squash", "--no-commit", "--ff-only"}, {"--no-ff", "--no-edit"}),
    # pull.rebase can replay commits even with --no-commit.
    "pull": ({"--ff-only"}, set()),
    "cherry-pick": ({"-n", "--no-commit"}, {"-x", "--no-edit"}),
    "revert": ({"-n", "--no-commit"}, {"--no-edit"}),
}


def _history(argv: list[str]) -> bool:
    _, verb, args = gitpolicy.split_git(argv)
    if verb == "commit":
        return _commit_mode(args) != "preview"
    if verb not in _PREPARE:
        return verb in ("rebase", "am", "commit-tree") and args not in (["--abort"], ["--quit"])
    if args in (["--abort"], ["--quit"]):
        return False
    flags = {arg for arg in args if arg.startswith("-")}
    prepare, modifiers = _PREPARE[verb]
    if "--no-ff" in flags:
        flags.discard("--ff-only")
    return not (flags & prepare and flags <= prepare | modifiers | {"--quiet", "-q"})


def _visible(argv: list[str]) -> bool:
    if gitpolicy.split_git(argv)[1] in ("push", "send-email", "send-pack", "request-pull"):
        return True
    program = shellcmd.program_name(argv[0])
    if program in ("vbw-report", "vbw-report.cmd"):
        return "send" in argv[1:]
    if program in ("vbw-ship", "vbw-ship.cmd"):
        return "--pr" in argv or "--p" in argv
    return _remote(program, argv[1:])


def _needs_guard(argv: list[str], bases: set[Path], promotes) -> bool:
    if _visible(argv) or _history(argv) or promotes(argv):
        return True
    # HTTPie ships both http and https. Keep the extra alias scoped to corp.
    return (shellcmd.program_name(argv[0]) == "https" or _chat_command(argv)) and any(
        workspace.corporate(str(p)) for p in bases)


def _commands(line: str):
    lines = {line}
    for _ in range(shellcmd.MAX_DEPTH + 1):
        if not lines:
            return
        for item in lines:
            yield from shellcmd.commands_in_any_shape(item)
        lines = {inner for item in lines for inner in shellcmd.lines_inside(item)}


def binding(line: str) -> bool:
    if "--workspace" not in line:
        return False
    return any("profile" in argv and any(w.split("=")[0] == "--workspace" for w in argv)
               for argv in _commands(line))


_DIRECTORY_FLAGS = {
    "env": ("-C", "--chdir"), "sudo": ("-D", "--chdir"),
    "make": ("-C", "--directory"), "gmake": ("-C", "--directory"),
    "npm": ("--prefix",), "pnpm": ("-C", "--dir"), "yarn": ("--cwd",),
    "uv": ("--directory",), "uvx": ("--directory",), "cargo": ("-C",), "just": ("-d", "--working-directory"),
    "poetry": ("-C", "--directory"),
}


def _option_dirs(name: str, words: list[str]):
    """Only flags consumed by this program move it. Stop at forwarded arguments."""
    flags = _DIRECTORY_FLAGS.get(name, ())
    args = iter(words)
    for word in args:
        if word == "--":
            break
        if name in ("make", "gmake"):
            word = re.sub(r"^-[a-zA-Z]*?C", "-C", word)
        key, sep, value = word.partition("=")
        if key in flags:
            yield value if sep else next(args, "")
        elif len(word) > 2 and word[:2] in flags:
            yield word[2:]


def _wrapper_dirs(wrappers: list[list[str]]) -> list[str]:
    return [folder for wrapper in wrappers for folder in _directories(wrapper)]


def _normal(part: shellcmd.Command) -> shellcmd.Command:
    """Give child shells and direct executables the same words, preserving the cached parse."""
    start = 0
    for word in part.words:
        if word.quoted or word.value not in shellcmd._OPENING_WORDS:
            break
        start += 1
    if not start:
        return part
    normalized = copy.copy(part)
    normalized.words = part.words[start:]
    return normalized


def _invocation(part: shellcmd.Command) -> tuple[list[str], list[str]]:
    wrappers: list[list[str]] = []
    run = part.argv()
    for _ in range(shellcmd.MOST_WRAPPERS):
        argv = shellcmd.unwrapped(run, wrappers=wrappers)
        run = _program(argv) if argv else []
        if len(run) == len(argv):
            break
        wrappers.append(argv[:len(argv) - len(run)])
    if run and shellcmd.program_name(run[0]) in ("git-push", "git-send-pack"):
        run = ["git", shellcmd.program_name(run[0])[4:], *run[1:]]
    return run, _wrapper_dirs(wrappers)


def _child_lines(read: shellcmd.Line, index: int, argv: list[str], here: set[Path], bases: set[Path]):
    """Substitutions run in the parent. A script handed to a runner runs in the child."""
    part = read.commands[index]
    children = [(inner, here) for inner in part.nested()]
    if argv and shellcmd.program_name(argv[0]) == "npx":
        children.extend((script, bases) for script in _npx(argv)[1])
    if argv and len(argv) < len(part.words):
        child = copy.copy(part)
        child.words = part.words[-len(argv):]
        read.commands[index] = child
    nested = set(part.nested())
    children.extend((inner, bases) for inner in shellcmd.lines_run_by(read, index) if inner not in nested)
    return children


def _directories(argv: list[str]) -> list[str]:
    name = shellcmd.program_name(argv[0])
    if name == "git":
        return gitpolicy.split_git(argv)[0]
    folders = list(_option_dirs(name, argv[1:]))
    return folders[-1:] if name == "npm" else folders


def _moved(bases: set[Path], folders: list[str]) -> set[Path]:
    if not folders:
        return bases
    return {hostos.resolve(base.joinpath(*folders)) for base in bases}


def _after_cd(here: set[Path], argv: list[str], definite: bool) -> set[Path]:
    named = shellcmd.cd_operands(argv)
    if len(named) != 1:
        return here
    moved = _moved(here, [str(Path(named[0]).expanduser())])
    if definite:
        return moved
    # In a group or conditional the parent may still stand in the earlier directory.
    return here | {p for p in moved if hostos.is_dir(p)}


def _location(read: shellcmd.Line, index: int, locations: dict, skipped: dict) -> set[Path]:
    """After an AND list, a skipped or failed cd leaves the original directory possible."""
    scope = read.commands[index].scope
    parent = scope
    while parent not in locations:
        parent = read.parents[parent]
    if index and read.commands[index - 1].joint != "&&":
        locations[parent] = locations[parent] | skipped.pop(parent, set())
    return locations.setdefault(scope, locations[parent])


def _steps(line: str, initial: set[Path], places: set[Path]):
    """Give each subshell its own directory, and substitutions the directory before env runs."""
    read = copy.copy(shellcmd.parse(line))
    read.commands = [_normal(part) for part in read.commands]
    locations = {0: initial}
    skipped: dict[int, set[Path]] = {}
    for i, part in enumerate(read.commands):
        here = _location(read, i, locations, skipped)
        places.update(here)
        argv, folders = _invocation(part)
        bases = _moved(here, folders)
        yield argv, bases, _child_lines(read, i, argv, here, bases)
        if argv[:1] in (["cd"], ["pushd"]):
            certain = part.joint == "&&" and (not i or read.commands[i - 1].joint != "||")
            skipped.setdefault(part.scope, set()).update(here)
            locations[part.scope] = _after_cd(here, argv, certain)


def _targets(line: str, cwd: Path, promotes, places: set[Path]):
    """A child's commands start at its call site and cannot move the parent."""
    pending = [(line, {cwd})]
    for _ in range(shellcmd.MAX_DEPTH + 1):
        if not pending:
            break
        level, pending = pending, []
        for script, initial in level:
            for argv, bases, children in _steps(script, initial, places):
                pending.extend(children)
                places.update(bases)
                if argv and _needs_guard(argv, bases, promotes):
                    targets = _moved(bases, _directories(argv))
                    places.update(targets)
                    # Multiple possible locations only arise on indirect lines, refused before consent.
                    yield argv, next(iter(targets))


def _action(event: hookio.HookEvent, root: Path, target: Path, word: str, *, corporate: bool) -> str:
    # A macOS preview uses getcwd(), while the client may use /var or /tmp for the same directory.
    cwd = event.cwd
    if corporate and cwd:
        cwd = str(hostos.system_path(Path(cwd)))
        target = hostos.system_path(target)
    # Hash Git state too: the same spelling can publish a different branch, commit or remote.
    parts = [word, str(root), cwd, str(target), event.tool_name, event.tool_input]
    if word == "+commit":
        parts.append(gitctx._run(["write-tree"], target))
    if hookio.common_dir_of(str(target)):
        ctx = gitctx.resolve(target)
        parts.extend((ctx.repo_key, ctx.branch, ctx.head, gitctx._run(["show-ref"], target, check=False),
                      gitctx._run(["remote", "-v"], target)))
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()


_CORP_WRITE = re.compile(
    r"(?:pipes_(?:create_pipeline(?:_version)?_from_dsl|trigger_pipeline(?:_version)?)|"
    r"confluence_(?:add|copy|create|move|reply|update|upload|delete|remove)_.+|"
    r"jira_(?:link_to_epic|move_issues_to_backlog)|play_job|retry_job|respond_to_event)"
)
_ISSUE_WRITE = re.compile(
    r"(?:[a-z0-9]+_)?(?:create|update|edit|delete|assign|move|transition|link|unlink|close|reopen)"
    r"_(?:issues?|tickets?)(?:_status)?", re.I
)


def _external(event: hookio.HookEvent, promotes, places: set[Path]) -> list[tuple[list[str], Path]]:
    cwd = Path(event.cwd)
    if event.tool_name != "Bash":
        name = event.tool_name.rsplit("__", 1)[-1]
        if "__" in event.tool_name and _PUBLIC.fullmatch(name):
            return [([], cwd)]
        if ("__" in event.tool_name and (_ISSUE_WRITE.fullmatch(name) or _CORP_WRITE.fullmatch(name))
                and workspace.corporate(event.cwd)):
            return [([], cwd)]
        if _service_write(event.tool_name, _NOTEBOOK, _NOTEBOOK_READ) and workspace.corporate(event.cwd):
            return [([], cwd)]
        return []
    line = str(event.tool_input.get("command", ""))
    return list(_targets(line, cwd, promotes, places))


def _direct(line: str) -> bool:
    read = shellcmd.parse(line)
    if not read.modelled or shellcmd.lines_inside(line) or any(_normal(c) is not c for c in read.commands):
        return False
    if any(_indirect(part) for part in read.commands):
        return False
    return all(_plain_cd(part) for part in read.commands[:-1])


def _indirect(part: shellcmd.Command) -> bool:
    argv, folders = _invocation(part)
    return bool(folders or argv and shellcmd.program_name(argv[0]) in shellcmd._SCRIPT_RUNNERS | {"npx"})


def _plain_cd(part: shellcmd.Command) -> bool:
    words = part.argv()
    return (part.joint == "&&" and words[:-1] in (["cd"], ["cd", "--"])
            and bool(shellcmd.cd_operands(words))
            and not part.redirections and not any(w.expands for w in part.words))


def _check_shell(event: hookio.HookEvent, argv: list[str], target: Path) -> None:
    line = str(event.tool_input.get("command", ""))
    program = shellcmd.program_name(argv[0])
    if program in ("vbw-report", "vbw-report.cmd"):
        hookio.deny_tool("Defect reporting is off in a linked workspace.")
    if program == "ssh":
        hookio.deny_tool("SSH runs remote commands. This gate cannot approve that shell. "
                         "Do not repeat the command or request a publication code.")
    if not _direct(line):
        hookio.deny_tool("Run publication as a separate direct command after all local changes.")
    if program in ("vbw-ship", "vbw-ship.cmd"):
        hookio.deny_tool("Request a separate push and pull request. Never bundle both.")
    _, verb, args = gitpolicy.split_git(argv)
    if verb == "push" and hookio.common_dir_of(str(target)):
        ctx = gitctx.resolve(target)
        if gitpolicy.pushes_the_trunk(ctx, target, args):
            hookio.deny_tool("Direct push to the trunk is blocked. Use a reviewed branch.")
    if workspace.corporate(str(target)):
        if verb == "send-pack":
            hookio.deny_tool("Use git push origin HEAD in the reviewed checkout.")
        _check_review(target, argv, line)


def _check_review(target: Path, argv: list[str], line: str) -> None:
    from . import mergecheck

    _, verb, args = gitpolicy.split_git(argv)
    create = _creating_mr(argv)
    if verb != "push" and not create:
        return
    if shellcmd.parse(line).commands[-1].argv() != argv:
        hookio.deny_tool("Run the reviewed command directly, without wrappers or environment overrides.")
    if not hookio.common_dir_of(str(target)):
        hookio.deny_tool("Run publication inside the reviewed checkout.")
    ctx = gitctx.resolve(target)
    record = mergecheck._record_here(ctx)
    if not record.get("base_sha"):
        hookio.deny_tool(record.get("error") or "Select the review target with vbw diff-id --base BRANCH.")
    patch, reason = mergecheck.patch_result(ctx, record, ctx.head)
    problem = reason or mergecheck.review_problem(ctx, record, patch)
    if problem:
        hookio.deny_tool(problem)
    if create:
        _check_mr(ctx, argv, record["base"])
    else:
        _check_push_source(ctx, argv, args)


def _check_push_source(ctx, argv: list[str], args: list[str]) -> None:
    prefix = argv[1:-(len(args) + 1)]
    if prefix and not (len(prefix) == 2 and prefix[0] == "-C"):
        hookio.deny_tool("Run git push directly in the reviewed checkout without config overrides.")
    if gitctx._run(["config", "--get-all", "push.pushOption"], ctx.worktree_root, check=False):
        hookio.deny_tool("Git push.pushOption can publish an MR implicitly. Resolve it before pushing.")
    if "--no-follow-tags" not in args and gitctx._run(
            ["config", "--bool", "--get", "push.followTags"], ctx.worktree_root, check=False) == "true":
        hookio.deny_tool("push.followTags may publish tags too. Use git push --no-follow-tags origin HEAD.")
    # A branch name can be redirected by remote.origin.push.
    words = [arg for arg in args if arg not in ("-u", "--set-upstream", "--no-follow-tags")]
    if words != ["origin", "HEAD"]:
        hookio.deny_tool("Push only the reviewed HEAD with git push origin HEAD.")


def _creating_mr(argv: list[str]) -> bool:
    if shellcmd.program_name(argv[0]) != "glab":
        return False
    action = _glab_action(argv[1:])
    if action == "api" and _mr_api_write(argv):
        hookio.deny_tool("Use glab mr view or list to read requests and glab mr create for publication.")
    if action == "mr update":
        _mr_options(argv[4:] if argv[3:4] and argv[3].isdecimal() else argv[3:], update=True)
    return action == "mr create"


def _mr_api_write(argv: list[str]) -> bool:
    # Parse flags once, including joined short options, before inspecting the endpoint.
    try:
        options, positional = getopt.gnu_getopt(argv[1:], "iX:f:F:H:R:", [
            "include", "paginate", "silent", "method=", "field=", "raw-field=", "input=",
            "header=", "hostname=", "repo=", "jq=", "output=", "verbose",
        ])
    except getopt.GetoptError:
        return True
    if len(positional) != 2 or positional[0] != "api":
        return True
    methods = [value.lstrip("=").upper() for flag, value in options if flag in ("-X", "--method")]
    fields = [value for flag, value in options if flag in ("-f", "-F", "--field", "--raw-field", "--input")]
    if methods in (["GET"], ["HEAD"]) or not (methods or fields):
        return False
    return _targets_mr(positional[1], fields)


def _targets_mr(endpoint: str, fields: list[str]) -> bool:
    path, _, query = endpoint.partition("?")
    # Variable IDs are unambiguous in a notes route. An unresolved resource is not.
    notes = re.fullmatch(r"/?projects/[^/]+/(?:issues|merge_requests)/[^/]+/notes(?:/[^/]+)?/?", path)
    if "$" in path and not notes:
        return True
    if re.search(r"/merge_requests(?:/[^/]+)?/?$", path):
        return True
    return any(item.partition("=")[0] == "target_branch" for item in fields + query.split("&"))


def _check_mr(ctx, argv: list[str], base: str) -> None:
    if argv[1:3] not in (["mr", "create"], ["merge-request", "create"]):
        hookio.deny_tool("Create the MR inside the reviewed checkout without project overrides.")
    branches = _mr_options(argv[3:])
    if branches.get("target") != base or branches.get("source", ctx.branch) != ctx.branch:
        hookio.deny_tool(f"Use the reviewed MR source {ctx.branch} and --target-branch {base}.")
    ref = f"refs/remotes/origin/{ctx.branch}"
    if gitctx._run(["rev-parse", "--verify", ref], ctx.worktree_root, check=False) != ctx.head:
        hookio.deny_tool(f"Fetch and verify origin/{ctx.branch} matches the reviewed HEAD before creating the MR.")


_MR_BRANCHES = {"-s": "source", "--source-branch": "source", "-b": "target", "--target-branch": "target"}
_MR_VALUES = {"-t", "--title", "-d", "--description", "-l", "--label", "-a", "--assignee",
              "-r", "--reviewer", "-m", "--milestone"}


def _mr_options(args: list[str], *, update: bool = False) -> dict:
    """Read each option with its value. Unknown options may publish another branch."""
    branches = {}
    words = iter(args)
    for word in words:
        if word in ("-y", "--yes", "--draft", "--ready", "--squash", "--remove-source-branch"):
            continue
        flag, sep, value = word.partition("=")
        field = _MR_BRANCHES.get(flag)
        if field and not update and field not in branches:
            branches[field] = value if sep else next(words, "")
        elif flag in _MR_VALUES:
            if not sep:
                next(words, None)
        else:
            hookio.deny_tool("Use separate MR flags and explicit text. Changing the target needs a new review.")
    return branches


_STAGED = {"--amend", "--signoff", "-s", "-S", "--gpg-sign", "-q", "--quiet"}
_PREVIEW = _STAGED | {"--", "-a", "--all", "--short", "--long", "--porcelain", "--branch", "-z"}


def _commit_mode(args: list[str]) -> str:
    """Read message values before interpreting switches. Only previews may include paths."""
    words = iter(args)
    flags = set()
    preview = message = False
    for word in words:
        if word in ("-m", "--message"):
            message = bool(next(words, ""))
        elif word.startswith(("--message=", "-m")):
            message = True
        elif word in ("--dry-run", "--no-dry-run"):
            preview = word == "--dry-run"
        else:
            flags.add(word)
            if word == "--":
                break
    if preview and flags <= _PREVIEW:
        return "preview"
    return "staged" if message and flags <= _STAGED else "unsupported"


def _check(event: hookio.HookEvent, commands: list, roots: set[Path], linked: bool) -> None:
    if event.agent_id or event.agent_type in ("implementer", "planner", "independent-reviewer") or not event.harness_id:
        hookio.deny_tool("Only the main chat can request workspace publication.")
    if len(commands) != 1:
        hookio.deny_tool("Request one colleague-visible action at a time.")
    if len(roots) != 1:
        hookio.deny_tool("Work in one workspace at a time. Open the target folder first.")
    if linked and not workspace.rules(next(iter(roots))):
        hookio.deny_tool("Workspace instructions unavailable. Restore them before publication.")
    if event.tool_name == "Bash":
        _check_shell(event, *commands[0])
    _check_merge(event, commands[0][0])


def _check_merge(event: hookio.HookEvent, argv: list[str]) -> None:
    if event.tool_name.endswith(("__update_merge_request", "__gitlab_update_merge_request")):
        if {"target_branch", "targetBranch"} & event.tool_input.keys() and workspace.corporate(event.cwd):
            hookio.deny_tool("Changing the MR target needs a new review.")
    if event.tool_name.endswith(("__create_merge_request", "__gitlab_create_merge_request")) and workspace.corporate(event.cwd):
        hookio.deny_tool("Use glab mr create in the reviewed checkout to verify the source and target.")
    if _gitlab_merge(event.tool_name, argv) and _explicit_project(event, argv):
        hookio.deny_tool("Use glab mr merge with a local MR number inside the target checkout, "
                         "without an external project or host override.")
    if event.tool_name.endswith(("github_merge_pull_request", "github_enable_auto_merge")):
        hookio.deny_tool("Use gh pr merge inside the intended checkout for the merge checks.")


def _scopes(places: set[Path]) -> tuple[set[Path], bool, bool]:
    roots = set()
    linked = corporate = False
    for place in places:
        here = str(place)
        corp = workspace.corporate(here)
        root = workspace.active(here) if corp or hookio.codex() else None
        if root:
            linked = True
        elif corp and hookio.common_dir_of(here):
            ctx = gitctx.resolve(place)
            if not config.enforcing(ctx)[0]:
                continue
            root = ctx.common_dir
        if root:
            roots.add(root)
            corporate |= corp
    return roots, linked, corporate


_MESSENGER = re.compile(
    r"(?:^|[_./-])(?:slack|(?:microsoft[_-]?|ms[_-]?)?teams|mattermost|discord|telegram|"
    r"rocket[._-]?chat|google[_-]?chat|zoom[_-]?chat|messenger|chatzone|chat)(?:$|[_./-])", re.I
)
_CHAT_READ = re.compile(
    r"(?:search|fetch|read|get|list|find)(?:_?(?:messages?|threads?|channels?|users?|"
    r"teams?|chats?|files?|canvas|reactions|pins|conversations?|(?:channel_)?history|"
    r"(?:thread_)?replies|(?:user_)?profile|info|permalink|(?:channel|chat)_?(?:messages?|members)))?"
    r"|search_public(?:_and_private)?|conversations_(?:history|replies|list|info)"
    r"|whoami|get_channel_posts|search_posts", re.I
)


# A catalog may expose teams as resources. Keep bundled and unqualified tools
# on the messenger rules because only their operation identifies the service.
_TEAM_DIRECTORY_READ = re.compile(
    r"teams_(?:(?:members|assets|duty)_list(?:_all)?(?:_count)?|get_(?:members|assets|duty)(?:_count)?"
    r"|get_team(?:_by_name)?|get_tree|list(?:_count)?|persons_(?:get|list(?:_count)?))"
)


_NOTEBOOK = re.compile(r"(?:^|[_./-])jupyter(?:hub)?(?:$|[_./-])", re.I)
_NOTEBOOK_READ = re.compile(
    r"(?:get|list|read|inspect)_(?:servers?|sessions?|kernels?|notebooks?|cells?|files?|"
    r"contents|outputs?|(?:server_|kernel_|session_)?status|cell_output|kernel_specs)", re.I
)


def _service_write(tool: str, service: re.Pattern, reads: re.Pattern) -> bool:
    """Treat unknown operations on these services as writes."""
    provider, _, operation = tool.rpartition("__")
    if (service is _MESSENGER and _TEAM_DIRECTORY_READ.fullmatch(operation)
            and re.fullmatch(r"mcp__[a-zA-Z0-9.-]+(?:_[a-zA-Z0-9.-]+)*", provider)
            and provider.lower() != "mcp__codex_apps"
            and not service.search(provider)):
        return False
    # Some hosts put the service in the operation, others in the provider.
    operation = operation.removeprefix("mcp_graph_")
    prefix = service.match(operation)
    if prefix:
        operation = operation[prefix.end():]
    elif not service.search(provider):
        return False
    return not reads.fullmatch(operation)


_CHAT_HOST = re.compile(
    r"(?:[^/\s@]+@)?(?:[\w.-]+\.)?(?:slack\.com|teams\.microsoft\.com|webhook\.office\.com|discord\.com|"
    r"chatzone(?:\.[\w.-]+)?|api\.telegram\.org|chat\.googleapis\.com|"
    r"graph\.microsoft\.com/[^/]+/(?:chats|teams))(?:[/:?#]|$)", re.I
)

# A bare filename or request field is not enough to identify a messenger.
# Match explicit URLs and host/path or host:port forms. A client can hide
# destinations in configuration, so all other publication checks still apply.
_ENDPOINT = re.compile(r"^(?:--url=|(?:https?:)?//|(?=[\w-]+(?:\.[\w-]+)+(?:/|:\d+(?:/|$))))", re.I)
_HTTP_VALUE = {
    "http": re.compile(r"-[dhvbq]*[oa]|--(?:output|raw|session|session-read-only|auth-type|auth)"),
    "wget": re.compile(r"-[qvcSN]*[OoaP]|--(?:output-document|output-file|append-output|post-data|"
                       r"post-file|body-data|body-file|header|method|directory-prefix)"),
    "curl": re.compile(r"-[fsSikILgqv46NG]*[dFToDHAeuXbcwK]|--(?:data(?:-ascii|-binary|-raw|-urlencode)?|json|"
                       r"form|form-string|upload-file|output|dump-header|header|user-agent|referer|user|request|"
                       r"cookie|cookie-jar|output-dir|url-query|write-out|config|trace|trace-ascii)"),
}


def _destinations(program: str, args: list[str]):
    """HTTP clients also accept bare hosts. Keep payloads and local files out of the host check."""
    option = _HTTP_VALUE.get("http" if program == "https" else program)
    if not option:
        for word in args:
            yield from re.findall(r"https?://(\S+)", word, re.I)
        return
    words = iter(args)
    for word in words:
        if word == "--":
            option = None
        elif option and option.fullmatch(word):
            next(words, None)
        elif _ENDPOINT.match(word):
            yield re.sub(r"^(?:--url=)?(?:(?:https?:)?//)?", "", word, flags=re.I)
            if program in ("http", "https"):
                return


def _chat_command(argv: list[str]) -> bool:
    if not argv:
        return False
    program = shellcmd.program_name(argv[0])
    if program in {"slack", "teams", "mattermost", "discord", "telegram", "mmctl", "chatzone"}:
        return len(argv) < 2 or not _CHAT_READ.fullmatch(argv[1])
    if program != "https" and program not in _SEND:
        return False
    return any(_CHAT_HOST.match(host) for host in _destinations(program, argv[1:]))


def _personal_update(event: hookio.HookEvent) -> bool:
    """Calendar categories change only the caller's copy. Codex governs its own controls."""
    if event.tool_name == "mcp__calendar__set_event_categories":
        return True
    if not hookio.codex():
        return False
    fields = event.tool_input.keys()
    if event.tool_name in ("codex_app__update_up_next", "mcp__codex_app__update_up_next"):
        return "status" in fields and fields <= {"status", "history_summary", "result_ready"}
    if event.tool_name == "goals__create_goal":
        return "objective" in fields and fields <= {"objective", "token_budget"}
    return event.tool_name == "goals__update_goal" and fields == {"status"}


# Match credit lines in outgoing text. A technical reference to a tool is fine.
_CREDIT = re.compile(
    r"^(?:--[\w-]+=|-[mbdtf]=?)?(?:[\w-]+=)?[ \t]*"
    r"(?:co-authored-by[ \t]*:[ \t]*\S|🤖[ \t]*generated (?:with|by)\b|"
    r"generated (?:with|by) (?:\[[^\]\r\n]*\b)?(?:codex|claude code|chatgpt|copilot)\b)", re.I | re.M
)


def _has_credit(argv: list[str], fields: dict) -> bool:
    if argv and shellcmd.program_name(argv[0]) not in {"git", "gh", "glab", "jira"}:
        return False
    values = argv[1:] if argv else hookio.input_strings(fields)
    return any(_CREDIT.search(value) for value in values)


# Check the original line. Package runners, redirects and extra options change its effects.
_READ_LINE = re.compile(
    r"(?:/usr/bin/)?ssh -V|aws s3 ls(?: s3://[A-Za-z0-9][A-Za-z0-9._/-]*)?"
    r"|gh api (?:--method|-X) GET repos/[\w-]+/[\w-]+(?:\.[\w-]+)*(?:/(?:commits|issues|pulls)(?:/\d+)?)?"
)


def _corp_actions(event: hookio.HookEvent, commands: list) -> list:
    if _service_write(event.tool_name, _MESSENGER, _CHAT_READ) or any(_chat_command(argv) for argv, _ in commands):
        hookio.deny_tool("Corporate messengers are read-only. Keep any draft in this chat.")
    if _personal_update(event):
        return []
    if event.tool_name == "Bash" and _READ_LINE.fullmatch(str(event.tool_input.get("command", ""))):
        return []
    actions = [(argv, target) for argv, target in commands if not _local_read(argv)]
    if any(_has_credit(argv, event.tool_input) for argv, _ in actions):
        hookio.deny_tool("Remove co-author or assistant attribution from the proposed text before approval.")
    return actions


def preview(event: hookio.HookEvent, promotes, cwd: str, chat: str) -> None:
    """Ask the same gate for a code without dispatching a tool or accepting a grant."""
    if not chat or set(event.raw) != {"tool_name", "tool_input"} or not isinstance(event.raw["tool_input"], dict):
        hookio.deny_tool("Preview requires a live session and only tool_name and tool_input.")
    proposed = hookio.HookEvent(dict(event.raw, cwd=cwd, session_id=chat, hook_event_name="ApprovalPreview"))
    guard(proposed, promotes)
    hookio.deny_tool("No publication code issued. Check scope and authority. Nothing ran.")


def guard(event: hookio.HookEvent, promotes) -> bool:
    """Also run outside Git. PermissionRequest may defer to Codex, never spend or vouch."""
    places = {Path(event.cwd or ".")}
    commands = _external(event, promotes, places)
    if not commands and not _service_write(event.tool_name, _MESSENGER, _CHAT_READ):
        return False
    roots, linked, corporate = _scopes(places)
    if not roots:
        return False
    if corporate:
        commands = _corp_actions(event, commands)
    else:
        commands = [(argv, target) for argv, target in commands if not _history(argv)]
    if not commands:
        return False
    if event.event_name == "PermissionRequest":
        return True
    _check(event, commands, roots, linked)
    _confirm(event, roots.pop(), *commands[0], corporate=corporate)
    return True


def _gitlab_merge(tool: str, argv: list[str]) -> bool:
    if tool != "Bash":
        return tool.endswith(("__merge_merge_request", "__gitlab_merge_merge_request"))
    if not argv or shellcmd.program_name(argv[0]) != "glab":
        return False
    return _glab_action(argv[1:]) == "mr merge"


def _glab_action(args: list[str]) -> str:
    """Parse global options before classifying a read, a merge or another visible action."""
    commands = []
    words = iter(args)
    for word in words:
        if word == "--":
            break
        if word in ("-R", "--repo", "--hostname", "-m", "--message", "--squash-message", "--sha"):
            next(words, None)
        elif word in ("-h", "--help") and _glab_help(args):
            return "view"
        elif not word.startswith("-") and len(commands) < 2:
            commands.append(word)
    return _glab_command(commands)


def _glab_help(args: list[str]) -> bool:
    # A message or a title can itself be "--help".
    return all(not part.startswith("-") for part in args[:-1]) and args[-1] in ("-h", "--help")


def _glab_command(commands: list[str]) -> str:
    if commands[:1] == ["api"]:
        return "api"
    if len(commands) != 2:
        return "unknown"
    if commands[0] in ("mr", "merge-request") and commands[1] in ("merge", "create", "update"):
        return "mr " + commands[1]
    return commands[1]


def _explicit_project(event: hookio.HookEvent, argv: list[str]) -> bool:
    if event.tool_name != "Bash":
        return bool({"project_id", "projectId", "project", "repo", "repository", "url"} & event.tool_input.keys())
    return any(w.startswith(("-R", "--repo", "--hostname")) or "://" in w for w in argv[1:])


def _merge_consent(event: hookio.HookEvent, target: Path) -> None:
    if not hookio.common_dir_of(str(target)):
        hookio.deny_tool("Run a GitLab merge in the target checkout with `+merge` and `+publish`.")
    ctx = gitctx.resolve(target)
    if not founder.awaited(ctx, config.APPROVE_MERGE, event.session_id, event.transcript_path):
        hookio.deny_tool("GitLab merge needs `+merge` in this chat before a fresh `+publish` approval.")
    config.spend_word(ctx, config.APPROVE_MERGE, founder.chat_of(ctx, event.session_id))


def _approval_context(event: hookio.HookEvent, target: Path, changed: bool) -> str:
    notice = ""
    if changed:
        notice = "This request does not match the approved action. The differing field is unknown. "
    if event.event_name != "ApprovalPreview":
        return notice
    if event.tool_name == "Bash":
        relation = "the same as" if target == Path(event.cwd) else "different from"
        notice += f"The command target directory is {relation} the launch directory. "
    else:
        notice += "Use the client's actual launch directory. "
        operation = event.tool_name.rsplit("__", 1)[-1]
        if operation.startswith("pipes_create_pipeline"):
            notice += "Show validated YAML, settings and effects together. Ask for one reply for creation only. "
        elif operation.startswith("pipes_trigger_pipeline"):
            notice += ("Show the verified version, overrides, load and stop plan together. "
                       "Prefer a pinned version. Ask for one reply for this launch only. ")
    return notice + "Match the launch directory and exact tool input. Verify the destination separately. "


def _plain_index(ctx: gitctx.GitContext) -> bool:
    """No alternate index, in-progress operation, signing or executable commit hooks."""
    if any(key in os.environ for key in ("GIT_INDEX_FILE", "GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR")):
        return False
    root = ctx.worktree_root
    code, _ = gitctx._status(["config", "--name-only", "--get-regexp",
                              r"^(core\.hookspath|hook\..*)$"], root)
    signing = gitctx._status(["config", "--bool", "--get", "commit.gpgsign"], root)
    if code != 1 or signing not in ((1, ""), (0, "false")):
        return False
    gitdir = Path(gitctx._run(["rev-parse", "--absolute-git-dir"], root))
    if any(hostos.exists(gitdir / name) for name in ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD",
                                                "rebase-merge", "rebase-apply", "sequencer", "BISECT_START")):
        return False
    hooks = ctx.common_dir / "hooks"
    return not any(os.access(hooks / name, os.X_OK) for name in (
        "pre-commit", "prepare-commit-msg", "commit-msg", "post-commit", "post-index-change",
        "reference-transaction", "pre-auto-gc"))


def _private_commit(event: hookio.HookEvent, ctx: gitctx.GitContext) -> bool:
    """Only a direct, ordinary commit from a clean start in the lead's own task tree."""
    line = str(event.tool_input.get("command", ""))
    if not re.fullmatch(r"""git commit -m (?:'[^'\r\n]+'|"[^"$`\\\r\n]+"|[\w.-]+)""", line):
        return False
    if not ctx.is_worktree or not ctx.head or ctx.branch == "HEAD":
        return False
    trunk = gitctx.trunk(ctx).name
    if not trunk or ctx.branch == trunk or not _plain_index(ctx):
        return False
    return _owns_index(ctx, event.session_id)


def _owns_index(ctx: gitctx.GitContext, session_id: str) -> bool:
    from . import sessions, worktree

    me = sessions.get(ctx, session_id)
    if (not me or me.worktree != str(ctx.worktree_root) or me.branch != ctx.branch
            or not me.snapshot or not sessions.is_live(ctx, me)
            or worktree._another_chat_in(ctx, ctx.worktree_root, session_id)):
        return False
    # A dirty starting snapshot is a separate stash commit, never an ancestor.
    if gitctx._status(["merge-base", "--is-ancestor", me.baseline_commit, ctx.head], ctx.worktree_root)[0]:
        return False
    changes = gitctx._run(["diff", "--cached", "--no-renames", "--ignore-submodules=none",
                           "--name-status", "-z", "--"], ctx.worktree_root)
    return sessions.owns_paths(ctx, session_id, changes.split("\0")[1::2])


def _needs_commit_code(event: hookio.HookEvent, root: Path, argv: list[str], target: Path) -> bool:
    from . import sessions

    _, verb, args = gitpolicy.split_git(argv)
    if verb == "commit" and _commit_mode(args) != "staged":
        hookio.deny_tool("Stage the reviewed paths, then use git commit -m with the exact message.")
    if not hookio.common_dir_of(str(target)):
        hookio.deny_tool("Run the commit inside the verified checkout.")
    ctx = gitctx.resolve(target)
    if verb != "commit" or not _private_commit(event, ctx):
        return True
    # Honour an outstanding commit challenge. Leave publication approvals alone.
    record = store.read_json(_path(event))
    if _fresh(record) and record.get("word") == "+commit":
        return True
    action = _action(event, root, target, "+commit", corporate=True)
    previewing = event.event_name == "ApprovalPreview"
    if not sessions.private_commit_matches(ctx, event.session_id, action, previewing):
        hookio.deny_tool("Check the staged diff, HEAD and message yourself, then run --preview again. Nothing ran.")
    if previewing:
        hookio.deny_tool("Private commit needs no code. Nothing ran.")
    return False


def _confirm(event: hookio.HookEvent, root: Path, argv: list[str], target: Path, *, corporate: bool) -> None:
    word = "+publish"
    if _history(argv):
        if not _needs_commit_code(event, root, argv, target):
            return
        word = "+commit"
    action = _action(event, root, target, word, corporate=corporate)
    code, changed = _claim(event, action, word, corporate=corporate)
    if code:
        notice = _approval_context(event, target, changed) if corporate else ""
        hookio.deny_tool(notice + "Stop. Show the user the exact action, target, visible content, revision, "
                         "checks and risks. Show the full command below on its own line as plain text. "
                         "No Markdown, backticks, forms, buttons or suggested replies. Ask them to type "
                         "or paste just that line into this chat and send it within ten minutes for one use. "
                         "If a reply failed, explain why and show the fresh code from a new preview "
                         "of the same action.\n"
                         f"{word} {code}")
    if _gitlab_merge(event.tool_name, argv):
        _merge_consent(event, target)
    if gitpolicy.split_git(argv)[1] == "push" and not hookio.common_dir_of(str(target)):
        hookio.deny_tool("No verified checkout. Use git -C with an explicit repository path.")
