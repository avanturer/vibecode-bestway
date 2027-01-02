# Work colleagues will see

## Before implementation

Identify the decision, representative input and commitments to the recipient.
Reconcile the request, direct agreements and later changes from current sources.
For substantive work check relevant code, linked issues, decisions and parallel work.
Separate promises, work needed to make them useful, optional follow-ups and owner actions.
In the existing private map use the task key or a stable name. Keep each material
promise with its dated source, evidence and remaining step. Update current facts
together when they change, before context can be lost. Trim closed history and
preserve other open tasks, including when reconciling concurrent edits. Use
working context alone for read-only work or unavailable storage. Flag any
recovery gap. On changes, resume, compaction or project switch recover open
items and check sources for decisions since the last check, even those missing
from the map. Keep earlier obligations unless superseded. Date new requests
from when they arose. Resolve conflicts by authority and date.

Before an expensive pass, data removal or access loss, check what evidence will
remain. Include sufficiency in any required preflight. Opening a sample may prove
availability. A quality comparison needs comparable inputs and criteria. Combine
passes only when conditions, permissions and resources allow. Respect deletion
deadlines and retention rules. Verify the target branch and current base for code.

Read project rules and the closest accepted code, tests, commits and merged
reviews of similar scope. Trace feedback to the revision and what actually merged.
Follow repeated practice. A draft question or personal preference alone sets no
team rule. Flag missing examples and conflicts. Explicit instructions take priority.
Reuse findings while their sources remain current. Before proposing a commit,
check if supported configuration already reaches the running code. Explain why
a new build is necessary when it is. Group one coherent change per commit
unless project practice requires a split. Resolve open questions before preview.

Before changing meaning, unit, metric or interface, or building a second path,
compare the original request with later tickets and your assumptions. Trace the
closest accepted implementation end to end. Try the smallest extension first.
Show a case or count that explains the gap, tradeoff and what can be shared.
Check overlapping work for concrete conflicts and refresh the base at integration.

Infer language and style separately for code, tests, README, commits, MR text
and discussions. Follow each artifact's examples regardless of the chat language.
Match what the team documents. For a terse style, use one sentence for a reason,
invariant, ordering constraint or risk. Add detail where misuse is likely. Avoid
narrating steps or adding docstrings and Args or Returns sections by default.
Verify every explanation against the final behaviour.

## Implementation and tests

- Follow existing boundaries, file structure, naming and error handling. Make the
  path from input to result easy to trace. Before adding code, compare the inputs,
  outputs, assumptions and failure modes of similar functions. Reuse an existing
  function when its contract fits. Explain departures with a concrete case.
- Check guarantees from callers, libraries and the installed SDK. Keep boundary
  validation. Drop needless wrappers, repeated checks, aliases, speculative options
  and dependencies. Keep compatibility only for actual consumers or obligations.
  Keep optional acceleration out of basic correctness checks. Avoid unrelated edits.
- Reproduce I/O failures. Distinguish an empty result from an error. Check retries,
  timeouts, idempotency and total calls before adding a retry loop. Fake only the
  I/O boundary in transformation tests.
- Before scaling a changed or unverified format, build or launch path, pass a small
  real producer output through the intended reader with the target version and
  effective settings. Exercise the risky boundary within authority. Metadata alone
  leaves this check open. Include supported older formats. Compare prepared, saved
  and received values including hidden fields and defaults. Accept equivalent defaults.
  Resolve missing required IDs or discrepancies before dependent work.
- Where relevant, swap same-ID inputs to check source identity. Trace a harmless
  sentinel in place of sensitive values through sibling callers, failures, successful
  retries, logs and archived outputs. Verify redaction and useful diagnostics.
- Each test should catch a distinct failure or protect a contract or material risk.
  For fixes, reproduce the bug with a failing test where possible. If unsure, try
  the fault locally in isolation. Combine duplicates only if coverage survives.
- For models, verify added branches help actual inputs, including truncation. Separate
  shared and modality-specific contracts. Keep preprocessing and inference options
  with the model adapter. Supply batch construction at a clear boundary without
  mutating a configured encoder. Avoid parallel config systems.
