# First local release

A dispatcher needs to recover the rest of one working day after an absence
or a visit that runs late. The release should let them compare alternatives,
see the impact on customers and approve a revised schedule in a local
simulation. It will cover one team and a known table of travel times.

## 1. Find a replacement for one visit

Start with [Task 1181](../cases/task-1181/README.md). Extend the fixed
example to accept availability, skills, shifts, travel in each direction
and a customer window. Compare the nearest qualified technician with the
set of feasible replacements. Explain each exclusion. Show the decision
on a first graphical timeline.

The application gathers required facts before asking an optional local
AI agent to interpret a disruption report. Give it read-only tools to
inspect conflicts and explore alternatives. Require evidence for each
interpretation. Ask the dispatcher when the report is ambiguous.

**Acceptance** — Reproduce the reference times, check exact boundaries
and show a clear outcome when nobody fits. Compare a live local agent with
simple rules on a fixed set of reports. Record errors, referrals, latency
and tool failures. Keep the scheduling checks usable without a model.

The [one-visit planner](planner.md) and [interactive timeline](../README.md#open-the-interactive-timeline)
run offline. The [12-report comparison](report-results.md) favored
simple rules with dispatcher review. The agent remains an evaluation
option only.

## 2. Recover the rest of the day

Handle multiple jobs, occupied technicians and locked appointments.
Compare moving work, requesting overtime and rescheduling an uncovered
visit. Protect locked commitments, then maximize visits kept and minimize
disruption and travel. Show any impossible commitment explicitly.

An independent check must reject overlaps, missing skills, invalid travel
or customer windows and unapproved overtime. Recheck the schedule when a
dispatcher approves it. Save the decision locally with its before and
after states.

**Acceptance** — Compare the planner with exhaustive results on small
schedules. Test conflicting changes, duplicate approvals and reopening
a saved decision. Evaluate on separate, previously unseen disruptions.
Report missed commitments and incorrect interpretations alongside successes.

The [exhaustive comparison](recovery-verification.md) covers 219 small
simulated scenarios. The [approval walkthrough](decisions.md) covers
independent checks, retries, conflicts and reopening a saved decision.
The [separate evaluation](disruption-results.md) reports all ten new
incidents and ten technician updates. Recovery kept four more visits
across six comparable cases. One missed correction shows why a
dispatcher should confirm availability changes.

## 3. Deliver the dispatch board

Link a route map to technician timelines, qualifications, current workload
and outstanding visits. Label schematic locations where the data provides
only travel times. Let a dispatcher simulate an absence or overrun, inspect
the investigation, compare plans and approve one. Make the changes visible
on the same board.

**Acceptance** — Verify the installed application from a fresh checkout,
including keyboard use and recovery after restart. Provide a short
interactive walkthrough of several cases, checked at desktop and phone
widths. Distinguish recorded AI results from live calculations. Make the
examples reproducible offline.

Live dispatch, customer messaging, traffic feeds and payroll changes are
outside this release.
