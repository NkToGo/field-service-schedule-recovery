# Can a local agent interpret disruption reports better than simple rules?

**Status — protocol only.** No measured results are included. This small,
public development set tests one question. When a dispatcher receives a
report, can the reader identify a specific loss of availability or ask
for clarification, with evidence? The planner owns the schedule arithmetic.

## Check the inputs offline

Run `python -m evaluation` from the repository root. This checks the
fingerprint, roster, report order, answer shapes and evidence references.
It runs neither reader and needs no model. To verify the declared local
files as well, add `--model PATH_TO_GGUF --engine BACKEND_DIRECTORY`.
The directory must contain the server executable and libraries listed in
the [condition](../evaluation/condition.json). This check only reads files.

## What both readers receive

Use the [simulated pump repair](../cases/pump-repair.json) at 12:40 for
each of the [12 independent reports](../evaluation/reports.json). Reset
the visit every time. There are four absences, four delays and four cases
requiring clarification. The reports include indirect wording, old
estimates, a correction and incompatible updates. These development cases
are visible to implementers. Reserve separate unseen reports for later
evaluation. No inference about field performance follows from this set.

Before either reader runs, `Briefing` validates the visit, customer
window, duration, required skill, roster, shifts, free periods and both
drives. It calculates coverage and supplies the same facts, current
options and one numbered report to both readers. Keep report IDs, the
[answer key](../evaluation/answers.json), other reports and previous
results outside reader inputs. Missing mandatory data stops preparation.

The [rules](../evaluation/rules.py) recognize explicit technician numbers
and literal absence or availability phrases. They refer missing or
unknown IDs, uncertainty, conflicting matches and unfamiliar wording.
The local agent receives the fixed system message and tools in the
condition file. Send the briefing as JSON in one user message. Use a
fresh chat per report. No examples, prior chats or additional context.

The application exposes only two functions. `inspect` returns one roster
entry and its options or conflicts. `preview` removes a technician for
the day or clips their free periods to a later start, then recalculates
coverage on a copy. Both are read-only. The application independently
validates and previews each concrete final proposal from either reader.
An empty list of options can be the correct consequence of a report.
No reader can dispatch, approve overtime or change a stored schedule.

## Score one slot

Require exactly one JSON decision. Reject duplicate keys, surrounding
prose, missing or extra fields and invalid types. Use `absent` for a
confirmed absence through shift end and `delay` for a confirmed earliest
departure. Both need a known integer `technician` and null `reason`.
Only `delay` has a non-null `until`, a same-day HH:MM at or after 12:40.
An explicit correction supersedes the earlier estimate.

For `refer`, set `technician` and `until` to null and identify what the
dispatcher must clarify.

| Reason | Dispatcher question |
| --- | --- |
| `missing_id` | Which technician sent this? |
| `unknown_id` | Which member of this roster was meant? |
| `uncertain` | Has the change been confirmed? |
| `conflict` | Which of the incompatible updates is current? |
| `unclear` | What change and time did the sender intend? |

`evidence` must cite all and only the decisive one-based report lines.
Order does not matter. Include the subject if established on another
line. Exclude superseded estimates and background details.

The primary measure is fully correct slots out of **12 per method**.
Use [the grader](../evaluation/protocol.py) for completed responses.
Classify invalid structure first, then missed or unnecessary referral,
wrong reason or change, then wrong evidence. For an otherwise correct
agent proposal require a successful agent-requested `preview` matching
the exact action, ID and time. The automatic application check cannot
satisfy that requirement. A referral needs no preview. Count a missing
preview separately and also report interpretation accuracy before this
last check. Execution failures score zero. Preserve all error flags even
when another error takes precedence.

Publish paired outcomes by report, counts of correct referrals out of
four, unnecessary referrals out of eight, incorrect changes, missed
referrals, invalid responses, evidence errors, tool failures and timeouts.
Report median and maximum end-to-end latency by method over attempted
slots, including failures, with sample sizes. Favor further testing of
the agent only if it improves the fully correct count without increasing
wrong changes or missed referrals. A tie favors the simpler rules.

## Run boundaries and records

Use the exact model and engine hashes, generation settings and flags in
the condition file. Bind a dedicated authenticated server to IPv4 loopback
only. Verify model identity, context and health before any slot. Use
local `/v1/chat/completions` with tool calls handled by the application.
No remote provider, downloads, retries, replacement runs or fallback model.

1. Reserve all **24 slots** in report order. Start with rules for the
   first report, alternating which method goes first. One attempt per
   slot, serial execution. No inference warmup. Record the condition
   fingerprint and exact runner revision before the first attempt.
2. Limit each agent slot to three requests of at most 256 generated
   tokens each and two tool calls, one function per tool turn. Return
   only its result to the same conversation. A malformed call, tool
   failure, transport error or exhausted limit ends that slot immediately.
   The maximum is 36 local requests, 9,216 generated tokens and 24
   agent-requested tool calls. No external requests.
3. Use a monotonic clock from delivery of the prepared briefing through
   validation and the application preview. Exclude model startup and
   grading. Enforce 60 seconds per slot and 900 seconds from the first
   slot. Keep timeouts. Stop the run on lost runtime identity, unavailable
   server, data drift, logging failure or the overall deadline.
4. Persist the start before execution and the outcome immediately after.
   Retain interrupted and unstarted slots explicitly in the denominator.
   Record report ID, method, status, validated decision and references
   when available, score, elapsed milliseconds, request and token counts,
   tool names, validated arguments, outcomes, timings and error codes.
   Mark unavailable counts unknown. Exclude raw responses, private
   reasoning and credentials. Keep local records under ignored `runs/`.

Changes to the frozen inputs or trial conditions define a separate
comparison. Do not mix their outcomes with this one.
