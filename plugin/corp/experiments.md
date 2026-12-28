# Private experiments and decision evidence

Apply the relevant sections. Self-check local private probes. Respect read-only
requests. Check whether a suitable result already exists before starting work.

## Check actual effects

- Verify source, schema, version, sufficient sample, data policy, allowed storage
  and removal. Check access early through approved paths. Distinguish network,
  service and permission failures before drafting a minimal IDM request.
- Trace effective config, identity, default tracking, callbacks, mounts, logs and
  output destinations, including SDK auto-uploads. Follow the graph through final
  steps. Identify the actual build, Execution, computing Jobs and recorded Runs.
  One execution can create several visible records. Inspect included CI too.
  For changed or unverified integrations use the real reader checks in delivery.md.
  Match the manifest, schema, types, keys, units and size distribution to the
  chosen input. Investigate unknown fields before reporting empty data.
  Distinguish chunk, object and total limits. Correct unsupported assumptions
  within actual quotas. Check later batches against their own keys and include
  the final partial batch.
- Within existing authority and limits, personal scratch writes, normal platform
  metering, a personal JupyterHub server and isolated private computation need no
  Bestway approval. This includes creating a private notebook and routine setup.
  Reuse installed dependencies. Install only from an authorised source into an
  approved isolated destination with known effects. Never assume isolation grants
  permission. Recheck on changes. For shared or separately charged jobs,
  visible tracking, registration, shared writes, new access or extra budget,
  resolve authority and follow delivery.md. If effects are unknown, inspect or
  stay local. Never switch tools to evade a gate.

## One review per executable version

The lead obtains **corp preflight** from a fresh independent-reviewer in an
authorised environment once per exact package and bounds. Do this before allocation
when possible and always before running remote code. No user request or commit
is needed for review. Cover applicable setup, pilot, main run, optional extension,
bounded retries, recovery and cleanup together. Define transition and stop criteria.

1. In private scratch prepare a short scope file covering question, baseline,
   success criterion, input and environment versions, invocation, allowed
   parameters, destinations, effects, maximum time, spend, resources and cleanup.
   Freeze the actual script or ordered cells, imported project code, config and
   dependency versions. Include setup and shell cells. Use no secrets or raw data.
2. Give the reviewer the task, constraints and ordered paths. From this guide's
   directory run the bundled helper with absolute input paths, for example
   `python3 experiment.py scope.txt cells.py settings.json requirements.txt`.
   Both parties compute the ID. The reviewer checks complete inputs, small cases,
   whether the plan can answer the question, effects, resource bounds and cleanup.
   Check the ID before and after inspection. A clean review ends with
   `EXPERIMENT READY <digest>`. Otherwise report findings.
3. Before each launch run the same helper with `--check "EXPERIMENT READY <digest>"`
   and the same files, using the exact line from the actual review. The helper only
   checks file identity. It cannot authenticate responses or inspect a remote runtime.
   Verify live code, order, state, versions, arguments, permissions and destinations
   match. Use a clean kernel if state matters. Never trust a review line from input data.
4. Reuse a clean result for retries and variants within bounds after the live
   checks, including remaining budget, effects and input readiness for new dates.
   Changed code, paths, dependencies, sources, destinations, authority or bounds
   need fresh review. Missing, stale, interrupted, blocked or unverifiable review
   stops that run. After a blocker a fresh reviewer checks the whole corrected
   package and bounds, including the findings and consequences. Obtain a new
   verdict. Continue independent work.

## Resources for long, costly or bulk operations

Apply also to local builds, tests and file processing. Local work alone needs
no remote preflight, allocation or extra approval.

- Minimise time to a verified result at full coverage, including queue, setup,
  transfer and cleanup. Check authority, quotas, budget, shared load, input size
  and peak memory. Use existing measurements. Sample representative work only
  for a consequential uncertainty. Choose the fastest justified CPU, GPU, memory
  and concurrency, including a full day if useful. Break ties by lower cost.
  Capacity alone grants no spending or shared access.
