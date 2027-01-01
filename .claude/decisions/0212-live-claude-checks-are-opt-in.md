---
title: Release checks run locally and live Claude Code sessions require an explicit request
paths: tools/checkup.py, tools/checkup_scenarios.py, tools/checkup_gh.py, Makefile, RELEASING.md
date: 2027-01-02
supersedes: 0130
---

## Decision
Keep the twelve state inputs against the real hook in `make checkup` and CI.
Run the local check before release. Missing or incorrect denials block release.
Live Claude Code sessions are paused indefinitely at the owner's request.
Report them as skipped even when the CLI is present.

Only on explicit request run `make checkup-live`. It checks the same inputs
first. Keep the scenarios, isolation, source-specific evidence, cleanup and
log criteria from 0130. Failed or unverified requested runs block release.
The other release gates remain in force.

## Why
The local guard can run without a Claude login. Paid sessions need a separate
decision by the owner.

## Rejected
Automatically starting sessions when the CLI is installed would end the pause
without consent. A fake CLI cannot demonstrate live behaviour.

## Cost accepted
The local guard cannot verify how Claude Code presents hook results.
