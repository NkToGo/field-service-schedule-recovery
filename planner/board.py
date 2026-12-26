"""Build the offline dispatch board for the simulated team day."""

import argparse
import json
import webbrowser
from pathlib import Path

from . import clock
from .__main__ import _unique_fields
from .day import Day, Route, forecast, parse_day

ROOT = Path(__file__).resolve().parents[1]
UI = Path(__file__).with_name("ui")


def _row(day: Day, route: Route) -> dict:
    tech = route.technician
    origin, depart = tech.location, route.ready
    stops = []
    for stop in route.visits:
        visit = stop.visit
        active = visit.start < day.now
        # Active and uncovered visits have no inbound drive in the forecast.
        drive = depart is not None and not active
        stops.append({
            "id": visit.id, "site": visit.location, "skill": visit.required_skill,
            "window": visit.customer_window, "locked": visit.locked, "active": active,
            "planned": (visit.start, visit.finish), "start": stop.start, "finish": stop.finish,
            "missed_lock": stop.missed_lock, "past_window": stop.past_window,
            "depart": depart if drive else None,
            "arrive": depart + day.travel_minutes[origin][visit.location] if drive else None,
        })
        origin, depart = visit.location, stop.finish
    return {
        "tech": tech.id, "skills": sorted(tech.skills), "shift": tech.shift,
        "location": tech.location, "ready": route.ready, "stops": stops, "back": route.back,
        "overtime": route.overtime,
        "service_left": None if route.ready is None else sum(
            s.finish - max(day.now, s.start) for s in route.visits
        ),
    }


def snapshot(day: Day) -> dict:
    routes = forecast(day)
    return {"now": day.now, "depot": day.depot, "routes": [_row(day, r) for r in routes]}


def _scenarios(day: Day) -> dict:
    """Keep only the affected row from each independent forecast of this example."""
    data = snapshot(day)
    active, = (v for v in day.visits if v.start < day.now)
    data["absences"] = [
        _row(day, forecast(day, absent=tech.id)[i])
        for i, tech in enumerate(day.technicians) if tech.id != active.technician
    ]
    index = next(i for i, t in enumerate(day.technicians) if t.id == active.technician)
    data["overruns"] = [
        _row(day, forecast(day, overrun=(active.id, clock(finish)))[index])
        for finish in range(active.finish + 1, 24 * 60)
    ]
    return data


def render() -> str:
    source = (ROOT / "cases/team-day.json").read_text(encoding="utf-8")
    day = parse_day(json.loads(source, object_pairs_hook=_unique_fields))
    payload = json.dumps(_scenarios(day), separators=(",", ":")).replace("<", r"\u003c")
    html = (UI / "board.html").read_text(encoding="utf-8")
    html = html.replace("/* styles */", (UI / "board.css").read_text(encoding="utf-8"))
    html = html.replace("/* script */", (UI / "board.js").read_text(encoding="utf-8"))
    return html.replace("<!-- snapshot -->", payload)


def main():
    parser = argparse.ArgumentParser(prog="python -m planner.board", description=__doc__)
    parser.add_argument("--no-open", action="store_true", help="build without opening a browser")
    args = parser.parse_args()
    path = ROOT / "dist/board.html"
    try:
        page = render()
        path.parent.mkdir(exist_ok=True)
        path.write_text(page, encoding="utf-8")
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(f"Open {path.as_uri()}")
    if not args.no_open:
        webbrowser.open(path.as_uri())


if __name__ == "__main__":
    main()