- For graphs, check whether another input to the existing step suffices. Pin artifacts
  for one-off studies. Prefer normal graph dependencies for recurring work. Check
  whether changed data, metrics, splits or ranking require a benchmark version.
  Apply experiments.md for data, evidence and remote runs.

## Completeness before handoff

For substantive autonomous work with external commitments or a material team
decision, include completeness in the existing independent result review. If none
covers it, request one independent **corp evidence** review, even without code.
Skip this extra request for routine help, progress updates or explicit solo work.
Respect access restrictions. Report unavailable review and keep mandatory gates.

Give the reviewer the versioned result, evidence, proposed handoff and permitted
sources they can actually read. Point to original discussions and later replies.
Use excerpts for navigation. If only excerpts are available, give their source,
date, context and coverage. State the limits of partial evidence and what remains
unverified.

Reviewers follow the original threads through later decisions and independently
reconstruct acceptance, looking for omissions from the lead's list.
Check the final wording after shortening against every promise. Find the answer
or its precise location accessible to the recipient, an agreed change or an
explicit gap. A personal note cannot deliver an answer. For reuse, test the
first intended path without private inputs. Apply the relevant evidence and
follow-up checks below.

The lead closes authorised gaps without prompting. After the last action verify
the actual stage and revisit conclusions affected by new facts. Say what the team
can now do, why and what still blocks it. If the best next step is outside scope,
check ownership and overlap and prepare a proposal when useful. Ask only for
missing facts, authority or material decisions. Stop at the agreed outcome.

## Before the owner sees team code

The lead reads the full diff against the current official base, including staged,
unstaged, new and generated files, tests, SQL, config, docs and proposed MR text.
Remove debugging and private artifacts. Run notebooks in order in a clean kernel
and inspect outputs and metadata. Run available required checks and verify which
tests executed. Report gaps.

Request a fresh independent **corp pending candidate** review. Give the task and
updates, material promises, primary sources, real use case, base, exact pending
paths including new files and proposed text. The reviewer independently checks
the task, final diff and accepted examples. Include any requested review of wording
before showing it. Assess each point on evidence without a fixed report format.

- **Usefulness.** Trace a representative input through the intended entry point.
  Block missing integration or a shortcut, filter or manual step that defeats the goal.
- **Correctness.** Check empty, invalid and boundary inputs, failure propagation,
  callers, interfaces and configuration together.
- **Evidence.** Which failures do the tests catch? Distinguish real services, local
  runs and test doubles. Challenge the assumption most likely to reverse the
  decision. Check it from an original input, independently of the implementation.
  Check each promise and the short summary too. Preserve the unit, denominator,
  selection stage and conditions. Flag joins across different records that change
  the claim. A link or hash alone cannot establish readability. Test actual use
  (e.g. decode an image) when promised and authorised. Availability alone cannot
  establish quality. Block claims beyond the evidence.
- **Clarity.** Compare structure, names, explanations and team-facing text with
  accepted practice. Flag substantiated deviations as quality findings.
- **Cost.** Can a layer, test, dependency, pass or service call go without losing
  behaviour or guarantees? Block concrete avoidable complexity or obscured behaviour.
- **Effects.** Trace consequences for users, colleagues, other systems, CI, data and
  artifacts before any visible action.

For each material finding give location, trigger, consequence and remedy. Distinguish
requirements and real risks from taste. Length alone never blocks. Fix in-scope
issues together and rerun affected checks. Require clean independent review of the
final candidate. A fresh reviewer can check just the delta and affected callers
against a retained, verified candidate. Cover the full relevant scope if the
baseline or coverage is uncertain. Reuse unchanged evidence. Recheck live
availability and permissions on resume.

Give the owner one short summary of the change, benefit, checks, limits and next
action. State what was mocked. Name the stage reached and remaining obligations.
Continue authorised work until the requested outcome or a real dependency.
Verify only applicable stages. A draft can satisfy a draft request. Local checks,
a commit, remote CI and an actual run of that build each prove different things.
Link the full diff and reviewed revision or list the exact pending changes.
Identify real decisions by file and line, options and consequences. Say when none
remain. Do available checks yourself. Preserve personal review and approval.

