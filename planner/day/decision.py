"""Recheck, save and reopen one local simulated dispatch decision."""

import json
import os
from copy import deepcopy
from dataclasses import dataclass, field, replace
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


class ApprovalConflict(Rejected):
    """Another valid approval already occupies this simulation's decision path."""


@dataclass(frozen=True)
class Decision:
    approved_at: str
    before: Day
    after: dict
    absent: int | None
    overrun: tuple[str, str] | None
    review: Check
    # Describes this call only. The original decision and its timestamp stay intact.
    reused: bool = field(default=False, compare=False)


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


def _facts(decision: Decision) -> dict:
    """Compare validated scheduling facts independently of file and row order."""
    return {
        "original schedule": decision.before,
        "disruption": (decision.absent, decision.overrun),
        "assignments": {a["visit"]: (a["technician"], a["start"])
                        for a in decision.after["assignments"]},
        "uncovered visits": frozenset(decision.review.uncovered),
        "overtime allowances": {r.technician: r.limit for r in decision.review.returns if r.limit},
    }


def _retry(path: Path, candidate: Decision) -> Decision:
    try:
        saved = reopen(path)
    except ValueError as error:
        raise Rejected(f"Existing file left unchanged | cannot verify {path} | {error}") from error
    original = _facts(saved)
    differences = [name for name, value in _facts(candidate).items() if value != original[name]]
    if differences:
        raise ApprovalConflict(f"{path} already holds a different decision"
                               f" | changed {', '.join(differences)} | inspect it with --reopen")
    return replace(saved, reused=True)


def approve(path: Path, original: dict, proposal: dict, *, absent: int | None = None,
            overrun: tuple[str, str] | None = None, overtime: dict[int, int] | None = None,
            reschedule: tuple[str, ...] = ()) -> Decision:
    """Approve once per path. A matching retry returns the verified original."""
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
    # Let the filesystem select one writer even if both callers started together.
    try:
        _write_new(path, record)
    except FileExistsError:
        if path.is_symlink() or not path.is_file():
            raise
        return _retry(path, decision)
    return decision


def reopen(path: Path) -> Decision:
    """Validate the saved facts and assignments without consulting any input file."""
    record = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=_unique_fields)
    return _validate(record)
