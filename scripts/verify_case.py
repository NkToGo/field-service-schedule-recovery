"""Compare the three qualified technicians in the Task 1181 simulation."""

import argparse
import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path

EVIDENCE = Path(__file__).resolve().parents[1] / "cases/task-1181/evidence.json"
EVIDENCE_SHA256 = "e874c569f98f250007391fa1815dd951150704fc1a732021cc12fffe169e3e1a"


def load_evidence(path=EVIDENCE):
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(raw).hexdigest() != EVIDENCE_SHA256:
        raise ValueError("Task 1181 extract differs from the verified copy")
    return json.loads(raw)


def minutes(clock):
    if not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", clock):
        raise ValueError("Use a 24-hour time such as 12:40")
    return 60 * int(clock[:2]) + int(clock[3:])


def clock(value):
    return f"{value // 60:02d}:{value % 60:02d}"


@dataclass(frozen=True)
class Visit:
    technician: int
    start: int
    finish: int
    back: int
    customer_late: int
    overtime: int

    @property
    def fits(self):
        return self.customer_late == 0 and self.overtime == 0

    def summary(self):
        issues = []
        if self.customer_late:
            issues.append(f"{self.customer_late} min past customer window")
        if self.overtime:
            issues.append(f"{self.overtime} min overtime")
        return ", ".join(issues) or "fits"


def compare(case, departure):
    leave = minutes(departure)
    opens, closes = map(minutes, case["customer_window"])
    visits = []
    for tech in case["qualified_regulars"]:
        shift_start, shift_end = map(minutes, tech["shift"])
        if not shift_start <= leave <= shift_end:
            raise ValueError("Choose a departure within the shared shift, 07:30 to 15:30")
        start = max(opens, leave + tech["outbound_minutes"])
        finish = start + case["duration_minutes"]
        back = finish + tech["return_minutes"]
        visits.append(Visit(
            technician=tech["id"],
            start=start,
            finish=finish,
            back=back,
            customer_late=max(0, finish - closes),
            overtime=max(0, back - shift_end),
        ))
    return sorted(visits, key=lambda visit: (visit.back, visit.technician))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--depart", default="12:40", help="departure HH:MM (default 12:40)")
    args = parser.parse_args()
    try:
        case = load_evidence()
        visits = compare(case, args.depart)
    except (OSError, ValueError) as error:
        parser.error(str(error))

    print(f"Task 1181 | simulated departure {args.depart} | shift ends 15:30")
    print("Tech   At customer   Back    Result")
    for visit in visits:
        print(
            f"{visit.technician:>4}   {clock(visit.start)}-{clock(visit.finish)}   "
            f"{clock(visit.back)}   {visit.summary()}"
        )
    options = [str(visit.technician) for visit in visits if visit.fits]
    print("Within both limits:", ", ".join(options) or "none")
    print("No assignment made. Overtime requires approval.")


if __name__ == "__main__":
    main()
