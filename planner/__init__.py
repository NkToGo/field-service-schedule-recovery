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
class Attempt:
    """Earliest trip in one free period, including any missed deadlines."""

    depart: int
    arrive: int
    start: int
    finish: int
    back: int
    customer_late: int
    past_availability: int
    overtime: int

    def issues(self) -> list[str]:
        issues = []
        if self.customer_late:
            issues.append(f"finish {clock(self.finish)} ({self.customer_late} min past customer window)")
        delays = []
        if self.past_availability:
            delays.append(f"{self.past_availability} min past availability")
        if self.overtime:
            delays.append(f"{self.overtime} min overtime")
        if delays:
            issues.append(f"back {clock(self.back)} ({', '.join(delays)})")
        return issues


@dataclass(frozen=True)
class Comparison:
    request: Request
    nearest_qualified: Technician | None
    options: tuple[Option, ...]
    excluded: dict[int, tuple[str, ...]]
    attempts: dict[int, tuple[Attempt, ...]]


def clock(minutes: int) -> str:
    days, minutes = divmod(minutes, 24 * 60)
    time = f"{minutes // 60:02d}:{minutes % 60:02d}"
    return f"{time} (+{days}d)" if days else time


def _assess(
    request: Request, tech: Technician,
) -> tuple[list[Option], tuple[str, ...], tuple[Attempt, ...]]:
    if not request.qualified(tech):
        return [], (f"missing skill {request.required_skill}",), ()

    opens, closes = request.customer_window
    options = []
    reasons = []
    attempts = []
    for free_from, free_until in tech.availability:
        depart = max(request.earliest_departure, free_from)
        if depart >= free_until:
            continue
        arrive = depart + tech.outbound_minutes
        start = max(arrive, opens)
        finish = start + request.duration_minutes
        back = finish + tech.return_minutes

        # A later departure can never improve either deadline in this period.
        trip = Attempt(
            depart, arrive, start, finish, back,
            customer_late=max(0, finish - closes),
            past_availability=max(0, back - free_until) if free_until < tech.shift[1] else 0,
            overtime=max(0, back - tech.shift[1]),
        )
        attempts.append(trip)
        issues = trip.issues()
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
    return options, tuple(reasons), tuple(attempts)


def plan(data: dict, *, earliest: str | None = None) -> Comparison:
    """Check all supplied technicians without assigning a visit or approving overtime."""
    request = parse_request(data, earliest)
    qualified = (t for t in request.technicians if request.qualified(t))
    nearest = min(qualified, key=lambda t: (t.outbound_minutes, t.id), default=None)

    options = []
    excluded = {}
    attempts = {}
    for tech in sorted(request.technicians, key=lambda t: t.id):
        trips, reasons, attempts[tech.id] = _assess(request, tech)
        if trips:
            options.extend(trips)
        else:
            excluded[tech.id] = reasons
    options.sort(key=lambda t: (t.back, t.technician, t.depart))
    return Comparison(request, nearest, tuple(options), excluded, attempts)
