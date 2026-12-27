# Field Service Schedule Recovery

A technician drops out at lunchtime. Who can still reach the customer,
finish the job and get back before the shift ends?

> [!TIP]
> **[Open the dispatch board](#open-the-dispatch-board)** and choose
> **Start walkthrough** to try three dispatch decisions offline.
> You can also [try a one-minute dispatch decision](cases/task-1181/README.md).

## Open the dispatch board

[Install the local application](docs/install.md) to run `field-service-board`
from any directory, approve simulated changes and reopen them after a restart.
The installed app includes the examples and runs offline.

For a quick preview from the repository root, use Python 3.10 or later.
Use `python3` if that is the Python command on your system.

```sh
python -m planner.board
```

The command opens `dist/board.html` with two [offline simulations](docs/team-day.md#read-the-dispatch-board).
This standalone page is for previews. It needs JavaScript but no server,
packages or model.
Use `python -m planner.board --no-open` to build it without launching it.

### Try the walkthrough

Choose **Start walkthrough** on the original day in either version.
Try both choices in a case, then select **Next case**. The map, visit
details and team schedule follow your selection.

| Case | Decision |
| --- | --- |
| Clinic | Try finishing the Mill repair at 13:00 and 13:01. Can technician 14 still reach the locked appointment? |
| Hall | [Compare two replacements](docs/recovery.md). Which one keeps the Pool visit on time? |
| Market | Both visits need a motor technician. Which customer still needs a new appointment? |

Choose **Summary** to open any case in the simulator for further review.
**Done** or **Escape** returns to the day and visit you started with.
The walkthrough saves nothing. Choose **Reset** after a disruption to
see **Start walkthrough** again.

The planner calculates schedules locally when it builds the board.
The [AI comparison](docs/report-results.md) in the summary reports a
separate recorded test. No AI model runs during the walkthrough.

### Save and reopen a simulated decision

Run `field-service-board` after installation or start local mode from
the repository root with this command.

```sh
python -m planner.board --local
```

Choose **Hall repair → Absence → Option 1**, then **Approve option 1**.
The board rechecks the plan and marks approved changes on the map and
schedule. The terminal prints the [decision folder](docs/install.md#where-files-go).
No one is dispatched or contacted. Keep the terminal open while using
the board. Press **Ctrl+C** there to stop it.

Run the same command again. Select **Saved decisions**, open **Hall repair**
and switch between **Original day** and **Approved plan**. The map and
schedule show the same visit in both views.
[Review saved changes and uncovered work](docs/decisions.md#reopen-on-the-board).

## Open the interactive timeline

To try a delay for a single visit, run this command from the same directory.

```sh
python -m planner.timeline
```

Select **Tech 57** in the simulated pump repair. Choose **Last departure
12:55** and check the service time. The work finishes exactly at 14:00.
Press **+** to add one minute. Now nobody can keep the appointment.
Switch to **Task 1181** to see how a return trip can rule out a
replacement even when the customer is served on time.

The command builds `dist/timeline.html` and opens it in your browser.
Use `python -m planner.timeline --no-open` to build the file without
launching it. The page works offline with JavaScript enabled. No server,
packages, accounts or model downloads are required.

## Compare replacements offline

The one-visit planner checks skills, free time, shifts, the customer window
and both drives. It shows when each technician can leave and explains
who cannot cover the visit. It makes no assignment and approves no overtime.

Run the same **simulated pump repair** from the command line.

```sh
python -m planner cases/pump-repair.json
python -m planner cases/pump-repair.json --earliest 12:56
```

The nearest qualified technician would need **10 minutes of overtime**.
Two others can cover the job. At 12:56 the last option has just closed.
[See the departure ranges and try your own simulation](docs/planner.md).

## See how a delay affects the next visits

Technician 14 is still working at the Mill. Can they make a locked
13:15 appointment at the Clinic and get back before shift end?

```sh
python -m planner.day cases/team-day.json --overrun V101 13:25
```

Compare the planned and forecast times for six visits. Try a finish
of **13:00** and then **13:01** to see when the locked start first slips.
[Explore the simulated team day and try an absence](docs/team-day.md).

## Find a recovery plan

Technician 11 is absent. Who can cover the Hall repair without moving
the locked Gate appointment?

```sh
python -m planner.day cases/hall-repair.json --absent 11 --recover
```

Both options keep all four visits. Sending technician 33 changes just
one appointment. Sending 22 saves five driving minutes but also delays
the Pool visit. [Compare the options and see how they rank](docs/recovery.md).

Across six simulated incidents with usable plans on both sides, recovery
kept **14 of 19 visits** within regular shifts. Keeping original times
and technicians preserved **10 of 19**. Four other incidents blocked
both approaches. [See which visits fit and which commitments failed](docs/disruption-results.md).

## Would five minutes of overtime save a visit?

With technician 7 absent, two repairs need rescheduling. Compare the
regular shifts with possible overtime for technicians 42 and 56.

```sh
python -m planner.day cases/late-repairs.json --absent 7 --recover --consider-overtime 42 10 --consider-overtime 56 15
```

Five extra minutes would cover the Hall repair. Another twelve would
cover the Pool visit. The simulation exits with code 1 because regular
shifts leave two visits uncovered. [Try smaller limits](docs/overtime.md).

## Check a proposed change

Move the Market repair to technician 38 while keeping the Clinic
appointment locked. Check the revised plan against the original day.

```sh
python -m planner.day cases/team-day.json --overrun V101 13:00 --check cases/move-market.json
```

The proposal passes at 13:00. Change the finish to **13:01** and the
checker shows why the Clinic appointment is unreachable.
[Check coverage, travel and overtime](docs/check-schedule.md).

## Approve a recovery and reopen it

After reviewing the Market proposal above, save a local simulation with
the 13:00 finish. Reopen it to see each visit before and after the change.

```sh
python -m planner.day cases/team-day.json --overrun V101 13:00 --approve cases/move-market.json local/market.json
python -m planner.day local/market.json --reopen
```

Approval rechecks the proposal. Repeat the command with the same decision
path to retrieve the original approval. A different choice at that path
reports a conflict. No technician is dispatched and no customer is contacted.
[Select a recovery option, authorize overtime or keep work open](docs/decisions.md).

## How well did the rules and the AI agent interpret updates?

Simple rules gave a fully correct answer on **8 of 12** simulated
technician reports. The local AI agent did so on **2 of 12**. The rules
flagged all four reports that needed clarification and sent four clear
reports to the dispatcher unnecessarily.
[Compare the decisions and response times](docs/report-results.md).

In a separate test, the rules read **7 of 10** updates correctly.
They missed a correction and marked a technician absent for the day.
Have a dispatcher confirm availability changes.
[Review the reports and the mistakes](docs/disruption-results.md#reading-technician-updates).

## Check the reference case and run the tests

[Task 1181](cases/task-1181/README.md#source) uses published scheduling
data and a simulated absence. Its independent calculation shows why only
technician 593 can leave at 12:40 and return by 15:30.

```sh
python scripts/verify_case.py
python scripts/verify_case.py --depart 12:42
python -m unittest discover -s tests -v
```

CI also exercises both standalone pages, local approval and reopening in Chrome.
It installs the application in a fresh environment, compares both previews
and [checks every recovery option](docs/roadmap.md#installed-board-verification)
in temporary decision folders. A separate check reopens a saved approval
after a restart outside the repository. To repeat the Chrome checks, run
the following commands. Replace `google-chrome` with the path to a
Chrome executable that supports `--dump-dom` if needed.

```sh
python -m planner.board --no-open
python tests/check_board.py google-chrome
python -m planner.timeline --no-open
python tests/check_timeline.py google-chrome
```

After building both pages, use the [installed environment](docs/install.md)
to run `python -I tests/check_install.py -v`. The process restart check
uses a Linux terminal interrupt. On Windows, follow the
[restart instructions](docs/install.md#launch-and-restart) to check that step.

The [local release](docs/roadmap.md) covers the dispatch board,
multi-visit scheduling and the evaluation of a local AI agent.
The [report comparison protocol](docs/report-comparison.md) defines how
to test a local agent against simple rules. Run `python -m evaluation`
to check the simulated inputs without starting a model.
The [local runner guide](docs/evaluation-runner.md) shows how to practice
on a separate visit and review the saved outcomes.

The [disruption evaluation](docs/disruption-protocol.md) separates
schedule recovery from reading technician updates. Run
`python -m unittest discover -s tests -p test_disruption_results.py`
to check the saved outcomes offline without repeating the trials.
[Practice with separate examples](docs/disruption-runner.md) to see how
missed visits, overtime requests and incorrect readings are recorded.
