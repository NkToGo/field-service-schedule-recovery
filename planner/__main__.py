"""Compare replacement technicians for a simulated visit from a local JSON file."""

import argparse
import json
from pathlib import Path

from . import Comparison, clock, plan


def _unique_fields(pairs):
    data = {}
    for key, value in pairs:
        if key in data:
            raise ValueError(f"duplicate JSON field {key!r}")
        data[key] = value
    return data


def display(result: Comparison):
    request = result.request
    opens, closes = request.customer_window
    print(
        f"Simulated visit | {request.required_skill} | {request.duration_minutes} min | "
        f"customer {clock(opens)}-{clock(closes)} | earliest {clock(request.earliest_departure)}"
    )
    nearest = result.nearest_qualified
    if nearest is None:
        print("Nearest qualified: none")
    else:
        status = "excluded" if nearest.id in result.excluded else "feasible"
        print(f"Nearest qualified: {nearest.id} ({nearest.outbound_minutes} min out) - {status}")

    if result.options:
        print("\nFeasible departures (trip times shown for the first minute of each range)")
        print("Tech   Depart        Arrive   At customer   Back")
        for trip in result.options:
            depart = clock(trip.depart)
            if trip.latest_departure == trip.depart:
                depart += " only"
            else:
                depart += f"-{clock(trip.latest_departure)}"
            print(
                f"{trip.technician:>4}   {depart:11}   {clock(trip.arrive)}    "
                f"{clock(trip.start)}-{clock(trip.finish)}   {clock(trip.back)}"
            )
    else:
        print("\nNo feasible replacement.")
    if result.excluded:
        print("\nExcluded")
        for technician, reasons in result.excluded.items():
            for reason in reasons:
                print(f"{technician:>4}   {reason}")
    print("\nNo assignment made. No overtime approved.")


def main():
    parser = argparse.ArgumentParser(prog="python -m planner", description=__doc__)
    parser.add_argument("case", type=Path, help="path to the visit and technician data")
    parser.add_argument("--earliest", metavar="HH:MM", help="override the earliest departure")
    args = parser.parse_args()
    try:
        text = args.case.read_text(encoding="utf-8-sig")
        data = json.loads(text, object_pairs_hook=_unique_fields)
        result = plan(data, earliest=args.earliest)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    display(result)


if __name__ == "__main__":
    main()
