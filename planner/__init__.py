"""Compare direct round trips for one visit. All result times are minutes after midnight."""

from dataclasses import dataclass

from .inputs import Request, Technician, parse_request


@dataclass(frozen=True)
class Option:
    """Inclusive departure range and trip times at its earliest departure."""

    technician: int
    depart: int
    latest_departure: int
    arrive: int
    start: int
    finish: int
    back: int


@dataclass(frozen=True)
class Comparison:
    request: Request
    nearest_qualified: Technician | None
    options: tuple[Option, ...]
    excluded: dict[int, tuple[str, ...]]


def clock(minutes: int) -> str:
    days, minutes = divmod(minutes, 24 * 60)
    time = f"{minutes // 60:02d}:{minutes % 60:02d}"
    return f"{time} (+{days}d)" if days else time


def _assess(request: Request, tech: Technician) -> tuple[list[Option], tuple[str, ...]]:
    if request.required_skill not in tech.skills:
        return [], (f"missing skill {request.required_skill}",)

    opens, closes = request.customer_window
    options = []
    reasons = []
    for free_from, free_until in tech.availability:
        depart = max(request.earliest_departure, free_from)
        if depart >= free_until:
            continue
        arrive = depart + tech.outbound_minutes
        start = max(arrive, opens)
        finish = start + request.duration_minutes
        back = finish + tech.return_minutes

        # A later departure can never improve either deadline in this period.
        issues = []
        if finish > closes:
            issues.append(f"finish {clock(finish)} ({finish - closes} min past customer window)")
        if back > free_until:
            delays = []
            if free_until < tech.shift[1]:
                delays.append(f"{back - free_until} min past availability")
            if back > tech.shift[1]:
                delays.append(f"{back - tech.shift[1]} min overtime")
            issues.append(f"back {clock(back)} ({', '.join(delays)})")
        if issues:
            reasons.append(f"free {clock(free_from)}-{clock(free_until)}: {', '.join(issues)}")
            continue

        # Work backwards from both deadlines. Waiting at the customer can
        # absorb a departure delay without pushing the return any later.
        last_finish = min(closes, free_until - tech.return_minutes)
        latest = last_finish - request.duration_minutes - tech.outbound_minutes
        options.append(Option(tech.id, depart, latest, arrive, start, finish, back))

    if not options and not reasons:
        reasons.append(f"unavailable at or after {clock(request.earliest_departure)}")
    return options, tuple(reasons)


def plan(data: dict, *, earliest: str | None = None) -> Comparison:
    """Check all supplied technicians without assigning a visit or approving overtime."""
    request = parse_request(data, earliest)
    qualified = (t for t in request.technicians if request.required_skill in t.skills)
    nearest = min(qualified, key=lambda t: (t.outbound_minutes, t.id), default=None)

    options = []
    excluded = {}
    for tech in sorted(request.technicians, key=lambda t: t.id):
        trips, reasons = _assess(request, tech)
        if trips:
            options.extend(trips)
        else:
            excluded[tech.id] = reasons
    options.sort(key=lambda t: (t.back, t.technician, t.depart))
    return Comparison(request, nearest, tuple(options), excluded)
