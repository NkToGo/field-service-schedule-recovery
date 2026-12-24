"""Exhaustive comparison for small, valid examples. No planner dependencies."""

from dataclasses import dataclass
from itertools import product


def _minute(text):
    hours, minutes = map(int, text.split(":"))
    return hours * 60 + minutes


@dataclass(frozen=True)
class Schedule:
    stops: tuple[tuple[int, str, int], ...]
    uncovered: tuple[str, ...]
    changed: int
    movement: int
    driving: int
    returns: tuple[tuple[int, int], ...]
    overtime: tuple[tuple[int, int], ...]

    def order(self):
        # Sweep from zero overtime upwards. At equal time prefer more coverage.
        return (sum(minutes for _, minutes in self.overtime), len(self.uncovered),
                self.changed, self.movement, self.driving, self.stops)


def exhaustive(data, *, absent=None, overrun=None, consider_overtime=None):
    """Try every eligible technician and window minute, plus leaving each job open."""
    now = _minute(data["now"])
    travel = data["travel_minutes"]
    caps = consider_overtime or {}
    staff = {t["id"]: t for t in data["technicians"] if t["id"] != absent}
    shifts = {n: tuple(map(_minute, tech["shift"])) for n, tech in staff.items()}
    visits = {v["id"]: v for v in data["visits"]}
    original = {name: (v["technician"], _minute(v["start"])) for name, v in visits.items()}
    windows = {name: tuple(map(_minute, v["customer_window"])) for name, v in visits.items()}
    new_end = {overrun[0]: _minute(overrun[1])} if overrun else {}

    choices = []
    for name, visit in visits.items():
        if visit["locked"]:
            choices.append([original[name]])
            continue
        opens, closes = windows[name]
        starts = range(max(now, opens), closes - visit["duration_minutes"] + 1)
        choices.append([None] + [(n, start) for n, tech in staff.items()
                                 if visit["required_skill"] in tech["skills"] for start in starts])

    def evaluate(assignment):
        # Build a complete timetable before testing any connection.
        routes = {n: [] for n in staff}
        uncovered = []
        changed = movement = driving = 0
        for name, chosen in zip(visits, assignment):
            if chosen is None:
                uncovered.append(name)
                continue
            number, start = chosen
            if number not in routes:
                return None
            routes[number].append((start, name))
            changed += chosen != original[name]
            movement += abs(start - original[name][1])

        stops, returns, extra = [], [], []
        for number in sorted(staff):
            shift_start, shift_end = shifts[number]
            ready = max(now, shift_start)
            site = staff[number]["location"]
            for start, name in sorted(routes[number]):
                visit = visits[name]
                destination = visit["location"]
                if start >= now:
                    leg = travel[site][destination]
                    if start - ready < leg:
                        return None
                    driving += leg
                # Active work is already at the current site in a valid input.
                ready = new_end.get(name, start + visit["duration_minutes"])
                if ready > windows[name][1]:
                    return None
                site = destination
                stops.append((number, name, start))
            home = travel[site][data["depot"]]
            driving += home
            back = ready + home
            if back > shift_end + caps.get(number, 0):
                return None
            if back > shift_end:
                extra.append((number, back - shift_end))
            returns.append((number, back))
        return Schedule(tuple(stops), tuple(sorted(uncovered)), changed, movement,
                        driving, tuple(returns), tuple(extra))

    schedules = []
    examined = 0
    for assignment in product(*choices):
        examined += 1
        result = evaluate(assignment)
        if result is not None:
            schedules.append(result)

    # Rank all feasible timetables together, including those with uncovered work.
    schedules.sort(key=Schedule.order)
    regular, requests = [], []
    allocations = set()
    most_kept = -1
    for schedule in schedules:
        kept = len(schedule.stops)
        if schedule.overtime:
            if kept > most_kept:
                requests.append(schedule)
                most_kept = kept
        elif kept >= most_kept and len(regular) < 3:
            owners = frozenset((number, name) for number, name, _ in schedule.stops)
            if owners not in allocations:
                allocations.add(owners)
                regular.append(schedule)
                most_kept = kept
    # The sweep finds cheaper gains first. Display the highest coverage first.
    return regular, requests[::-1], examined
