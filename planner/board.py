"""Build the offline dispatch board for two simulated days."""

import argparse
import json
import webbrowser
from dataclasses import asdict, replace
from functools import partial
from pathlib import Path

from . import clock
from .board_session import BoardServer, Session, read_example
from .day import Day, ProjectedVisit, Route, Visit, forecast, parse_day
from .day.recovery import Option, recover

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


def _gap(day: Day, visit: Visit, routes: tuple[Route, ...]) -> dict:
    """Explain exclusions that follow directly from the window and fixed work."""
    first = max(day.now, visit.customer_window[0])
    last = visit.customer_window[1] - visit.duration_minutes
    reasons = []
    for route in routes:
        tech = route.technician
        if route.ready is None:
            detail = "Absent"
        elif visit.required_skill not in tech.skills:
            detail = f"Missing {visit.required_skill} skill"
        else:
            # A fixed interval overlaps every possible service slot, even without travel.
            detail = None
            for stop in route.visits:
                fixed = stop.visit
                finish = stop.finish if fixed.start < day.now else fixed.finish
                if fixed.locked and fixed.start < first + visit.duration_minutes and finish > last:
                    detail = f"Locked at {fixed.location} {clock(fixed.start)}–{clock(finish)}"
                    break
        if detail:
            reasons.append(f"Tech {tech.id} · {detail}")
    return {"visit": visit.id, "minutes": visit.duration_minutes, "reasons": reasons}


def _preview(day: Day, routes: tuple[Route, ...], option: Option) -> dict:
    """Project the checked stops and returns without changing the original bookings."""
    visits = {v.id: v for v in day.visits}
    returns = {r.technician: r.back for r in option.review.returns}
    rows = []
    for route in routes:
        tech = route.technician.id
        if route.ready is None:
            # Keep uncovered appointments visible at their original times.
            stops = [s for s in route.visits if s.visit.id in option.review.uncovered]
        else:
            stops = []
            for move in option.plan.stops:
                if move.technician != tech:
                    continue
                visit = visits[move.visit]
                finish = route.ready if visit.start < day.now else move.start + visit.duration_minutes
                stops.append(ProjectedVisit(visit, move.start, finish))
        rows.append(_row(day, replace(route, visits=tuple(stops), back=returns.get(tech))))
    return {
        "routes": rows,
        "changes": [asdict(c) for c in option.review.changes],
        "gaps": [_gap(day, visits[key], routes) for key in option.review.uncovered],
        "shift": option.plan.start_change_minutes,
        "drive": option.plan.drive_minutes,
    }


def _scenario(day: Day, index: int, offer, **event) -> dict:
    routes = forecast(day, **event)
    result = recover(day, **event)
    row = _row(day, routes[index])
    row["conflicts"] = [asdict(issue) for issue in result.conflicts]
    row["options"] = []
    for option in result.options:
        view = _preview(day, routes, option)
        if offer:
            view["choice"] = offer(option, event)
        row["options"].append(view)
    return row


def _scenarios(day: Day, offer=None) -> dict:
    """Each example has one active repair and two technicians eligible for absence."""
    data = snapshot(day)
    active, = (v for v in day.visits if v.start < day.now)
    data["absences"] = [
        _scenario(day, i, offer, absent=tech.id)
        for i, tech in enumerate(day.technicians) if tech.id != active.technician
    ]
    index = next(i for i, t in enumerate(day.technicians) if t.id == active.technician)
    data["overruns"] = [
        _scenario(day, index, offer, overrun=(active.id, clock(finish)))
        for finish in range(active.finish + 1, 24 * 60)
    ]
    return data


def render(session: Session | None = None) -> str:
    examples = {}
    for name in ("team-day", "hall-repair"):
        day = parse_day(read_example(session.root if session else ROOT, name))
        examples[name] = _scenarios(day, partial(session.offer, name, day) if session else None)
    payload = json.dumps(examples, separators=(",", ":")).replace("<", r"\u003c")
    html = (UI / "board.html").read_text(encoding="utf-8")
    html = html.replace("<!-- mode -->", "Local simulation" if session else "Offline simulation")
    html = html.replace("/* styles */", (UI / "board.css").read_text(encoding="utf-8"))
    html = html.replace("/* script */", (UI / "board.js").read_text(encoding="utf-8"))
    return html.replace("<!-- snapshot -->", payload)


def main():
    parser = argparse.ArgumentParser(prog="python -m planner.board", description=__doc__)
    parser.add_argument("--local", action="store_true", help="enable simulated approval on this computer")
    parser.add_argument("--no-open", action="store_true", help="do not launch a browser")
    args = parser.parse_args()
    path = ROOT / "dist/board.html"
    try:
        if args.local:
            with BoardServer(ROOT, render) as server:
                print(f"Open {server.origin}/  |  Local simulation. Press Ctrl+C to stop.", flush=True)
                if not args.no_open:
                    webbrowser.open(server.origin + "/")
                try:
                    server.serve_forever()
                except KeyboardInterrupt:
                    pass
            return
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
