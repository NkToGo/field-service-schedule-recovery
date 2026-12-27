# Field Service Schedule Recovery

When a technician calls in sick or a repair runs late, see who can still make each appointment.

> [!TIP]
> [![Try it yourself Interactive Demo](docs/interactive-demo.svg)](https://nktogo.github.io/field-service-schedule-recovery/)
>
> **3 interactive cases · No&nbsp;installation · No&nbsp;sign-in**<br>
> Pick a replacement, try a one-minute delay or find the repair that needs
> a new appointment.

The demo uses simulated visits. You can try every option without saving
changes or contacting anyone.

[Example repair](docs/recovery.md) · [Build and test](#build-and-test) · [User guide](docs/install.md)

## What it does

1. **Report a change.** Mark a technician absent or enter a new finish time
   for a repair.
2. **Compare plans.** See who has the right skills and enough time to drive
   there, finish the job and get back before the shift ends.
3. **Choose a plan.** Check which visits move and which still need cover.
   In the local app, you can approve a simulated plan and reopen it later.

The dispatch board works offline with [two example days](docs/team-day.md#read-the-dispatch-board).
It flags missed appointments and late returns even when the repair
itself fits the customer’s time window.

<picture>
  <source media="(max-width: 640px)" srcset="docs/workflow-phone.svg">
  <img src="docs/workflow.svg" alt="Tech 11 is absent. Tech 22 can start the Hall repair at 13:00 and save five minutes of driving, but the Pool visit moves to 13:45. Tech 33 starts at 13:10 and keeps the Pool at 13:40. Both plans cover all four visits without overtime.">
</picture>

## Build and test

Use Python 3.10 or later. Run these commands from the repository root.
No extra packages, account or AI model are required.

```sh
python -m planner.board
python -m unittest discover -s tests -v
python -m scripts.build_demo
```

The first command opens the dispatch board in your browser. The tests run
offline. The last command builds `dist/walkthrough.html` so you can try
the three demo cases offline with JavaScript enabled.

## Documentation

- [Install the app](docs/install.md) and [save or reopen a plan](docs/decisions.md)
- [Try the board, timeline and command-line examples](docs/examples.md)
- [Check a proposed schedule](docs/check-schedule.md) or [compare overtime options](docs/overtime.md)
- [Try a scheduling case based on published data](cases/task-1181/README.md)
- [See the recovery results](docs/disruption-results.md) and [compare rules with a local AI model](docs/report-results.md)
- [Scope and limitations](docs/roadmap.md)
