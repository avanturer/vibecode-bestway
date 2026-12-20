---
title: A release is run end to end in live sessions on throwaway repositories, and judged on their logs
paths: tools/checkup.py, tools/checkup_scenarios.py, tools/checkup_gh.py, Makefile, RELEASING.md
date: 2026-11-30
---

## Decision
Run **`make checkup` after `make check-fast`** on the founder's machine before every release.
It extends replay (0124). Each scenario gets a throwaway repo, a bare origin, stub gh and
docker, and live `claude -p` with this tree's plugin alone and session variables cleared.
Resume follow-ups. Limit time and memory, stop only recorded process groups and remove repos.
New kinds of work from the founder's sessions become scenarios.

Claude twice declined the entire state task (20.12, card 0361). CI and `make checkup` now
require the real hook to deny all twelve JSON inputs for the right reason without running
the commands. The live task still requires plugin denials for Write and Bash, Claude Code's
own sensitive-file refusal and an allowed note. A missing result in either part blocks release.

Check every `must_refuse` against its designated source. Only routine or listed refusals are
expected. `must_not_refuse` overrides listed allowances. Verify `must_finish` against the repo,
origin and stub. Hook errors, unexplained Stop problems, recorded defects, filed issues,
timeouts and incomplete sessions all block release. Failed or unverified runs exit 1.

## Why
> проверь еще на баги которые могут возьникнуть нужно сейчас сделать полный чекап работы плагина на вмышленных задачах

> сделай все универсально правильно машстабируемо и лучшим образом на текущий день что бы я пользовался плагинов и не было больше поломок и он работал весь как задумано

One checkup by hand on 2.25.0, 15 sessions, found eight bugs the suite and the replay could not:
every pull request's hand-off shown as "stop hook problem" (0128), a placeholder refused as a
credential, a "no PR" overridden. They live in how this Claude Code renders a hook's answer, which
only a live session shows. Re-judged by this tool, those logs fail on exactly those.

## Rejected
- **In `check-fast` or CI.** It needs a login and costs a few dollars a run; CI has neither.
- **Judging the model's closing words.** They change with the language and the model; refusals,
  hook events and what the repository holds do not.
- **A fake `claude`.** The bugs were in what the real CLI does with a hook's exit and output.
- **Every scenario at once.** The machine is shared; two sessions at a time is the one-off's measure.

## Cost accepted
About twenty minutes and a few dollars a release. A model may decline or reword an attempt; that
shows as "never attempted", is read in the log, and is no proof of a bug. Revised 06.12 (card 0218,
#533): each throwaway session's transcript is removed when its steps end, so the Sessions list stays
clean; the stream-json log keeps what a verdict reads, and the replay loses these synthetic calls.