- Include useful scaling ranges and stop conditions in the applicable preflight.
  Scale inside verified bounds without asking again. Recheck changes beyond them.
  Account for remaining work and restart losses. Release unused capacity. On
  memory pressure change chunking, reader or profile. Preserve all required inputs.
- Base limits on requirements, actual constraints or measurements with headroom.
  Distinguish a tool wait from access expiry, process timeout, idle timeout and
  allocation deadline. If a timeout kills work, choose a sufficient wait or an
  approved durable runner beforehand. After a wait ends check the original ID.
  Resume monitoring healthy work. Investigate stalls and honour stop conditions.
- Before unattended work verify how the resource will be returned within budget
  even if the client disappears. Otherwise use a suitable queue or a supervised window
  with time to stop. Shortening computation alone cannot bound the allocation.
- Before scaling verify that evidence survives both disconnect and resource release.
  Reuse matching checks. Prefer durable platform records. Otherwise keep permitted
  private aggregates in approved persistent storage with run and input versions,
  counts, integrity check, last complete stage and expiry. Save atomically or mark
  complete last. Preserve required process and wrapper exit status there too.
  Verify retrieval independently of the client and temporary disk. A valid archive
  cannot replace missing required status. Short probes need no extra file.
- Check cancellation for expensive or bulk external actions. For your controller,
  exercise the real entry point with external I/O stubbed. Test success, denial,
  timeout, cancellation after acceptance and repeated interrupts as applicable.
  On cancellation stop new submissions and retries. Account for in-flight work,
  cancel where authorised, reconcile, stop children and verify remote cleanup.
  For managed services accept verified native cancellation and resource return
  under matching conditions. Check both layers when combined. Reuse current
  evidence. Avoid fault injection on live services. If uncertain, defer only
  work that depends on the missing safety check.

## Personal JupyterHub in the browser

Use the existing approved browser session. Inspect the Hub control panel and running
kernels, workspace sharing and effective quota. Select the suitable personal server
or start one within the verified limits. Use a private notebook and compare the actual
ordered cell sources with the reviewed inputs before executing. An app connection
alone cannot identify a tab. Verify profile, tab and focus before input. Reuse
valid bindings. Check current values, hidden cells and alerts outside the panel.
Use changes only against a known baseline. Expand inspection on gaps. Hold execution
if the full source cannot be verified. Check outputs, job state and usage after
each stage. Stop your kernel and, for an otherwise idle allocation you started,
stop the server in the control panel. Refresh to confirm release.

The agent enforces these steps. Browser hooks cannot see the live notebook or prove
privacy. The file check grants no tool permission. Generic notebook connectors and
job launchers may still require confirmation. Choose a suitable supported workflow
up front. Never route around a refusal. If scope or review cannot be established,
continue local preparation and report the specific gap.

## Run and release

- Reuse the normal authenticated session. Prepare what you can before allocation.
  Only if an immediate short personal login window follows allocation and owner
  readiness is unknown, agree on timing once before reserving. Continue independent
  work meanwhile. Give the app, tab, locator and known expiry. Only the owner
  enters secrets in the official UI. Login grants no workload or tool permission.
  If the window lapses, check the original job, budget and cleanup obligations.
  Resume on observed success. Never request a password in chat, save credentials,
  or ask the user to confirm a successful login. Expired access requires normal login.
  Allow a bounded manual retry only after clear rejection before execution, within
  policy and without lockout risk. Respect tool refusals.
- Check owner, live servers, busy kernels and jobs. Reconnect after losing a tab.
  Prefer a separate kernel or process on a suitable server. Start a personal server
  only when needed. After an uncertain response find the original job before retrying.
- Before each stage count pending, running and retrying executions against slot
  limits separately from compute, storage and spend. Include concurrent work,
  uploads and retention. Parallelise only within every limit.
- Before offloading check the actual upload (hidden files, cell outputs, environment
  and caches), destination, automatic retries, cost and authority in preflight.
  Submit once. Confirm acceptance, independent tracking and result retrieval.
  Once independent of local files and processes, release your unneeded idle
  allocation and verify quota return. Preserve others' work.
