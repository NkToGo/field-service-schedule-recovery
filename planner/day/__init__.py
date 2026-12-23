"""One team's remaining visits, with a read-only forecast of a single disruption."""

from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping

from .. import clock
from ..inputs import Window, _array, _fields, _integer, _skill, _time, _window


@dataclass(frozen=True)
class Technician:
    id: int
    skills: frozenset[str]
    shift: Window
    location: str


@dataclass(frozen=True)
class Visit:
    id: str
    location: str
    required_skill: str
    duration_minutes: int
    customer_window: Window
    technician: int
    start: int
    locked: bool

    @property
    def finish(self) -> int:
        return self.start + self.duration_minutes


@dataclass(frozen=True)
class Day:
    now: int
    depot: str
    technicians: tuple[Technician, ...]
    visits: tuple[Visit, ...]
    travel_minutes: Mapping[str, Mapping[str, int]]

    def route(self, technician: int) -> tuple[Visit, ...]:
        return tuple(v for v in self.visits if v.technician == technician)


@dataclass(frozen=True)
class ProjectedVisit:
    visit: Visit
    start: int | None
    finish: int | None

    @property
    def missed_lock(self) -> bool:
        return self.visit.locked and self.start != self.visit.start

    @property
    def past_window(self) -> int | None:
        if self.finish is None:
            return None
        return max(0, self.finish - self.visit.customer_window[1])


@dataclass(frozen=True)
class Route:
    technician: Technician
    ready: int | None
    visits: tuple[ProjectedVisit, ...]
    back: int | None

    @property
    def overtime(self) -> int | None:
        if self.back is None:
            return None
        return max(0, self.back - self.technician.shift[1])


def _name(value, path):
    if not isinstance(value, str) or not value or value != value.strip() or not value.isprintable():
        raise ValueError(f"{path} must be a nonempty name without surrounding spaces")
    return value


def _technician(row, path):
    _fields(row, path, {"id", "skills", "shift", "location"})
    skills = _array(row["skills"], f"{path}.skills")
    return Technician(
        _integer(row["id"], f"{path}.id"),
        frozenset(_skill(s, f"{path}.skills[{i}]") for i, s in enumerate(skills)),
        _window(row["shift"], f"{path}.shift"),
        _name(row["location"], f"{path}.location"),
    )


def _visit(row, path):
    _fields(row, path, {"id", "location", "required_skill", "duration_minutes",
                        "customer_window", "technician", "start", "locked"})
    if type(row["locked"]) is not bool:
        raise ValueError(f"{path}.locked must be a boolean")
    return Visit(
        _name(row["id"], f"{path}.id"),
        _name(row["location"], f"{path}.location"),
        _skill(row["required_skill"], f"{path}.required_skill"),
        _integer(row["duration_minutes"], f"{path}.duration_minutes", minimum=1),
        _window(row["customer_window"], f"{path}.customer_window"),
        _integer(row["technician"], f"{path}.technician"),
        _time(row["start"], f"{path}.start"),
        row["locked"],
    )


def _travel(table, locations):
    _fields(table, "travel_minutes", locations)
    result = {}
    for origin, row in table.items():
        path = f"travel_minutes[{origin!r}]"
        _fields(row, path, locations)
        for destination, value in row.items():
            minutes = _integer(value, f"{path}[{destination!r}]")
            if minutes >= 24 * 60:
                raise ValueError(f"{path}[{destination!r}] must be less than a day")
            if origin == destination and minutes:
                raise ValueError(f"{path} must have zero travel to the same location")
        result[origin] = MappingProxyType(dict(row))
    return MappingProxyType(result)