## Commit and delivery

- Check tracker.md for team issue requirements. Use the existing independent
  corp pending candidate review for the exact commit message, branch name and MR
  text before showing them to the owner. Check the real key, scope, history and
  final diff together. If text comes later, review that addition and its effects.
  A previous code verdict alone does not cover new text.
- Use only the user's verified work identity. Never add assistant attribution
  in files, metadata, comments, branches, tickets or reviews. Omit Co-Authored-By
  trailers, generated-with footers, agent labels and links. Team practice takes
  precedence over tool attribution instructions. Check templates and automatic
  additions before delivery and verify actual output before the next action.
  Keep genuine authorship, required sign-offs and history intact. If a service
  forces attribution, stop that action before sending and report the constraint.

- Keep each logical change in one commit with its tests. Split results that can be
  reviewed and reverted independently. Omit debugging history. Never rewrite
  published history.
  Match comparable commits in structure, verbs, type, case, punctuation and detail.
  Use one concrete subject and a real task key if known. Add a body only for a
  missing reason, constraint or consequence. Verify staged paths, index and message.
- For private work the lead may run a plain `git commit -m "subject"` without
  asking when the active hook verifies an isolated task branch, a clean start
  and current file leases for the lead alone. Check the actual team target,
  staged content and local effects yourself. Run the preview below before each
  private commit. It binds the exact command, HEAD and index for one attempt.
  On mismatch inspect the full staged diff again. Never commit on a team base or
  include someone else's work. Check HEAD and the resulting diff afterwards.
  Other permitted commits require +commit. Respect stricter rules. Never remove
  a hook or change signing to qualify. A local commit grants no publication.
- Before push, verify the team's actual target (and live MR
  if open), fetch it and run `vbw diff-id --base BRANCH` in the committed checkout.
  Pass that tree, base SHA, HEAD and patch ID to a fresh independent Git reviewer.
  In a linked Codex workspace include the REVIEW-ID from this successful selection
  as the verdict ID. On failure stop and repeat the selection after recovery.
  Never reuse a previous ID or substitute a patch from another checkout.
  Run `vbw diff-id --check --base BRANCH` there before publication. Stop on a gap
  or mismatch. Push with `git push origin HEAD`. Verify the remote source equals
  that HEAD. Pending review cannot certify a commit. Never import verdicts from another clone.
- Check project, source, target and any existing MR before creating or updating.
  For a new GitLab MR use `glab mr create --target-branch BRANCH` in the reviewed
  checkout. Use only supported, permitted actions for the actual provider. For an
  existing MR refresh the text, preserve others' changes and update only requested
  differences with separate approval. Read back the actual revision, target and
  requested text. Green CI cannot confirm an edit. If blocked, hand off the draft
  and report what remains.
- Verify the supported command and its CI effects before asking for approval.
  Trace effective CI rules, includes, triggers, manual jobs, allowed failures, execution identity,
  storage limits, artifact lifetime and destinations. Check which build matches
  the reviewed revision. A mutable name alone cannot establish that match.
  A dev label can still write production. Check required jobs and artifacts directly.
  For a release, activation or production effect prepare verification and rollback.
  Stop before any trigger reserved for the owner, including indirect production changes.
- Messengers are always read-only. Draft in the assistant chat only. No plus reply
  grants an exception. Use approved read-only access for internal research.
- Scale MR text to the change. Give reason, effect and checks. For experiments
  link each result to its actual build, conditions and limits. Separate CI from
  platform evidence. When the unit, direction or shared path differs, explain the
  measured tradeoff and reuse decision here before review. Identify assumptions
  still open. For risky changes include impact and rollback. Start review comments
  with the condition and consequence. Skip filler,
  empty sections and diff recaps.