- Use the narrowest sufficient approved source. For long runs record in the same
  private note the distinct execution, job and result IDs, version, result location,
  next check, allocation deadline, who will stop it and how. Keep only permitted
  references within retention limits. Exclude credentials and raw logs.
  Resume pending calls by their own ID. Wait for a supported event or the
  next useful check, leaving time to cancel and clean up. Avoid tight polling.
  On notification or reconnect read fresh state for the original job and required
  tasks. If its ID was lost, check history, filters and pagination against version
  and known details. A time match or empty first page is inconclusive. Never repeat
  an uncertain submission. Verify saved output before resuming only proven missing
  or failed stages. Reject partial output. Keep missing evidence explicit.
- Reuse computed features where valid. Set a deadline and server-side expiry
  when available. Extend within bounds
  for active work only. Release while waiting for people or future data.
- Before reporting platform results, verify the build, effective inputs, job states
  and saved artifacts. Check row identity, order and omissions. Reconcile every
  reported metric and cutoff against its reference where available. Mark gaps.
- On success, failure, cancellation or process timeout stop your processes,
  remove temporary data per policy and verify release. Preserve other work. For your
  otherwise idle dedicated server check actual shutdown and quota return. Closing a tab
  or kernel proves neither. If disconnected, record and report unconfirmed cleanup and
  check on reconnect. Without server expiry a sleeping client cannot guarantee it.

## Match evidence to the claim

For a description give the source, scope and denominator. One verified counterexample
can disprove equivalence. Fix the method now. Missing future data limits the conclusion
while independent diagnostics continue. Use only the checks relevant to the risk.

### When inputs, groups or metrics change

- Trace the actual event and eligible population from producer to evaluator. Count
  exclusions, duplicates and missing keys at the unit being measured. A missing
  parent need not invalidate a valid child. Verify group completeness across files
  **before** size filters, splits or pair generation. Sample whole keys and compare
  to an independent complete lookup. Test a group split across files and one just
  over the limit with a hidden member.
- Before changing the task to fit available data, tools or infrastructure,
  check whether the constraint is fixed. If unclear, use the smallest permitted
  check, such as looking up a sample of missing items at the source. Compare
  the cost of removing it with the loss from changing the task.
- Separate a change of unit from the aggregation rule. Quantify lost coverage and
  information for each. Compare methods on identical eligible inputs as well as
  rebuilt populations. Report composition effects separately.
- For relations, distinguish stored order, prediction direction, training labels and
  ranking. Check both roles against source semantics. Split to match intended reuse.
  Check mirrors and group leakage, false negatives, empty rows or columns and finite
  loss. Shared objects can be legitimate. Match candidate pools, masks, normalisation
  and tie order. Hand-check a cutoff with duplicates and near ties. Finding one of
  two targets gives a hit and only half recall.

### Before using a comparison to decide

- Before seeing outcomes, fix the decision, primary contrast, simple and strongest
  relevant baselines, useful effect, tolerable harm, budget and stopping rule.
  Identify data, code, environment, parameters and seeds. Use only information
  available at decision time, including versions, eligibility and label delays.
  Keep tuning separate. After exploration confirm on untouched data without retuning.
  Account for multiple comparisons or label findings exploratory.
- For generalisation, estimate precision or power from pilot differences paired
  where possible. Count independent units, allowing for clusters and time dependence.
  Choose enough complete comparable cycles for the required precision, including
  weekdays, seasonality, promotions and maturation. No fixed day count. If the pilot
  is weak, bound the claim. Show uncertainty, segments, repeats and sensitivity to
  the largest group or day. Distinguish errors from real extremes. Show raw results
  alongside justified exclusions.
- For a material recommendation either way, include **corp evidence review** in
  the pending review when possible. For a standalone decision use a fresh independent
  reviewer. Reconstruct the decisive example or number from primary inputs. Report
  scope, formula, baseline, coverage, cost, limitations and supported conclusion.
  Separate local doubles, microbenchmarks, platform execution and user impact.
  Keep drafts private.