def parse_day(data: dict) -> Day:
    """Validate a feasible original schedule before accepting any disruption."""
    _fields(data, "day", {"now", "depot", "technicians", "visits", "travel_minutes"})
    now = _time(data["now"], "now")
    depot = _name(data["depot"], "depot")
    staff = {}
    for i, row in enumerate(_array(data["technicians"], "technicians")):
        tech = _technician(row, f"technicians[{i}]")
        if tech.id in staff:
            raise ValueError(f"duplicate technician {tech.id}")
        if tech.shift[1] <= now:
            raise ValueError(f"technician {tech.id} has no shift remaining")
        staff[tech.id] = tech
    if not staff:
        raise ValueError("technicians must include at least one team member")

    visits = {}
    occupied = set()
    for i, row in enumerate(_array(data["visits"], "visits")):
        visit = _visit(row, f"visits[{i}]")
        if visit.id in visits:
            raise ValueError(f"duplicate visit {visit.id}")
        if visit.technician not in staff:
            raise ValueError(f"{visit.id} has unknown technician {visit.technician}")
        tech = staff[visit.technician]
        if visit.required_skill not in tech.skills:
            raise ValueError(f"{visit.id} requires skill {visit.required_skill} on technician {tech.id}")
        opens, closes = visit.customer_window
        if visit.start < opens or visit.finish > closes:
            raise ValueError(f"{visit.id} falls outside its customer window")
        if visit.start < tech.shift[0]:
            raise ValueError(f"{visit.id} starts before technician {tech.id}'s shift")
        if visit.finish <= now:
            raise ValueError(f"{visit.id} is already finished")
        if visit.start < now:
            if tech.id in occupied:
                raise ValueError(f"technician {tech.id} has overlapping visits in progress")
            if not visit.locked or visit.location != tech.location:
                raise ValueError(f"{visit.id} in progress must be locked at the technician's location")
            occupied.add(tech.id)
        visits[visit.id] = visit

    locations = {depot} | {t.location for t in staff.values()} | {v.location for v in visits.values()}
    day = Day(now, depot, tuple(staff[k] for k in sorted(staff)),
              tuple(sorted(visits.values(), key=lambda v: (v.technician, v.start, v.id))),
              _travel(data["travel_minutes"], locations))
    for route in forecast(day):
        for stop in route.visits:
            if stop.start != stop.visit.start:
                raise ValueError(f"{stop.visit.id} cannot start at {clock(stop.visit.start)} "
                                 f"after previous work and travel, earliest {clock(stop.start)}")
        if route.overtime:
            raise ValueError(f"technician {route.technician.id} would return after shift end "
                             f"at {clock(route.back)}")
    return day


def _disruption(day: Day, absent: int | None, overrun: tuple[str, str] | None) -> dict[str, int]:
    """Validate the event and return any new finish time for work in progress."""
    if absent is not None and overrun is not None:
        raise ValueError("choose one absence or one overrun")
    if absent is not None:
        _integer(absent, "absent")
        if not any(t.id == absent for t in day.technicians):
            raise ValueError(f"unknown technician {absent}")
        if any(v.start < day.now for v in day.route(absent)):
            raise ValueError("an absence cannot interrupt a visit in progress")

    finishes = {}
    if overrun is not None:
        if not isinstance(overrun, tuple) or len(overrun) != 2:
            raise ValueError("overrun needs a visit ID and a new finish time")
        name = _name(overrun[0], "overrun visit")
        until = _time(overrun[1], "overrun finish")
        delayed = next((v for v in day.visits if v.id == name), None)
        if delayed is None or delayed.start >= day.now:
            raise ValueError(f"{name} must be a visit in progress")
        if until <= delayed.finish:
            raise ValueError(f"{name} must finish later than {clock(delayed.finish)}")
        finishes[name] = until
    return finishes


def forecast(day: Day, *, absent: int | None = None,
             overrun: tuple[str, str] | None = None) -> tuple[Route, ...]:
    """Keep the original order and commitments. Project times without approving changes."""
    finishes = _disruption(day, absent, overrun)
    routes = []
    for tech in day.technicians:
        visits = day.route(tech.id)
        if tech.id == absent:
            uncovered = tuple(ProjectedVisit(v, None, None) for v in visits)
            routes.append(Route(tech, None, uncovered, None))
            continue

        ready = max(day.now, tech.shift[0])
        location = tech.location
        available = ready
        stops = []
        for visit in visits:
            if visit.start < day.now:
                # Already on site. Count only the remaining service before departure.
                start = visit.start
                finish = finishes.get(visit.id, visit.finish)
                ready = finish
            else:
                arrival = available + day.travel_minutes[location][visit.location]
                start = max(visit.start, arrival)
                finish = start + visit.duration_minutes
            stops.append(ProjectedVisit(visit, start, finish))
            location, available = visit.location, finish
        back = available + day.travel_minutes[location][day.depot]
        routes.append(Route(tech, ready, tuple(stops), back))
    return tuple(routes)
