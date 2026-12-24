"""Inspect, recover and approve the rest of a simulated team day."""

import argparse
import json
from pathlib import Path

from .. import clock
from ..__main__ import _unique_fields
from ..inputs import _time
from . import Day, ProjectedVisit, Route, forecast, parse_day
from .check import Check, check
from .decision import ApprovalConflict, Decision, Rejected, approve, export_proposal, reopen
from .recovery import Option, Recovery, recover


def _impact(stop: ProjectedVisit) -> str:
    if stop.start is None:
        return "LOCK CONFLICT, no cover" if stop.missed_lock else "needs cover"

    effects = []
    if stop.missed_lock:
        effects.append("LOCK CONFLICT")
    if stop.start > stop.visit.start:
        effects.append(f"start {stop.start - stop.visit.start} min late")
    if stop.finish > stop.visit.finish and stop.start == stop.visit.start:
        effects.append(f"overrun {stop.finish - stop.visit.finish} min")
    if stop.past_window:
        effects.append(f"{stop.past_window} min past customer window")
    return ", ".join(effects) or "on time"


def display(day: Day, routes: tuple[Route, ...]):
    print(f"Simulated team day | {clock(day.now)} | original assignments and visit order")
    for route in routes:
        tech = route.technician
        state = "absent" if route.ready is None else f"ready at {tech.location} {clock(route.ready)}"
        print(f"\nTech {tech.id} | shift {clock(tech.shift[0])}-{clock(tech.shift[1])} | {state}")
        print("  Visit    Site          Planned      Forecast     Commitment    Impact")
        for stop in route.visits:
            v = stop.visit
            commitment = "locked" if v.locked else "flexible"
            if v.start < day.now:
                commitment = "in progress"
            planned = f"{clock(v.start)}-{clock(v.finish)}"
            projected = "uncovered" if stop.start is None else f"{clock(stop.start)}-{clock(stop.finish)}"
            print(f"  {v.id:8} {v.location:13} {planned:12} {projected:12} {commitment:13} {_impact(stop)}")
        if route.back is not None:
            extra = f" | {route.overtime} min overtime required" if route.overtime else ""
            print(f"  Return to {day.depot} {clock(route.back)}{extra}")
    print("\nForecast only. No assignments changed. No overtime approved.")


def _changes(day: Day, result: Check, *, reschedule=False):
    sites = {v.id: v.location for v in day.visits}
    for move in result.changes:
        print(f"  {move.visit} proposed | Tech {move.before.technician} at {clock(move.before.start)}"
              f" -> Tech {move.proposed.technician} at {clock(move.proposed.start)} | {sites[move.visit]}")
    for name in result.uncovered:
        action = " | needs rescheduling" if reschedule else ""
        print(f"  {name} uncovered | {sites[name]}{action}")


def _issues(issues):
    for issue in issues:
        target = f" {issue.visit}" if issue.visit else ""
        if issue.locked:
            target += " [LOCKED]"
        print(f"  Tech {issue.technician}{target} | {issue.code} | {issue.detail}")


def display_check(day: Day, result: Check):
    print(f"Simulated proposal | {clock(day.now)} | {result.status.upper()}")
    _changes(day, result)
    _issues(result.issues)
    if not result.issues:
        for trip in result.returns:
            print(f"  Tech {trip.technician} | return to {day.depot} {clock(trip.back)} | "
                  f"overtime {trip.overtime} min of {trip.limit} min allowed")
    print("Check only. No assignments changed. No overtime approved.")


def _show_option(day: Day, option: Option, label: str):
    plan, review = option.plan, option.review
    print(f"\n{label} | {len(plan.stops)}/{len(day.visits)} visits covered"
          f" | {plan.changed} changed | {plan.start_change_minutes} min of start changes"
          f" | {plan.drive_minutes} min driving")
    _changes(day, review, reschedule=True)
    if plan.stops and not review.changes:
        print("  All covered visits keep their technician and start.")
    on_time = [f"Tech {r.technician} at {clock(r.back)}" for r in review.returns if not r.overtime]
    if on_time:
        print("  Depot returns | " + " | ".join(on_time))
    for trip in review.returns:
        if trip.overtime:
            print(f"  Tech {trip.technician} needs {trip.overtime} min"
                  f" | shift ends {clock(trip.back - trip.overtime)} | back {clock(trip.back)}")


