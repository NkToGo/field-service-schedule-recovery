"""Validate one day of dispatch data before evaluating any technician."""

import re
from dataclasses import dataclass

Window = tuple[int, int]


@dataclass(frozen=True)
class Technician:
    id: int
    skills: frozenset[str]
    shift: Window
    availability: tuple[Window, ...]
    outbound_minutes: int
    return_minutes: int


@dataclass(frozen=True)
class Request:
    earliest_departure: int
    required_skill: str
    duration_minutes: int
    customer_window: Window
    technicians: tuple[Technician, ...]

    def qualified(self, tech: Technician) -> bool:
        return self.required_skill in tech.skills


def _fields(value, path, required):
    if not isinstance(value, dict):
        raise ValueError(f"{path} must be an object")
    missing = required - value.keys()
    if missing:
        raise ValueError(f"{path} missing {', '.join(sorted(missing))}")
    for key in value:
        if key not in required:
            raise ValueError(f"{path} has unknown field {key!r}")


def _array(value, path):
    if not isinstance(value, list):
        raise ValueError(f"{path} must be an array")
    return value


def _integer(value, path, minimum=0):
    if type(value) is not int or value < minimum:
        raise ValueError(f"{path} must be an integer >= {minimum}")
    return value


def _skill(value, path):
    if not isinstance(value, str) or not value or value != value.strip() or not value.isprintable():
        raise ValueError(f"{path} must be a nonempty skill without surrounding spaces")
    return value


def _time(value, path):
    if not isinstance(value, str) or not re.fullmatch(r"([01][0-9]|2[0-3]):[0-5][0-9]", value):
        raise ValueError(f"{path} must be a 24-hour time (HH:MM)")
    return int(value[:2]) * 60 + int(value[3:])


def _window(value, path):
    if len(_array(value, path)) != 2:
        raise ValueError(f"{path} must contain a start and end")
    start, end = (_time(t, path) for t in value)
    if start >= end:
        raise ValueError(f"{path} must end after it starts on the same day")
    return start, end


def _availability(value, shift, path):
    windows = [_window(w, f"{path}[{i}]") for i, w in enumerate(_array(value, path))]
    free = []
    for start, end in sorted(windows):
        if start < shift[0] or end > shift[1]:
            raise ValueError(f"{path} must be inside the shift")
        if free and start < free[-1][1]:
            raise ValueError(f"{path} contains overlapping periods")
        if free and start == free[-1][1]:
            start = free.pop()[0]  # Touching periods are continuously free.
        free.append((start, end))
    return tuple(free)


def _technician(row, path):
    _fields(row, path, {
        "id", "skills", "shift", "availability", "outbound_minutes", "return_minutes",
    })
    skills = _array(row["skills"], f"{path}.skills")
    shift = _window(row["shift"], f"{path}.shift")
    return Technician(
        id=_integer(row["id"], f"{path}.id"),
        skills=frozenset(_skill(s, f"{path}.skills[{i}]") for i, s in enumerate(skills)),
        shift=shift,
        availability=_availability(row["availability"], shift, f"{path}.availability"),
        outbound_minutes=_integer(row["outbound_minutes"], f"{path}.outbound_minutes"),
        return_minutes=_integer(row["return_minutes"], f"{path}.return_minutes"),
    )


def parse_request(data, earliest=None) -> Request:
    _fields(data, "request", {
        "earliest_departure", "required_skill", "duration_minutes", "customer_window", "technicians",
    })
    departure = _time(data["earliest_departure"], "earliest_departure")
    if earliest is not None:
        departure = _time(earliest, "earliest override")
    rows = _array(data["technicians"], "technicians")
    technicians = tuple(_technician(row, f"technicians[{i}]") for i, row in enumerate(rows))
    if len({tech.id for tech in technicians}) != len(technicians):
        raise ValueError("technicians must have unique IDs")
    return Request(
        earliest_departure=departure,
        required_skill=_skill(data["required_skill"], "required_skill"),
        duration_minutes=_integer(data["duration_minutes"], "duration_minutes", minimum=1),
        customer_window=_window(data["customer_window"], "customer_window"),
        technicians=technicians,
    )