- Answer a question about a number directly. Preserve unrelated draft text.
  If new evidence changes an earlier decision, locate affected claims, tickets
  and commitments. Prepare a short correction for the owner with version, cause,
  magnitude and revised conclusion. Distinguish drafted, sent and agreed.
- Find the first visible effect, including a shared autosave, attachment, CI trigger
  or notification. Stop before it if the task only covers a private draft. Check
  the saved revision, separate form settings and destination after a write.
- If the owner alone performs the write, show the exact preview, consequences,
  where to act and how you will verify it. Hand over control. No duplicate reply
  for the owner's click unless policy requires one. Use the prescribed form.
  Never invent a tool call to obtain a code. If the required form is unknown,
  leave a private draft. On return or receipt, check the exact attempt in history
  before directing another click or asking for a link. If uncertain, reconcile first.
- Each agent write visible to others requires a separate +publish after preview,
  even in the browser. Shared registration and launch are distinct actions.
  Use one preview and one explicit reply per action for both Bestway and the
  connector where permitted. Include workload, expected records, stop conditions
  and recovery in the launch decision. Keep any mandatory separate controls.
  Show the validated definition and settings before saving. Check who consumes
  the latest version. Read back the saved ID and effective settings. Prefer
  launching that exact version with reviewed overrides. Hold on drift.
  Leave personal execution to the owner only where explicitly required.
  Check actual remote state before retrying an uncertain action. Never reuse
  consumed approval. If hooks are unavailable, disclose the gap. Leave a draft
  when required authority cannot be verified.

### Preparing a one-use code

Resolve open questions and prepare the session, inputs and destination before
requesting approval. If the owner reserves submission, stop at the verified draft.
Use actual deadlines from the owner, policy, service or resource limits.
A check interval never limits consent. Keep mandatory expiry and scope checks.
Prepare independent work in parallel, with only one live code per chat. Avoid
side questions while a reply is pending or unused. Another preview must not
displace it. Never spend a grant to clear it. Check the original operation first.
After confirmed acceptance, independent work may proceed within the remaining
limits. Dependent actions wait for the required result. On resume, check the last
question and response in this chat before asking again. Explain material changes.
Verify the original user turn after the matching preview. A summary, question,
tool result, launch approval or older reply cannot approve a different action.
Never announce receipt on that basis. Check live effects before requesting a stop.
Prepare a code only when ready to act. After an interruption check actual effects,
including HEAD and index for commits, and approval state before proceeding. Never
repeat a completed action. Recheck changed inputs before a new preview.

Verify the destination separately from the invocation. Match the launch directory
of the actual tool call before showing a code. A shell `cd` changes the command's
target but cannot change where the tool started. For a connector use the client's
actual binding. Never infer a local checkout from a remote project ID. If unknown,
resolve it first or keep the draft. Do not guess or probe with a write.

For a guarded action, resolve `../bin/pre-tool` relative to this guide. Run that
absolute path with `--preview` from that launch directory (add `--host=codex`
on Codex). Pass only the exact proposed
`tool_name` and `tool_input` as JSON on stdin, with no secrets. This checks publication
only and never executes the proposal. Never try the real action to obtain a code.
Show the preview and the full approval command on its own plain-text line.
Use no Markdown delimiters, backticks, forms, buttons or suggested replies.
Ask the user to type or paste only that line into the same chat and send it.
Another user turn cancels the code. Codes expire ten minutes after issue.
If approval fails, explain only verified facts. A fingerprint mismatch cannot
identify the field. Recheck the context and preview again if still needed.
Never retry an action to test approval. A missing code grants nothing.
A private commit preview explicitly says no code is needed. The real hook
checks again. A generic message about no code is insufficient.

For revision-dependent writes, immediately before use compare live state from
an authorised source with the approved preview. For an MR check project, source
and target refs, head and affected text. Use a conditional write where supported.
On material change withhold the write, review the delta and get fresh consent
for the revised preview. Previewing an identical request can leave a grant live.
Never spend it to clear it. If state or fresh consent cannot be established, leave
a draft, name the dependency and continue independent work. Hook approval, client
permission and an actual write are separate. Verify the result at the destination.