def _show_requests(day: Day, recovery: Recovery, caps: dict[int, int]):
    print("\nOvertime comparison | " + " | ".join(
        f"Tech {number} up to {cap} min" for number, cap in sorted(caps.items())
    ))
    if not recovery.requests:
        if not recovery.options:
            print("  Fixed commitments still cannot be met within these limits.")
        elif recovery.options[0].review.uncovered:
            print("  No additional visits fit within these limits.")
        else:
            print("  Regular shifts already cover all visits.")
        return

    for index, option in enumerate(recovery.requests, 1):
        minutes = sum(option.overtime_needed.values())
        _show_option(day, option, f"Request {index} IF APPROVED | {minutes} min total overtime")
        if recovery.options:
            before = recovery.options[0].review.uncovered
            after = option.review.uncovered
            added = [name for name in before if name not in after]
            lost = [name for name in after if name not in before]
            print(f"  Compared with regular option 1 | net gain {len(before) - len(after)}"
                  f" | newly covered {', '.join(added)}")
            if lost:
                print(f"  Newly uncovered | {', '.join(lost)}")
        else:
            print("  Restores a plan that keeps all fixed commitments.")


def _event(absent, overrun):
    return f"Tech {absent} absent" if absent is not None else f"{overrun[0]} ends at {overrun[1]}"


def display_recovery(day: Day, recovery: Recovery, absent, overrun, caps):
    event = _event(absent, overrun)
    print(f"Simulated recovery | {clock(day.now)} | {event} | regular shifts")
    if not recovery.options:
        print("BLOCKED | No plan keeps all commitments within shift.")
        if absent is not None:
            print("  Visits without their original technician | " +
                  ", ".join(v.id for v in day.route(absent)))
        print("  Checking locked and in-progress visits alone")
        _issues(recovery.conflicts)
    for index, option in enumerate(recovery.options, 1):
        _show_option(day, option, f"{index}. {option.review.status.upper()}")
    if caps:
        _show_requests(day, recovery, caps)
    print("\nNo assignments changed. No overtime approved.")


def display_decision(decision: Decision, path: Path, action: str):
    day, review = decision.before, decision.review
    event = _event(decision.absent, decision.overrun)
    print(f"{action} simulated approval | {path} | {decision.approved_at}")
    print(f"Snapshot {clock(day.now)} | {event} | {review.status.upper()}")
    print("Visit | Site | Before -> After")
    assignments = {a["visit"]: a for a in decision.after["assignments"]}
    for v in day.visits:
        before = f"Tech {v.technician} {clock(v.start)}-{clock(v.finish)}"
        row = assignments.get(v.id)
        if row is None:
            after = "uncovered | needs rescheduling"
        else:
            finish = clock(_time(row["start"], "start") + v.duration_minutes)
            if decision.overrun and v.id == decision.overrun[0]:
                finish = decision.overrun[1]
            after = f"Tech {row['technician']} {row['start']}-{finish}"
        print(f"{v.id} | {v.location} | {before} -> {after}")
    for trip in review.returns:
        print(f"Tech {trip.technician} | back {clock(trip.back)} | overtime {trip.overtime} min"
              f" of {trip.limit} min authorized")
    print("Local simulation only. No technician dispatched or customer contacted.")


def _read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=_unique_fields)


def _limits(entries):
    limits = {}
    for number, minutes in entries or []:
        if number in limits:
            raise ValueError(f"duplicate overtime limit for technician {number}")
        limits[number] = minutes
    return limits


