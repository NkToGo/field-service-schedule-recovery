"""Rank regular-shift repairs and compare optional requests for extra time."""

from bisect import bisect_right
from dataclasses import dataclass
from itertools import product
from typing import NamedTuple

from .. import clock
from . import Day, Technician, Visit, _disruption
from .check import Check, Issue, _overtime_limits, check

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
    """The review always reflects the original shifts with zero overtime approved."""

    plan: Plan
    review: Check

    @property
    def overtime_needed(self) -> dict[int, int]:
        return {r.technician: r.overtime for r in self.review.returns if r.overtime}

    def proposal(self) -> dict:
        return _proposal(self.plan.stops, self.review.uncovered)


@dataclass(frozen=True)
class Recovery:
    options: tuple[Option, ...]
    conflicts: tuple[Issue, ...]
    requests: tuple[Option, ...] = ()


class _Route(NamedTuple):
    overtime: int
    plan: Plan


@dataclass(frozen=True)
class _Candidate:
    plan: Plan
    gaps: tuple[str, ...]
    extra: tuple[tuple[int, int], ...]

    @property
    def minutes(self) -> int:
        return sum(minutes for _, minutes in self.extra)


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
            finishes: dict[str, int], cap: int) -> dict[frozenset[str], _Route]:
    """Minimize extra minutes per subset, then use the regular plan ranking."""
    best = {}
    latest = tech.shift[1] + cap
    fixed = tuple(v for v in day.route(tech.id) if v.locked)
    ready = max(day.now, tech.shift[0])
    initial = ()
    if fixed and fixed[0].start < day.now:
        active, fixed = fixed[0], fixed[1:]
        ready = finishes.get(active.id, active.finish)
        if ready > active.customer_window[1] or ready > latest:
            return {}
        initial = (Stop(tech.id, active.id, active.start),)

    def visit_orders(location, prefixes, locks, remaining, taken):
        if not locks:
            home = day.travel_minutes[location][day.depot]
            # Scores strictly improve down the list. Use the best prefix that
            # fits the shift, or the earliest finish if all require overtime.
            count = bisect_right(prefixes, tech.shift[1] - home, key=lambda pair: pair[0])
            finish, path = prefixes[max(0, count - 1)]
            back = finish + home
            if back <= latest:
                plan = Plan(path.changed, path.start_change_minutes, path.drive_minutes + home, path.stops)
                route = _Route(max(0, back - tech.shift[1]), plan)
                if taken not in best or route < best[taken]:
                    best[taken] = route

        # A direct leg to the next lock or depot may be slower than going via
        # another job. Only prune this particular next stop if it cannot fit.
        for visit in locks[:1] + remaining:
            drive = day.travel_minutes[location][visit.location]
            deadline = locks[0].start if locks and not visit.locked else latest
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


def _candidates(day, flexible, finishes, absent, caps):
    staff = [t for t in day.technicians if t.id != absent]
    if any(v.locked and v.technician == absent for v in day.visits):
        return
    routes = {t.id: _routes(day, t, flexible, finishes, caps.get(t.id, 0)) for t in staff}
    # One choice per flexible visit, including the explicit uncovered choice.
    choices = [[None] + [t.id for t in staff if v.required_skill in t.skills] for v in flexible]
    for allocation in product(*choices):
        owners = {v.id: number for v, number in zip(flexible, allocation)}
        paths = []
        extra = []
        for tech in staff:
            subset = frozenset(name for name, owner in owners.items() if owner == tech.id)
            route = routes[tech.id].get(subset)
            if route is None:
                break
            paths.append(route.plan)
            if route.overtime:
                extra.append((tech.id, route.overtime))
        else:
            uncovered = tuple(name for name, owner in owners.items() if owner is None)
            plan = Plan(sum(p.changed for p in paths), sum(p.start_change_minutes for p in paths),
                        sum(p.drive_minutes for p in paths), tuple(s for p in paths for s in p.stops))
            yield _Candidate(plan, uncovered, tuple(extra))


def _requests(candidates: list[_Candidate], regular_gaps: int):
    """Find the fewest total extra minutes for each gain in coverage."""
    best = {}
    for candidate in candidates:
        gaps = len(candidate.gaps)
        if not candidate.extra or gaps >= regular_gaps:
            continue
        current = best.get(gaps)
        if current is None or (candidate.minutes, candidate.plan) < (current.minutes, current.plan):
            best[gaps] = candidate

    # Omit requests when the same or less time already covers more visits.
    minutes = None
    for gaps in sorted(best):
        candidate = best[gaps]
        if minutes is None or candidate.minutes < minutes:
            yield candidate
            minutes = candidate.minutes


def _verified(day, candidate: _Candidate, absent, overrun) -> Option:
    proposal = _proposal(candidate.plan.stops, candidate.gaps)
    review = check(day, proposal, absent=absent, overrun=overrun)
    option = Option(candidate.plan, review)
    needed = dict(candidate.extra)
    if (review.uncovered != candidate.gaps or len(review.changes) != candidate.plan.changed
            or option.overtime_needed != needed
            or [(i.technician, i.code) for i in review.issues] != [(t, "overtime") for t in needed]):
        raise RuntimeError("independent schedule check disagrees with recovery")
    if needed:
        # Test the exact request separately. Keep the unapproved review on the option.
        trial = check(day, proposal, absent=absent, overrun=overrun, overtime=needed)
        if trial.issues or trial.uncovered != review.uncovered or trial.changes != review.changes:
            raise RuntimeError("independent schedule check rejected the overtime request")
    return option


def recover(day: Day, *, absent: int | None = None, overrun: tuple[str, str] | None = None,
            consider_overtime: dict[int, int] | None = None) -> Recovery:
    """Keep regular options separate from coverage gains requiring approval."""
    if absent is None and overrun is None:
        raise ValueError("recovery requires an absence or an overrun")
    finishes = _disruption(day, absent, overrun)
    flexible = tuple(v for v in day.visits if not v.locked)
    if (len(day.technicians) > MAX_TECHNICIANS or len(day.visits) > MAX_VISITS
            or len(flexible) > MAX_FLEXIBLE):
        raise ValueError(f"recovery supports at most {MAX_TECHNICIANS} technicians, "
                         f"{MAX_VISITS} visits and {MAX_FLEXIBLE} flexible visits")

    caps = _overtime_limits({t.id: t for t in day.technicians}, consider_overtime)
    if absent in caps:
        raise ValueError("cannot request overtime for an absent technician")
    candidates = list(_candidates(day, flexible, finishes, absent, caps))
    regular = [c for c in candidates if not c.extra]
    conflicts = ()
    if not regular:
        # Diagnose fixed commitments in isolation. Never offer a broken lock.
        fixed = [Stop(v.technician, v.id, v.start) for v in day.visits if v.locked]
        proposal = _proposal(fixed, [v.id for v in flexible])
        review = check(day, proposal, absent=absent, overrun=overrun)
        if not review.issues:
            raise RuntimeError("recovery missed a feasible schedule with only fixed visits")
        conflicts = review.issues

    # If regular shifts are blocked, even restoring the fixed work is an improvement.
    fewest = min((len(c.gaps) for c in regular), default=len(flexible) + 1)
    ranked = sorted((c for c in regular if len(c.gaps) == fewest), key=lambda c: c.plan)
    options = tuple(_verified(day, c, absent, overrun) for c in ranked[:MAX_OPTIONS])
    requests = tuple(_verified(day, c, absent, overrun) for c in _requests(candidates, fewest))
    return Recovery(options, conflicts, requests)
