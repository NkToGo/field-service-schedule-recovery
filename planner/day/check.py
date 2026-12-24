"""Check proposed start times directly against the original team day."""

from dataclasses import dataclass

from .. import clock
from ..inputs import _array, _fields, _integer, _time
from . import Day, Technician, Visit, _disruption, _name


@dataclass(frozen=True)
class Assignment:
    technician: int
    start: int


@dataclass(frozen=True)
class Change:
    visit: str
    before: Assignment
    proposed: Assignment


@dataclass(frozen=True)
class Issue:
    code: str
    technician: int
    visit: str | None
    detail: str
    locked: bool = False


@dataclass(frozen=True)
class DepotReturn:
    technician: int
    back: int
    overtime: int
    limit: int


@dataclass(frozen=True)
class Check:
    issues: tuple[Issue, ...]
    uncovered: tuple[str, ...]
    changes: tuple[Change, ...]
    returns: tuple[DepotReturn, ...]

    @property
    def status(self) -> str:
        if self.issues:
            return "infeasible"
        return "partial" if self.uncovered else "complete"


def _assignments(proposal, staff, visits):
    _fields(proposal, "proposal", {"assignments", "uncovered"})
    entries = {}

    def identify(value, path):
        name = _name(value, path)
        if name not in visits:
            raise ValueError(f"{path} has unknown visit {name}")
        if name in entries:
            raise ValueError(f"duplicate visit {name} in proposal")
        return name

    for i, row in enumerate(_array(proposal["assignments"], "assignments")):
        path = f"assignments[{i}]"
        _fields(row, path, {"visit", "technician", "start"})
        name = identify(row["visit"], f"{path}.visit")
        number = _integer(row["technician"], f"{path}.technician")
        if number not in staff:
            raise ValueError(f"{path} has unknown technician {number}")
        entries[name] = Assignment(number, _time(row["start"], f"{path}.start"))
    for i, value in enumerate(_array(proposal["uncovered"], "uncovered")):
        name = identify(value, f"uncovered[{i}]")
        entries[name] = None
    missing = visits - entries.keys()
    if missing:
        raise ValueError(f"proposal missing visits {', '.join(sorted(missing))}")
    return entries


def _overtime_limits(staff, overtime):
    """Validate the scope of a per-technician limit, whether proposed or allowed."""
    if overtime is None:
        return {}
    if not isinstance(overtime, dict):
        raise ValueError("overtime must map technician IDs to minutes")
    for number, minutes in overtime.items():
        _integer(number, "overtime technician")
        if number not in staff:
            raise ValueError(f"unknown overtime technician {number}")
        _integer(minutes, f"overtime for technician {number}")
        if staff[number].shift[1] + minutes >= 24 * 60:
            raise ValueError("overtime must end on the same day")
    return dict(overtime)


def _check_route(day: Day, tech: Technician, stops: list[tuple[int, Visit]],
                 finishes: dict[str, int], limit: int) -> tuple[list[Issue], DepotReturn]:
    """Test the given intervals and gaps. Never shift a proposed start to make it fit."""
    issues = []
    location = tech.location
    free = max(day.now, tech.shift[0])
    previous = None
    for start, visit in sorted(stops, key=lambda item: (item[0], item[1].id)):
        def flag(code, detail):
            issues.append(Issue(code, tech.id, visit.id, detail, visit.locked))

        if visit.required_skill not in tech.skills:
            flag("skill", f"missing skill {visit.required_skill}")
        if visit.start < day.now:
            # Service under way occupies the original technician at the current site.
            finish = finishes.get(visit.id, visit.finish)
        else:
            finish = start + visit.duration_minutes
            drive = day.travel_minutes[location][visit.location]
            if start < day.now:
                flag("past_start", f"proposed start {clock(start)} precedes {clock(day.now)}")
            elif start < tech.shift[0]:
                flag("before_shift", f"shift starts at {clock(tech.shift[0])}")
            elif previous is not None and start < free:
                flag("overlap", f"{previous} occupies technician until {clock(free)}")
            elif start < free + drive:
                flag("travel", f"{location} to {visit.location} takes {drive} min, "
                               f"earliest arrival {clock(free + drive)} for {clock(start)} start")

        opens, closes = visit.customer_window
        if start < opens or finish > closes:
            flag("window", f"service {clock(start)}-{clock(finish)} outside "
                           f"{clock(opens)}-{clock(closes)}")
        if finish > free:
            previous, location, free = visit.id, visit.location, finish

    back = free + day.travel_minutes[location][day.depot]
    needed = max(0, back - tech.shift[1])
    if needed > limit:
        issues.append(Issue("overtime", tech.id, None, f"return at {clock(back)} requires "
                            f"{needed} min overtime, {limit} min authorized"))
    return issues, DepotReturn(tech.id, back, needed, limit)


def check(day: Day, proposal: dict, *, absent: int | None = None,
          overrun: tuple[str, str] | None = None, overtime: dict[int, int] | None = None) -> Check:
    """Check a complete accounting of visits. Authorization comes only from the caller."""
    finishes = _disruption(day, absent, overrun)
    staff = {tech.id: tech for tech in day.technicians}
    limits = _overtime_limits(staff, overtime)
    entries = _assignments(proposal, staff, {v.id for v in day.visits})
    stops = {number: [] for number in staff}
    issues = []
    uncovered = []
    changes = []
    for visit in day.visits:
        proposed = entries[visit.id]
        original = Assignment(visit.technician, visit.start)
        if proposed is None:
            uncovered.append(visit.id)
        elif proposed != original:
            changes.append(Change(visit.id, original, proposed))
        if visit.locked and proposed != original:
            active = visit.start < day.now
            detail = f"must stay with technician {visit.technician} at {clock(visit.start)}"
            if visit.technician == absent:
                detail += " but that technician is absent"
            issues.append(Issue("in_progress" if active else "lock", visit.technician, visit.id,
                                detail, locked=True))
            if active:
                # Even a proposal that omits this work cannot free its technician.
                proposed = original
        if proposed is None:
            continue
        if proposed.technician == absent:
            issues.append(Issue("absent", absent, visit.id, "technician is absent", visit.locked))
            continue
        stops[proposed.technician].append((proposed.start, visit))

    returns = []
    for tech in day.technicians:
        if tech.id == absent:
            continue
        conflicts, back = _check_route(day, tech, stops[tech.id], finishes, limits.get(tech.id, 0))
        issues.extend(conflicts)
        returns.append(back)
    return Check(tuple(issues), tuple(uncovered), tuple(changes), tuple(returns))
