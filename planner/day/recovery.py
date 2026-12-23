"""Rank small same-day repairs within regular shifts, then check each recommendation."""

from dataclasses import dataclass
from itertools import product
from typing import NamedTuple

from .. import clock
from . import Day, Technician, Visit, _disruption
from .check import Check, Issue, check

MAX_TECHNICIANS = 4
MAX_VISITS = 8
MAX_FLEXIBLE = 4
MAX_OPTIONS = 3


class Stop(NamedTuple):
    technician: int
    visit: str
    start: int


@dataclass(frozen=True, order=True)
class Plan:
    """Compare equal-coverage plans in field order, including a stable final tie."""

    changed: int
    start_change_minutes: int
    drive_minutes: int
    stops: tuple[Stop, ...]


def _proposal(stops, uncovered):
    return {
        "assignments": [
            {"visit": s.visit, "technician": s.technician, "start": clock(s.start)}
            for s in stops
        ],
        "uncovered": list(uncovered),
    }


@dataclass(frozen=True)
class Option:
    plan: Plan
    review: Check

    def proposal(self) -> dict:
        return _proposal(self.plan.stops, self.review.uncovered)


@dataclass(frozen=True)
class Recovery:
    options: tuple[Option, ...]
    conflicts: tuple[Issue, ...]


def _extend(prefixes: list[tuple[int, Plan]], tech: Technician, visit: Visit,
            drive: int, deadline: int) -> list[tuple[int, Plan]]:
    """Keep earlier finishes unless a later one improves this route's score."""
    opens, closes = visit.customer_window
    first = max(opens, prefixes[0][0] + drive)
    last = min(closes, deadline) - visit.duration_minutes
    if visit.locked:
        first = max(first, visit.start)
        last = min(last, visit.start)

    choices = []
    index = 0
    for start in range(first, last + 1):
        # Prefixes finish progressively later and strictly improve in score.
        # The last one that can reach this start is therefore the best.
        while index + 1 < len(prefixes) and prefixes[index + 1][0] + drive <= start:
            index += 1
        prefix = prefixes[index][1]
        changed = tech.id != visit.technician or start != visit.start
        plan = Plan(prefix.changed + int(changed),
                    prefix.start_change_minutes + abs(start - visit.start),
                    prefix.drive_minutes + drive,
                    prefix.stops + (Stop(tech.id, visit.id, start),))
        if not choices or plan < choices[-1][1]:
            choices.append((start + visit.duration_minutes, plan))
    return choices


def _routes(day: Day, tech: Technician, flexible: tuple[Visit, ...],
            finishes: dict[str, int]) -> dict[frozenset[str], Plan]:
    """Best route per subset, interleaving flexible work with the ordered locks."""
    best = {}
    fixed = tuple(v for v in day.route(tech.id) if v.locked)
    ready = max(day.now, tech.shift[0])
    initial = ()
    if fixed and fixed[0].start < day.now:
        active, fixed = fixed[0], fixed[1:]
        ready = finishes.get(active.id, active.finish)
        if ready > active.customer_window[1] or ready > tech.shift[1]:
            return {}
        initial = (Stop(tech.id, active.id, active.start),)

    def visit_orders(location, prefixes, locks, remaining, taken):
        if not locks:
            home = day.travel_minutes[location][day.depot]
            for finish, path in reversed(prefixes):
                if finish + home <= tech.shift[1]:
                    route = Plan(path.changed, path.start_change_minutes, path.drive_minutes + home, path.stops)
                    if taken not in best or route < best[taken]:
                        best[taken] = route
                    break

        # A direct leg to the next lock or depot may be slower than going via
        # another job. Only prune this particular next stop if it cannot fit.
        for visit in locks[:1] + remaining:
            drive = day.travel_minutes[location][visit.location]
            deadline = locks[0].start if locks and not visit.locked else tech.shift[1]
            choices = _extend(prefixes, tech, visit, drive, deadline)
            if not choices:
                continue
            if visit.locked:
                visit_orders(visit.location, choices, locks[1:], remaining, taken)
            else:
                rest = tuple(v for v in remaining if v.id != visit.id)
                visit_orders(visit.location, choices, locks, rest, taken | {visit.id})

    eligible = tuple(v for v in flexible if v.required_skill in tech.skills)
    visit_orders(tech.location, [(ready, Plan(0, 0, 0, initial))], fixed, eligible, frozenset())
    return best


def _candidates(day, flexible, finishes, absent):
    staff = [t for t in day.technicians if t.id != absent]
    if any(v.locked and v.technician == absent for v in day.visits):
        return
    routes = {t.id: _routes(day, t, flexible, finishes) for t in staff}
    # One choice per flexible visit, including the explicit uncovered choice.
    choices = [[None] + [t.id for t in staff if v.required_skill in t.skills] for v in flexible]
    for allocation in product(*choices):
        owners = {v.id: number for v, number in zip(flexible, allocation)}
        paths = []
        for tech in staff:
            subset = frozenset(name for name, owner in owners.items() if owner == tech.id)
            path = routes[tech.id].get(subset)
            if path is None:
                break
            paths.append(path)
        else:
            uncovered = tuple(name for name, owner in owners.items() if owner is None)
            plan = Plan(sum(p.changed for p in paths), sum(p.start_change_minutes for p in paths),
                        sum(p.drive_minutes for p in paths), tuple(s for p in paths for s in p.stops))
            yield plan, uncovered


def recover(day: Day, *, absent: int | None = None,
            overrun: tuple[str, str] | None = None) -> Recovery:
    """Return up to three distinct allocations at the highest feasible coverage."""
    if absent is None and overrun is None:
        raise ValueError("recovery requires an absence or an overrun")
    finishes = _disruption(day, absent, overrun)
    flexible = tuple(v for v in day.visits if not v.locked)
    if (len(day.technicians) > MAX_TECHNICIANS or len(day.visits) > MAX_VISITS
            or len(flexible) > MAX_FLEXIBLE):
        raise ValueError(f"recovery supports at most {MAX_TECHNICIANS} technicians, "
                         f"{MAX_VISITS} visits and {MAX_FLEXIBLE} flexible visits")

    candidates = list(_candidates(day, flexible, finishes, absent))
    if not candidates:
        # Diagnose fixed commitments in isolation. Never offer a broken lock.
        fixed = [Stop(v.technician, v.id, v.start) for v in day.visits if v.locked]
        proposal = _proposal(fixed, [v.id for v in flexible])
        review = check(day, proposal, absent=absent, overrun=overrun)
        if not review.issues:
            raise RuntimeError("recovery missed a feasible schedule with only fixed visits")
        return Recovery((), review.issues)

    fewest = min(len(gaps) for _, gaps in candidates)
    ranked = sorted((p, gaps) for p, gaps in candidates if len(gaps) == fewest)
    options = []
    for plan, gaps in ranked[:MAX_OPTIONS]:
        review = check(day, _proposal(plan.stops, gaps), absent=absent, overrun=overrun)
        if review.issues or review.uncovered != gaps or len(review.changes) != plan.changed:
            raise RuntimeError("independent schedule check disagrees with recovery")
        options.append(Option(plan, review))
    return Recovery(tuple(options), ())
