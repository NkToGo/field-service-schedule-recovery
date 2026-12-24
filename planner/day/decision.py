"""Recheck, save and reopen one local simulated dispatch decision."""

import json
import os
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile

from ..__main__ import _unique_fields
from ..inputs import _array, _fields, _integer
from . import Day, _name, parse_day
from .check import Check, check
from .recovery import Recovery

FORMAT = "simulated-dispatch-approval-v1"
UTC_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


class Rejected(ValueError):
    """The proposed schedule still needs a dispatcher decision."""


@dataclass(frozen=True)
class Decision:
    approved_at: str
    before: Day
    after: dict
    absent: int | None
    overrun: tuple[str, str] | None
    review: Check


def _write_new(path: Path, data: dict):
    """Publish a complete file in one operation that cannot replace an existing path."""
    content = json.dumps(data, indent=2, allow_nan=False) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    stream = NamedTemporaryFile("w", dir=path.parent, encoding="utf-8", delete=False)
    try:
        with stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.link(stream.name, path)
    finally:
        Path(stream.name).unlink(missing_ok=True)


def export_proposal(path: Path, recovery: Recovery, kind: str, number: int):
    """Freeze the selected assignments without any simulated authorization."""
    if kind not in ("option", "request"):
        raise ValueError("choose option or request for export")
    choices = recovery.options if kind == "option" else recovery.requests
    if type(number) is not int or not 1 <= number <= len(choices):
        raise ValueError(f"no {kind} {number} to export")
    _write_new(path, choices[number - 1].proposal())


def _validate(record: dict) -> Decision:
    _fields(record, "decision", {"format", "approved_at", "before", "after", "disruption",
                                 "authorized_overtime", "reschedule"})
    if record["format"] != FORMAT:
        raise ValueError("unsupported decision format")
    timestamp = _name(record["approved_at"], "approved_at")
    datetime.strptime(timestamp, UTC_FORMAT)

    day = parse_day(record["before"])
    event = record["disruption"]
    _fields(event, "disruption", {"absent", "overrun"})
    absent = event["absent"]
    overrun = event["overrun"]
    if (absent is None) == (overrun is None):
        raise ValueError("approval requires one absence or overrun")
    if overrun is not None:
        overrun = tuple(_array(overrun, "overrun"))

    limits = {}
    for row in _array(record["authorized_overtime"], "authorized_overtime"):
        _fields(row, "authorization", {"technician", "minutes"})
        number = _integer(row["technician"], "overtime technician")
        if number in limits or number == absent:
            raise ValueError(f"duplicate or absent overtime technician {number}")
        limits[number] = row["minutes"]

    review = check(day, record["after"], absent=absent, overrun=overrun, overtime=limits)
    if review.issues:
        raise Rejected(" | ".join(
            f"Tech {i.technician} {i.visit or 'return'} | {i.code} | {i.detail}" for i in review.issues
        ))
    pending = [_name(v, "reschedule visit") for v in _array(record["reschedule"], "reschedule")]
    if sorted(pending) != sorted(review.uncovered):
        required = ", ".join(review.uncovered) or "none"
        raise Rejected(f"list each uncovered visit once for rescheduling | required IDs {required}")
    return Decision(timestamp, day, record["after"], absent, overrun, review)


def approve(path: Path, original: dict, proposal: dict, *, absent: int | None = None,
            overrun: tuple[str, str] | None = None, overtime: dict[int, int] | None = None,
            reschedule: tuple[str, ...] = ()) -> Decision:
    """Approve a specific proposal against supplied facts and separate allowances."""
    if overrun is not None and not isinstance(overrun, tuple):
        raise ValueError("overrun needs a visit ID and a new finish time")
    if overtime is not None and not isinstance(overtime, dict):
        raise ValueError("overtime must map technician IDs to authorized minutes")
    if not isinstance(reschedule, (list, tuple)):
        raise ValueError("reschedule must list the uncovered visit IDs")
    record = {
        "format": FORMAT,
        "approved_at": datetime.now(timezone.utc).strftime(UTC_FORMAT),
        "before": deepcopy(original),
        "disruption": {"absent": absent, "overrun": list(overrun) if overrun is not None else None},
        "after": deepcopy(proposal),
        "authorized_overtime": [{"technician": n, "minutes": m} for n, m in (overtime or {}).items()],
        "reschedule": list(reschedule),
    }
    decision = _validate(record)
    _write_new(path, record)
    return decision


def reopen(path: Path) -> Decision:
    """Validate the saved facts and assignments without consulting any input file."""
    record = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=_unique_fields)
    return _validate(record)
