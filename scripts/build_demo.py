"""Build a self-contained visitor demo from the two simulated days."""

import json
from pathlib import Path
from xml.etree import ElementTree

from planner import clock
from planner.day import forecast, parse_day
from planner.day.recovery import recover

ROOT = Path(__file__).resolve().parents[1]


def example(name):
    return parse_day(json.loads((ROOT / "cases" / name).read_text(encoding="utf-8")))


def cases():
    hall = example("hall-repair.json")
    plans = []
    for option in recover(hall, absent=11).options:
        stops = {stop.visit: stop for stop in option.plan.stops}
        plans.append({
            "tech": stops["P1"].technician, "hall": clock(stops["P1"].start),
            "pool": clock(stops["P3"].start), "changes": option.plan.changed,
            "drive": option.plan.drive_minutes, "covered": len(stops),
        })

    team = example("team-day.json")
    visits = {visit.id: visit for visit in team.visits}
    drive = team.travel_minutes["Mill"]["Clinic"]
    delays = []
    for minutes in range(1, 16):
        finish = visits["V101"].finish + minutes
        routes = forecast(team, overrun=("V101", clock(finish)))
        mill, clinic, _ = next(r.visits for r in routes if r.technician.id == 14)
        arrival = mill.finish + drive
        delays.append({
            "finish": clock(mill.finish), "arrival": clock(arrival),
            "margin": clinic.visit.start - arrival, "late": clinic.missed_lock,
        })

    plan = recover(team, absent=38).options[0]
    assigned = {stop.visit: stop for stop in plan.plan.stops}
    market = []
    for key in ("V301", "V103"):
        visit = visits[key]
        market.append({
            "id": key, "time": clock(visit.start), "duration": visit.duration_minutes,
            "tech": None if key in plan.review.uncovered else assigned[key].technician,
        })
    return {"plans": plans, "delays": delays, "market": market}


def illustration():
    """Reuse just the street scene from the README, including the van and clock."""
    drawing = ElementTree.parse(ROOT / "docs/workflow.svg")
    svg = "{http://www.w3.org/2000/svg}"
    ElementTree.register_namespace("", svg[1:-1])
    ElementTree.register_namespace("xlink", "http://www.w3.org/1999/xlink")
    defs = ElementTree.Element(svg + "defs")
    for name in ("sky", "paint", "tree", "wheel", "van", "street"):
        defs.append(drawing.find(f".//*[@id='{name}']"))
    return ElementTree.tostring(defs, encoding="unicode")


def main():
    page = (ROOT / "demo/walkthrough.html").read_text(encoding="utf-8")
    data = json.dumps(cases(), separators=(",", ":")).replace("<", r"\u003c")
    page = page.replace("<!-- illustration -->", illustration()).replace("/* cases */", data)
    target = ROOT / "dist/walkthrough.html"
    target.parent.mkdir(exist_ok=True)
    target.write_text(page, encoding="utf-8", newline="\n")
    print(target)


if __name__ == "__main__":
    main()
