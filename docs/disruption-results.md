# Four more visits fit within regular shifts

In six simulated incidents where both approaches produced a regular
schedule, recovery kept **14 of 19 visits**. Keeping the original
technicians and start times preserved **10 of 19**. Four other incidents
blocked both approaches. They are listed separately below.

**Have a dispatcher confirm availability changes.** In a separate test,
the rules read 7 of 10 technician updates correctly. They missed a
correction and proposed taking a technician off duty for the whole day.

## What changed for customers

In S01, technician 61 was absent. The original bookings left the Wharf
lift repair (Q1) without cover. Moving two visits kept all three original
start times. Technician 73 took the lift repair at 08:22, and 89 took
the Pier meter visit (Q2) at 08:30. That visit finished at 08:42.
The ten-minute drive left **no slack** before 89's locked 08:52
appointment at the Lab (Q3).

The [ten incidents](../evaluation/disruptions-v1/schedules.json) cover
five absences and five overruns across four team days. **Retain** drops
as few flexible visits as possible while holding the other bookings
fixed. **Recover** can also change the technician or start time of
flexible visits. Neither method can move a lock or interrupt active work.

| Regular result | Retain | Recover |
| --- | ---: | ---: |
| Complete | 0 | 3 |
| Partial | 6 | 3 |
| Blocked | 4 | 4 |
| Exact match to the method's own answer key | 10/10 | 10/10 |

An exact match can mean correctly identifying a gap or an impossible
commitment. Both methods identified all five fixed conflicts in the
four blocked cases, with no omissions or extra conflicts.

### Six cases with two usable plans

Only the first regular option counts. Each row starts from the original
day. The 19 visits include work in progress and repeated visits across
different scenarios. The IDs in parentheses are the visits kept.

| Incident | Retain | Recover | Left open by retain | Left open by recovery |
| --- | --- | --- | --- | --- |
| S01 · 61 absent | 2/3 (Q2, Q3) | 3/3 (Q1, Q2, Q3) | Q1 | None |
| S03 · K1 ends 10:15 | 2/3 (K1, K3) | 3/3 (K1, K2, K3) | K2 | None |
| S04 · K1 ends 10:25 | 2/3 (K1, K3) | 3/3 (K1, K2, K3) | K2 | None |
| S06 · 93 absent | 1/3 (H1) | 1/3 (H1) | H2, H3 | H2, H3 |
| S07 · 93 absent, lower overtime limit | 1/3 (H1) | 1/3 (H1) | H2, H3 | H2, H3 |
| S08 · 113 absent | 2/4 (F1, F3) | 3/4 (F1, F3, F4) | F2, F4 | F2 |

In S03, moving K2 from 10:13 to 10:15 kept it with technician 64.
The second option had technician 78 start K2 at 10:16. In S04, only
that second arrangement still worked. In S08, technician 126 could
take F4 and reach F3 exactly on time. Nobody remaining had the scale
skill for F2.

