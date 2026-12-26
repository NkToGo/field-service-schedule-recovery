"""Build and open the two offline replacement simulations."""

import argparse
import hashlib
import json
import webbrowser
from dataclasses import asdict
from pathlib import Path

from . import clock, plan
from .paths import ROOT, UI, data_root

EVIDENCE_SHA256 = "e874c569f98f250007391fa1815dd951150704fc1a732021cc12fffe169e3e1a"


def simulations():
    pump = json.loads((ROOT / "cases/pump-repair.json").read_text(encoding="utf-8"))
    raw = (ROOT / "cases/task-1181/evidence.json").read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(raw).hexdigest() != EVIDENCE_SHA256:
        raise ValueError("Task 1181 extract differs from the verified copy")
    case = json.loads(raw)
    reference = {
        "earliest_departure": "12:40",
        "required_skill": case["required_skill"],
        "duration_minutes": case["duration_minutes"],
        "customer_window": case["customer_window"],
        "technicians": [
            dict(t, skills=[case["required_skill"]], availability=[t["shift"]])
            for t in case["qualified_regulars"]
        ],
    }
    return [("Pump repair", pump), ("Task 1181", reference)]


def _describe(trip, latest):
    if latest is not None:
        if latest == trip.depart:
            return "Fits", f"Only a {clock(latest)} departure fits."
        return "Fits", f"Leave between {clock(trip.depart)} and {clock(latest)}."
    if trip.customer_late:
        label = f"{trip.customer_late} min late"
    elif trip.overtime:
        label = f"{trip.overtime} min overtime"
    else:
        label = "Time conflict"
    note = ", ".join(trip.issues())
    return label, note.capitalize()


def _frame(result):
    # These simulations have at most one free period per technician.
    # A rejected attempt can be drawn but must never acquire a departure range.
    latest = {o.technician: o.latest_departure for o in result.options}
    rows = {}
    for tech in result.request.technicians:
        attempts = result.attempts[tech.id]
        trip = attempts[0] if attempts else None
        if trip:
            verdict, note = _describe(trip, latest.get(tech.id))
        else:
            verdict = "Unavailable" if result.request.qualified(tech) else "Skill missing"
            reason = result.excluded[tech.id][0]
            note = reason[0].upper() + reason[1:]
        rows[tech.id] = {
            "trip": asdict(trip) if trip else None,
            "latest": latest.get(tech.id),
            "verdict": verdict,
            "note": note,
        }
    return {"time": result.request.earliest_departure, "count": len(latest), "rows": rows}


def timeline(name, data):
    first = plan(data)
    request = first.request
    if any(len(t.availability) > 1 for t in request.technicians):
        raise ValueError("Timeline examples require at most one free period per technician")
    start = request.earliest_departure
    frames = [_frame(first)]
    for delay in range(1, 31):
        frames.append(_frame(plan(data, earliest=clock(start + delay))))

    if not first.options or frames[-1]["count"]:
        raise ValueError(f"{name} must reach its last feasible departure within the delay range")
    nearest = first.nearest_qualified.id
    roster = sorted(request.technicians, key=lambda t: (t.id != nearest, t.id))
    return {
        "name": name,
        "skill": request.required_skill,
        "duration": request.duration_minutes,
        "window": request.customer_window,
        "nearest": nearest,
        "staff": [
            {"id": t.id, "shift": t.shift, "free": t.availability,
             "skills": sorted(t.skills), "drive": t.outbound_minutes}
            for t in roster
        ],
        "last": max(o.latest_departure for o in first.options),
        "frames": frames,
    }


def render():
    cases = [timeline(name, data) for name, data in simulations()]
    payload = json.dumps(cases, separators=(",", ":")).replace("<", r"\u003c")
    html = (UI / "timeline.html").read_text(encoding="utf-8")
    html = html.replace("/* styles */", (UI / "timeline.css").read_text(encoding="utf-8"))
    html = html.replace("/* script */", (UI / "timeline.js").read_text(encoding="utf-8"))
    return html.replace("<!-- cases -->", payload)


def main():
    parser = argparse.ArgumentParser(prog="python -m planner.timeline", description=__doc__)
    parser.add_argument("--data-dir", type=Path, help="folder containing dist")
    parser.add_argument("--no-open", action="store_true", help="build without opening a browser")
    args = parser.parse_args()
    try:
        path = (args.data_dir or data_root(ROOT)).expanduser().resolve() / "dist/timeline.html"
        page = render()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(page, encoding="utf-8")
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(f"Open {path.as_uri()}")
    if not args.no_open:
        webbrowser.open(path.as_uri())


if __name__ == "__main__":
    main()
