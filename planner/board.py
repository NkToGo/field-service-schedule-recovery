"""Build the offline dispatch board for the simulated team day."""

import argparse
import json
import webbrowser
from pathlib import Path

from .__main__ import _unique_fields
from .day import Day, forecast, parse_day

ROOT = Path(__file__).resolve().parents[1]
UI = Path(__file__).with_name("ui")


def snapshot(day: Day) -> dict:
    routes = []
    for route in forecast(day):
        tech = route.technician
        origin, depart = tech.location, route.ready
        stops = []
        for stop in route.visits:
            visit = stop.visit
            active = stop.start < day.now
            # The snapshot has no inbound leg for service already underway.
            stops.append({
                "id": visit.id, "site": visit.location, "skill": visit.required_skill,
                "window": visit.customer_window, "locked": visit.locked, "active": active,
                "start": stop.start, "finish": stop.finish,
                "depart": None if active else depart,
                "arrive": None if active else depart + day.travel_minutes[origin][visit.location],
            })
            origin, depart = visit.location, stop.finish
        routes.append({
            "tech": tech.id, "skills": sorted(tech.skills), "shift": tech.shift,
            "location": tech.location, "ready": route.ready, "stops": stops, "back": route.back,
            "service_left": sum(s.finish - max(day.now, s.start) for s in route.visits),
        })
    return {"now": day.now, "depot": day.depot, "routes": routes}


def render() -> str:
    source = (ROOT / "cases/team-day.json").read_text(encoding="utf-8")
    day = parse_day(json.loads(source, object_pairs_hook=_unique_fields))
    payload = json.dumps(snapshot(day), separators=(",", ":")).replace("<", r"\u003c")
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
