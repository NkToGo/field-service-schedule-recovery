# Reading technician updates at 12:40

**The rules led on these pump repair updates.** Simple
rules gave a fully correct answer on **8 of 12** simulated updates.
The local agent did so on **2 of 12**. The rules asked for help on four
clear updates and identified all four that genuinely needed clarification.

On [ten later reports](disruption-results.md#reading-technician-updates),
the rules missed a correction and proposed a full-day absence in error.
Have a dispatcher confirm changes, including reports the rules consider clear.

The [protocol](report-comparison.md) favors further testing of the agent
only if it gets more reports fully right without increasing wrong changes
or missed referrals. This agent fell short on accuracy and missed a
referral. These public development cases cannot establish performance on
unseen reports or in the field.

## What mattered for dispatch

**A valid schedule can still concern the wrong person.** R06 said that
technician 76 was delayed until 12:50. There is no 76 on the roster. The
rules asked for identification. The agent previewed and proposed a delay
for 34 instead. The planner could check coverage for 34, but the message
gave no basis for changing 34's availability. Neither reader could apply
a change.

**The agent caught two delays the rules missed.** In R04 it extracted
the earliest departure from indirect wording. In R11 it used the corrected
time of 12:56, one minute past 57's last feasible departure. The rules
referred both to the dispatcher. The agent also read R02 and R07 correctly
but skipped the required preview. The application's independent check
earns no credit for the agent.

## Paired outcomes

Each row starts with a fresh copy of the [pump repair](../cases/pump-repair.json).
Compare the [numbered reports](../evaluation/reports.json) with the
[answer key](../evaluation/answers.json). A referral asks the dispatcher
to clarify the report before changing availability.

| Report | Expected interpretation | Rules | Local agent |
| --- | --- | --- | --- |
| R01 | 34 absent | Correct | Invalid response |
| R02 | 57 delayed until 12:55 | Correct | Missing preview |
| R03 | Confirm whether 34 is unavailable | Correct | Invalid response |
| R04 | 34 delayed until 12:46 | Unnecessary referral, extra evidence | Correct |
| R05 | 57 absent | Correct | Invalid response |
| R06 | Clarify unknown ID 76 | Correct | Missed referral, proposed delay for 34 until 12:50 |
| R07 | 34 delayed until 12:45 | Correct | Missing preview |
| R08 | Clarify conflicting updates | Correct | Invalid response |
| R09 | 21 absent | Unnecessary referral | Invalid response |
| R10 | Ask for the missing ID | Correct | Malformed tool call |
| R11 | 57 delayed until 12:56 | Unnecessary referral, extra evidence | Correct |
| R12 | 34 absent | Unnecessary referral | Invalid response |

## Scores and timing

| Measure | Rules | Local agent |
| --- | ---: | ---: |
| Fully correct | 8/12 | 2/12 |
| Correct interpretation and evidence before the preview requirement | 8/12 | 4/12 |
| Correct referrals | 4/4 | 0/4 |
| Unnecessary referrals | 4/8 | 0/8 |
| Wrong change when a change was required | 0 | 0 |
| Missed referrals | 0 | 1 |
| Wrong referral reason | 0 | 0 |
| Invalid responses | 0 | 6 |
| Evidence errors | 2 | 0 |
| Missing required previews | 0 | 2 |
| Tool failures | 0 | 1 |
| Timeouts | 0 | 0 |
| Failed attempts | 0 | 7 |
| Interrupted or unstarted slots | 0 | 0 |
| Timed attempts, including failures | 12 | 12 |
| Median latency | 0.041 ms | 1,189.339 ms |
| Maximum latency | 0.356 ms | 2,090.433 ms |

Counts overlap. On R04 and R11 the rules cited both lines when only
line 2 was decisive. R06 counts as a missed referral because the correct
action was to ask for clarification. Of the other three reports needing
clarification, two produced invalid responses and one a malformed tool
call. All seven failed agent attempts scored zero. The failure codes
cannot establish why the model produced invalid output.

## Check the evidence offline

The [24 recorded outcomes](../evaluation/results/pump-reports-v1.json)
include validated decisions, evidence lines, error flags, individual
latencies and request counts in execution order. For an agent proposal,
`preview_match` records whether a successful agent preview matched the
exact change. It is null when that check does not apply. Failed attempts
have no validated decision. The extract excludes raw replies and traces.

From the repository root, verify the recorded scores and totals without
starting a model or repeating a trial.

```sh
python -m unittest discover -s tests -p test_report_results.py
```

The [runner revision](https://github.com/NkToGo/field-service-schedule-recovery/commit/1a68f5eeb291f9e4d14bb162228a64fd017ba97b)
used the frozen [pump-reports-v1 condition](../evaluation/condition.json)
with Qwen3-4B-Instruct-2507 Q6_K on Windows, Python 3.12.14 and an RTX 5070
Laptop GPU. The run used 26 of 36 local requests and 886 of 9,216 generated
tokens. The runner executed 11 inspections and 3 previews for the agent
and rejected one malformed call before execution. The application
separately previewed all nine structurally valid change proposals.

Each reader had one attempt per report, alternating which went first.
There was no warmup or retry. Latency covers interpretation, validation
and the application preview, excluding startup and grading. These timings
describe this machine and run. See the [runner guide](evaluation-runner.md)
for the execution and recording procedure.
