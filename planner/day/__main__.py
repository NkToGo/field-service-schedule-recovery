"""Inspect a simulated team's remaining visits with an optional absence or overrun."""

import argparse
import json
from pathlib import Path

from .. import clock
from ..__main__ import _unique_fields
from . import Day, ProjectedVisit, Route, forecast, parse_day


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


def main():
    parser = argparse.ArgumentParser(prog="python -m planner.day", description=__doc__, allow_abbrev=False)
    parser.add_argument("case", type=Path, help="path to the original team schedule")
    event = parser.add_mutually_exclusive_group()
    event.add_argument("--absent", action="append", type=int, metavar="TECH",
                       help="unavailable for the rest of the day")
    event.add_argument("--overrun", action="append", nargs=2, metavar=("VISIT", "HH:MM"),
                       help="new finish time for work in progress")
    args = parser.parse_args()
    if len(args.absent or args.overrun or []) > 1:
        parser.error("supply only one disruption")
    try:
        text = args.case.read_text(encoding="utf-8-sig")
        day = parse_day(json.loads(text, object_pairs_hook=_unique_fields))
        absent = args.absent[0] if args.absent else None
        overrun = tuple(args.overrun[0]) if args.overrun else None
        routes = forecast(day, absent=absent, overrun=overrun)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    display(day, routes)


if __name__ == "__main__":
    main()
