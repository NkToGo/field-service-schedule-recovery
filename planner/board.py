"""Build the offline dispatch board for two simulated days."""

import argparse
import json
import webbrowser
from dataclasses import asdict, replace
from functools import partial
from pathlib import Path

from . import clock
from .board_session import SITES, BoardServer, Session, check_layout, read_example
from .day import Day, ProjectedVisit, Route, Visit, forecast, parse_day
from .day.check import Check
from .day.recovery import Option, Stop, recover
from .inputs import _time
from .paths import ROOT, UI, data_root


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


def _checked_rows(day: Day, routes: tuple[Route, ...], moves: tuple[Stop, ...], review: Check) -> list:
    """Project the checked stops and returns without changing the original bookings."""
    visits = {v.id: v for v in day.visits}
    returns = {r.technician: r.back for r in review.returns}
    rows = []
    for route in routes:
        tech = route.technician.id
        if route.ready is None:
            # Keep uncovered appointments visible at their original times.
            stops = [s for s in route.visits if s.visit.id in review.uncovered]
        else:
            stops = []
            for move in moves:
                if move.technician != tech:
                    continue
                visit = visits[move.visit]
                finish = route.ready if visit.start < day.now else move.start + visit.duration_minutes
                stops.append(ProjectedVisit(visit, move.start, finish))
        rows.append(_row(day, replace(route, visits=tuple(stops), back=returns.get(tech))))
    return rows


def _preview(day: Day, routes: tuple[Route, ...], option: Option) -> dict:
    visits = {v.id: v for v in day.visits}
    return {
        "routes": _checked_rows(day, routes, option.plan.stops, option.review),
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


def _record(session: Session, key: str, *, summary=False) -> dict:
    try:
        saved = session.load(key)
    except FileNotFoundError:
        return {"key": key, "error": "The saved file is missing or is not a regular file."}
    except (OSError, ValueError, RecursionError):
        return {"key": key, "error": "Could not verify this board decision. The file was left unchanged."}
    day, review = saved.before, saved.review
    result = {
        "key": key, "approved_at": saved.approved_at, "absent": saved.absent, "overrun": saved.overrun,
        "count": len(day.visits), "uncovered": review.uncovered, "changed": len(review.changes),
    }
    if saved.overrun:
        result["site"] = next(v.location for v in day.visits if v.id == saved.overrun[0])
    if not summary:
        # Use the approved assignments even if today's examples or the search order differ.
        routes = forecast(day, absent=saved.absent, overrun=saved.overrun)
        moves = tuple(Stop(a["technician"], a["visit"], _time(a["start"], "start"))
                      for a in sorted(saved.after["assignments"], key=lambda a: a["start"]))
        result["original"] = snapshot(day)
        result["plan"] = {"routes": _checked_rows(day, routes, moves, review),
                          "changes": [asdict(c) for c in review.changes]}
    return result


def _history(session: Session, key: str) -> dict:
    if key:
        return {"record": _record(session, key)}
    try:
        entries = [_record(session, k, summary=True) for k in session.saved_keys()]
    except OSError:
        return {"history": [], "error": "Cannot read the local decision folder. Check file access."}
    return {"history": sorted(entries, key=lambda e: e.get("approved_at", ""), reverse=True)}


def render(session: Session | None = None, *, saved: str | None = None) -> str:
    examples = {}
    if saved is not None:
        if session is None:
            raise ValueError("saved decisions require local mode")
        examples = _history(session, saved)
    else:
        for name in SITES:
            try:
                day = parse_day(read_example(session.root if session else ROOT, name))
                check_layout(name, day)
                examples[name] = _scenarios(day, partial(session.offer, name, day) if session else None)
            except (OSError, ValueError, RecursionError):
                if not session:
                    raise
                # Saved snapshots remain accessible when an example cannot be loaded.
                examples[name] = None
    payload = json.dumps(examples, separators=(",", ":")).replace("<", r"\u003c")
    html = (UI / "board.html").read_text(encoding="utf-8")
    mode = "Local simulation" if session else "Offline simulation"
    html = html.replace("<!-- mode -->", "Read-only" if saved is not None else mode)
    if session:
        html = html.replace("<!-- navigation -->", '<a id="library" href="/saved">Saved decisions</a>'
                            if saved is None else '<a id="library" href="/">Simulation</a>')
    html = html.replace("/* styles */", (UI / "board.css").read_text(encoding="utf-8"))
    scripts = ["board.js"] if saved is not None else ["board.js", "walkthrough.js"]
    html = html.replace("/* script */", "\n".join((UI / name).read_text(encoding="utf-8") for name in scripts))
    return html.replace("<!-- snapshot -->", payload)


def launch():
    """Open the installed board with local approval enabled."""
    main(local=True)


def main(*, local=False):
    parser = argparse.ArgumentParser(prog="field-service-board" if local else "python -m planner.board",
                                     description=launch.__doc__ if local else __doc__)
    if not local:
        parser.add_argument("--local", action="store_true", help="approve and reopen simulations on this computer")
    parser.set_defaults(local=local)
    parser.add_argument("--data-dir", type=Path, help="folder containing local/board and dist")
    parser.add_argument("--no-open", action="store_true", help="do not launch a browser")
    args = parser.parse_args()
    try:
        data_dir = (args.data_dir or data_root(ROOT)).expanduser().resolve()
        if data_dir.exists() and not data_dir.is_dir():
            parser.error(f"Expected a data directory at {data_dir}")
        if args.local:
            with BoardServer(ROOT, render, data_dir=data_dir) as server:
                print(f"Open {server.origin}/  |  Local simulation. Press Ctrl+C to stop.", flush=True)
                print(f"Decisions in {data_dir / 'local/board'}", flush=True)
                if not args.no_open:
                    webbrowser.open(server.origin + "/")
                try:
                    server.serve_forever()
                except KeyboardInterrupt:
                    pass
            return
        page = render()
        path = data_dir / "dist/board.html"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(page, encoding="utf-8")
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(f"Open {path.as_uri()}")
    if not args.no_open:
        webbrowser.open(path.as_uri())


if __name__ == "__main__":
    main()
