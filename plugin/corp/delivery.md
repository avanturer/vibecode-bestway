# Work colleagues will see

## Start with the outcome

Identify the requested deliverable, its real consumer, representative inputs and
observable success condition. Preserve them through implementation and review.
A smaller probe can inform the next step. Keep going to the requested result.
If access or an owner decision really blocks it, finish independent work and
state the exact gap. Never silently narrow the task to make a check pass.

Confirm the actual target branch and base from project rules and recent accepted
changes. Check comparable code, review feedback, callers, tests and commit examples.
Use local conventions for language, ticket keys and message format. Never invent a key.
Keep research artifacts and local setup private. Deliver the smallest complete change.

## Read the result as its next maintainer

- Can the reader see the input, decision and result directly? Prefer an existing
  function, ordinary data and clear domain names. Expand dense filtering into a loop
  when clearer. Remove dead branches, extra aliases, speculative options and unrelated
  churn. Keep validation at the boundary. Drop a repeated check only after verifying
  the guarantee. Explain only surprising reasons and contracts.
- What real case needs this dependency, abstraction or compatibility path? Check
  supported consumers, configs and migration obligations. Keep optional performance
  tooling out of basic correctness checks. Cover the failure with a small example.
- For I/O, reproduce the failing input. Distinguish empty results from read errors.
  Check the installed SDK's retries, timeouts, idempotency and total attempts before
  adding another loop. Fake only the I/O boundary in transformation tests. Check
  real formats separately when they matter.
- For models, verify added branches help actual inputs, including truncation. Separate
  shared and modality-specific contracts. Keep preprocessing and inference options
  with the model adapter. Supply batch construction at a clear boundary without
  mutating a configured encoder. Avoid parallel config systems.
- For graphs, check whether another input to the existing step suffices. Pin artifacts
  for one-off studies. Prefer normal graph dependencies for recurring work. Check
  whether changed data, metrics, splits or ranking require a benchmark version.
  Apply experiments.md for data, evidence and remote runs.

## Mandatory independent review before showing the owner team code

1. Read the complete candidate against the verified base, including staged, unstaged,
   new and generated files, tests, SQL, config and message. Remove debug output,
   private paths and sensitive metadata. Run notebooks in order in a clean kernel
   and inspect saved outputs. Check relevant edge cases, run the team's checks and
   verify actual test discovery. Report any gaps.
2. Request fresh independent **corp pending candidate** review. Give the original
   task, real use case, base and exact pending paths including new files. The reviewer
   must trace a representative input through the intended entry point to the result.
   Block a missing integration, a shortcut, filter, fallback or manual step that
   defeats the goal, or claims unsupported by actual checks. Check hidden constraints,
   empty, invalid and boundary inputs, failure propagation and test relevance.
3. Independently check readability and overhead. Identify the exact unclear flow,
   needless layer, extra pass, I/O or dependency, its cost to readers or runtime,
   and a simpler equivalent. Block concrete avoidable complexity or obscured behaviour.
   Keep justified complexity. Personal taste and line quotas are insufficient reasons.
   Report outcome, correctness, clarity and cost separately with evidence.
4. Resolve blockers together, simplify and verify affected paths again. Require clean
   independent review of changes against the retained version before declaring readiness.
   Reuse verified work on unchanged inputs. Give the owner one concise preview with
   result, full scope, evidence, remaining risks and the exact next action.

## Commit and delivery

- Prefer one coherent commit with tests. Split independent results only. Stage just
  the intended paths, verify index, new files and short message explaining why.
  Obtain +commit. Before push verify the official base and actual committed diff
  with `vbw diff-id`. For behaviour changes require fresh independent Git review
  and verify its recorded verdict. Pending review cannot certify a commit.
- Trace effective CI rules, includes, triggers, manual jobs, allowed failures,
  execution identity and final destinations before any action, including push.
  A dev label can still write production. Check required jobs and artifacts directly.
  For a release, activation or production effect prepare verification and rollback.
  Respect owner-only final steps and stop before the trigger, even an indirect one.
- Messengers are always read-only. Draft in the assistant chat only. No plus reply
  grants an exception. Use approved read-only access for internal research.
- Keep MR text and GitLab replies short. Say what changed, why, evidence and remaining risk.
  Preview each permitted visible action including automated effects. Require separate +publish
  even for browser actions. Check actual remote state before retrying an uncertain
  action. Never reuse consumed approval. If hooks are unavailable, disclose the gap.
  Leave a draft when required authority cannot be verified.
