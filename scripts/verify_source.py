"""Rebuild the Task 1181 extract from a local copy of the published archive."""

import argparse
import hashlib
import json
import re
from pathlib import Path
from zipfile import ZipFile

ARCHIVE_SHA256 = "a383c45063e1779d0657f1ff2dd4aa54e5bde38c26bb6c16b3eed9f98a10a470"
EVIDENCE = Path(__file__).resolve().parents[1] / "cases/task-1181/evidence.json"


def window(row, date):
    values = row.split("time window [")[1].split("]")[0].split(", ")
    if any(not value.startswith(date + "T") or not value.endswith(":00") for value in values):
        raise ValueError("Expected same-day time windows in whole minutes")
    return [value[11:16] for value in values]


def extract(stream):
    staff = {}
    task = None
    for raw in stream:
        if raw.startswith(b"Travel time:"):
            break
        if raw.startswith(b"Technician id "):
            staff[int(raw.split(b",", 1)[0].split()[-1])] = raw.decode().strip()
        elif raw.startswith(b"Task id 1181,"):
            task = raw.decode().strip()
    if not task:
        raise ValueError("Task 1181 missing")

    date = task.split("time window [")[1][:10]
    (skill,) = json.loads(task.split("skills ")[1].split(", duration")[0])
    listed = json.loads(task.split("relevant technician ids ")[1])
    regular = [n for n in listed if staff[n].endswith("investment option false")]
    qualified = sorted(n for n in regular if f'"{skill}"' in staff[n])

    # The travel table lists directed edges. Never infer the return trip.
    candidates = []
    edges = {}
    for number in qualified:
        candidate = {"id": number, "shift": window(staff[number], date)}
        candidates.append(candidate)
        edges[f"technician{number}task1181".encode()] = (candidate, "outbound_minutes")
        edges[f"task1181technician{number}".encode()] = (candidate, "return_minutes")

    for raw in stream:
        if b"1181" not in raw:
            continue
        key, _, value = raw.partition(b": ")
        if key in edges:
            candidate, field = edges.pop(key)
            if not re.fullmatch(rb"[0-9]+(?:\.0+)?", value.strip()):
                raise ValueError("Expected whole travel minutes")
            candidate[field] = int(value.split(b".")[0])
            if not edges:
                break
    if edges:
        raise ValueError("Missing travel times")

    return {
        "task": 1181,
        "date": date,
        "required_skill": skill,
        "duration_minutes": int(task.split("duration ")[1].split(",")[0]),
        "customer_window": window(task, date),
        "listed_count": len(listed),
        "regular_count": len(regular),
        "qualified_regulars": candidates,
    }


def verify(archive):
    digest = hashlib.sha256()
    with archive.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
        if digest.hexdigest() != ARCHIVE_SHA256:
            raise ValueError("Expected the original TDCData_instance.zip from Zenodo")
        with ZipFile(source) as bundle, bundle.open("TDCData.txt") as stream:
            actual = extract(stream)
    if actual != json.loads(EVIDENCE.read_text(encoding="utf-8")):
        raise ValueError("Extract does not match the published data")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    try:
        verify(parser.parse_args().archive)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print("Verified Task 1181, roster counts, qualifications, shifts and both travel legs.")