def _arguments():
    parser = argparse.ArgumentParser(prog="python -m planner.day", description=__doc__, allow_abbrev=False)
    parser.add_argument("case", type=Path, help="original schedule, or saved decision with --reopen")
    event = parser.add_mutually_exclusive_group()
    event.add_argument("--absent", action="append", type=int, metavar="TECH",
                       help="unavailable for the rest of the day")
    event.add_argument("--overrun", action="append", nargs=2, metavar=("VISIT", "HH:MM"),
                       help="new finish time for work in progress")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="append", type=Path, metavar="PROPOSAL",
                      help="check proposed assignments against the original day and disruption")
    mode.add_argument("--recover", action="store_true",
                      help="rank independently checked alternatives within regular shifts")
    mode.add_argument("--approve", action="append", nargs=2, metavar=("PROPOSAL", "DECISION"),
                      help="recheck and save once per decision file, or return a matching approval")
    mode.add_argument("--reopen", action="store_true", help="inspect and recheck a saved decision")
    parser.add_argument("--export", action="append", nargs=3, metavar=("KIND", "NUMBER", "FILE"),
                        help="save one proposal from --recover (kind: option or request)")
    parser.add_argument("--consider-overtime", action="append", nargs=2, type=int,
                        metavar=("TECH", "MINUTES"), help="compare possible requests with --recover")
    parser.add_argument("--overtime-limit", action="append", nargs=2, type=int,
                        metavar=("TECH", "MINUTES"), help="simulate an existing allowance with --check")
    parser.add_argument("--authorize-overtime", action="append", nargs=2, type=int,
                        metavar=("TECH", "MINUTES"), help="explicit simulated allowance for --approve")
    parser.add_argument("--reschedule", action="append", metavar="VISIT",
                        help="acknowledge a visit left uncovered by --approve")
    args = parser.parse_args()
    if len(args.absent or args.overrun or []) > 1:
        parser.error("supply only one disruption")
    if args.check and len(args.check) > 1:
        parser.error("supply only one proposal")
    if args.overtime_limit and not args.check:
        parser.error("--overtime-limit requires --check")
    if args.consider_overtime and not args.recover:
        parser.error("--consider-overtime requires --recover")
    if args.export and (not args.recover or len(args.export) != 1):
        parser.error("supply one --export with --recover")
    if args.approve and len(args.approve) != 1:
        parser.error("supply only one approval")
    if (args.authorize_overtime or args.reschedule) and not args.approve:
        parser.error("--authorize-overtime and --reschedule require --approve")
    if args.reopen and (args.absent or args.overrun):
        parser.error("--reopen uses the saved disruption")
    return parser, args


def main():
    parser, args = _arguments()
    try:
        if args.reopen:
            display_decision(reopen(args.case), args.case, "Reopened")
            return
        original = _read(args.case)
        absent = args.absent[0] if args.absent else None
        overrun = tuple(args.overrun[0]) if args.overrun else None
        if args.approve:
            proposal, output = map(Path, args.approve[0])
            decision = approve(output, original, _read(proposal), absent=absent, overrun=overrun,
                               overtime=_limits(args.authorize_overtime), reschedule=tuple(args.reschedule or []))
            display_decision(decision, output, "Reused" if decision.reused else "Saved")
            return
        day = parse_day(original)
        if args.recover:
            limits = _limits(args.consider_overtime)
            recovery = recover(day, absent=absent, overrun=overrun, consider_overtime=limits)
            if args.export:
                kind, index, filename = args.export[0]
                export_proposal(Path(filename), recovery, kind, int(index))
        elif args.check:
            result = check(day, _read(args.check[0]), absent=absent, overrun=overrun,
                           overtime=_limits(args.overtime_limit))
        else:
            routes = forecast(day, absent=absent, overrun=overrun)
    except ApprovalConflict as error:
        parser.exit(1, f"Approval conflict | {error}\n")
    except Rejected as error:
        parser.exit(1, f"Decision rejected | {error}\n")
    except FileExistsError as error:
        parser.exit(1, f"Existing file left unchanged | {error.filename2 or error.filename}\n")
    except (OSError, ValueError, RuntimeError) as error:
        parser.error(str(error))
    if args.recover:
        display_recovery(day, recovery, absent, overrun, limits)
        if args.export:
            print(f"Exported {kind} {index} to {filename} for review only.")
        if not recovery.options or recovery.options[0].review.uncovered:
            parser.exit(1)
        return
    if args.check:
        display_check(day, result)
        if result.status != "complete":
            parser.exit(1)
        return
    display(day, routes)


if __name__ == "__main__":
    main()
