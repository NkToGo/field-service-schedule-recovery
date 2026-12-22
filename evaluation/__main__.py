"""Verify the frozen report comparison without running either method."""

import argparse
import hashlib
from pathlib import Path

from .protocol import Briefing, decode

ROOT = Path(__file__).resolve().parents[1]
SOURCES = (
    "cases/pump-repair.json",
    "docs/report-comparison.md",
    "evaluation/__main__.py",
    "evaluation/condition.json",
    "evaluation/reports.json",
    "evaluation/answers.json",
    "evaluation/rules.py",
    "evaluation/protocol.py",
    "planner/inputs.py",
    "planner/__init__.py",
)


def fingerprint(root):
    digest = hashlib.sha256()
    for name in SOURCES:
        raw = (root / name).read_bytes().replace(b"\r\n", b"\n")
        digest.update(name.encode() + b"\0" + hashlib.sha256(raw).digest())
    return digest.hexdigest()


def verify_file(path, expected):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    if digest.hexdigest() != expected:
        raise ValueError(f"{path.name} differs from the declared file")


def slots(condition):
    methods = condition["methods"]
    for index, report in enumerate(condition["reports"]):
        for method in (methods if index % 2 == 0 else methods[::-1]):
            yield report, method


def check(root=ROOT):
    folder = root / "evaluation"
    if fingerprint(root) != (folder / "v1.sha256").read_text(encoding="ascii").strip():
        raise ValueError("Inputs differ from the frozen comparison")
    condition = decode((folder / "condition.json").read_text(encoding="utf-8"))
    reports = decode((folder / "reports.json").read_text(encoding="utf-8"))
    answers = decode((folder / "answers.json").read_text(encoding="utf-8"))
    ids = [r["id"] for r in reports]
    if ids != condition["reports"] or len(set(ids)) != len(ids) or set(ids) != set(answers):
        raise ValueError("Report order, IDs or answer key do not match")
    data = decode((root / condition["simulation"]).read_text(encoding="utf-8"))
    briefing = Briefing(data)
    for report in reports:
        if set(report) != {"id", "lines"}:
            raise ValueError("Reports may only contain an ID and lines")
        briefing.inputs(report["lines"])
        briefing.validate(answers[report["id"]], len(report["lines"]))
    return condition


def main():
    parser = argparse.ArgumentParser(prog="python -m evaluation", description=__doc__)
    parser.add_argument("--model", type=Path, help="local GGUF file to verify")
    parser.add_argument("--engine", type=Path, help="directory containing the local server and libraries")
    args = parser.parse_args()
    if (args.model is None) != (args.engine is None):
        parser.error("Supply --model and --engine together")
    try:
        condition = check()
        if args.model:
            runtime = condition["runtime"]
            verify_file(args.model, runtime["model_sha256"])
            for name, digest in runtime["engine_sha256"].items():
                verify_file(args.engine / name, digest)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    count = len(list(slots(condition)))
    print(f"{condition['id']} | {len(condition['reports'])} simulated reports | {count} planned slots")
    print("Local model and engine hashes verified." if args.model else "Runtime files not checked.")
    print("No trials run. No scores recorded.")


if __name__ == "__main__":
    main()