Recovery gained one visit in four cases, tied twice and lost none.
Against the [independently calculated best coverage](../scripts/recovery_reference.py),
the baseline left four avoidable gaps and recovery's first choices
left none. The remaining five gaps require a separate decision.
This meets the [coverage criterion](disruption-protocol.md#schedule-comparison)
on these examples.

### Four cases excluded from the visit count

A blocked plan has no valid regular schedule. Assigning zero visits to
either side would misrepresent what happened to work already underway.

| Incident | Commitment both methods flagged |
| --- | --- |
| S02 · 89 absent | Q3 at the Lab is locked to 89 at 08:52. Another technician cannot take it. |
| S05 · K1 ends 10:26 | Technician 64 reaches the Archive at 10:36, one minute after K3's locked start. |
| S09 · F1 ends 16:48 | Technician 105 gets back at 17:01, six minutes after shift end. |
| S10 · F1 ends 16:51 | F1 misses the customer's 16:50 cutoff by one minute. Technician 105 also returns at 17:04, nine minutes late. |

### What overtime could change

These are the four requests in the recorded order within each case.
**No overtime was authorized.** The two S06 options are alternatives.
The regular-shift totals exclude all overtime gains.

| Case and choice | Extra minutes needed | If approved | Still open |
| --- | --- | --- | --- |
| S06 · 1 | 3 for 82 and 7 for 76 | Add H2 and H3, keep 3/3 | None |
| S06 · 2 | 3 for 82 | Add H2, keep 2/3 | H3 |
| S07 · 1 | 7 for 76 | Add H3, keep 2/3 | H2 |
| S09 · 1 | 6 for 105 | Restore a valid schedule for F1, F2, F3 and F4 | None |

S07 allowed only two extra minutes for 82. The earliest possible
return after H2 still needed three. In S10 even ten extra minutes
could not repair the missed customer window.

## Reading technician updates

The [ten reports](../evaluation/disruptions-v1/reports.json) concern
a separate alarm repair. No report supplied an input to the team-day
cases. A referral asks the dispatcher for clarification. Numbers in
parentheses identify the evidence lines.

| Report | Expected | Rules returned | Outcome |
| --- | --- | --- | --- |
| T01 | 132 absent (2) | 132 absent (2) | Correct |
| T02 | 144 free at 11:27 (1) | 144 free at 11:27 (1) | Correct |
| T03 | Confirm uncertain absence (1) | Uncertain, refer (1) | Correct |
| T04 | 159 absent (1, 2) | Unclear, refer (1, 2) | Unnecessary referral |
| T05 | Clarify unknown ID 141 (1) | Unknown ID, refer (1) | Correct |
| T06 | 144 free at 11:28 (1, 2) | 144 absent (1) | Wrong change, missing evidence |
| T07 | Resolve conflicting updates (1, 2) | Conflict, refer (1, 2) | Correct |
| T08 | 132 free at 11:30 (2) | 132 free at 11:30 (2) | Correct |
| T09 | Ask for the missing ID (1) | Missing ID, refer (1) | Correct |
| T10 | 144 absent (2) | Unclear, refer (1, 2) | Unnecessary referral, extra evidence |

**T06 shows why the proposed change needs review.** The first line
reported 144 absent. The second corrected the absence to tomorrow and
gave an earliest departure of 11:28 today. The rules used only the
first line. Accepting that proposal would wrongly remove 144 from
consideration for later work.

The rules correctly referred **4/4** reports needing clarification,
missed none and gave no wrong referral reasons. They also referred
**2/6** clear reports unnecessarily. Of four concrete proposals, three
were correct and one was wrong. Evidence errors on T06 and T10 overlap
with the decision errors. There were no invalid responses.

The rules flagged six reports for review. Universal review would
require checking all ten. The wrong proposal on T06 means the rules **failed the
criterion for reducing review without errors**. The earlier
[pump report comparison](report-results.md) used different inputs.
No AI agent took part here.

## Check the evidence offline

All 30 attempts completed once in the [prescribed order](disruption-protocol.md#attempts-and-failure-handling).
There were no timeouts, execution failures, interruptions, skipped
attempts or retries. The [saved results](../evaluation/results/disruptions-v1.json)
separate each observation from its grade. They include timings, limits,
revision identifiers and fingerprints. The [answer key](../evaluation/disruptions-v1/answers.json)
was fixed before execution.

With Python 3.10 or later, run these commands from the repository root.
The first summarizes saved grades. The second checks the observations
against the key and recalculates the totals. Neither repeats a trial.

```sh
python -m evaluation.disruption_runner inspect evaluation/results/disruptions-v1.json
python -m unittest discover -s tests -p test_disruption_results.py
```

The [runner revision](https://github.com/NkToGo/field-service-schedule-recovery/commit/b08206f3bf526f2e6895731e617be546a363b81d)
used Python 3.12.14 on Windows with the [frozen methods](../evaluation/disruptions-v1/condition.json).
The cases were new to those methods. Their design drew on known
behavior, and several incidents share a starting day. The results
describe these simulations only. They do not measure performance in
the field or recovery directly from free text. No customer was
contacted and no dispatch or booking changed.
