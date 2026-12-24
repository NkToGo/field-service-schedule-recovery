"""Exercise the actual no-replace write from two independent Python processes."""

import json
import multiprocessing
import os
import tempfile
import unittest
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from planner.day import parse_day
from planner.day.decision import ApprovalConflict, approve, reopen
from planner.day.recovery import recover

HALL = Path(__file__).resolve().parents[1] / "cases/hall-repair.json"


def _synchronize_writers(barrier):
    # Only in the two child processes. Both temporary files must be ready
    # before either writer can publish. The real filesystem decides who wins.
    link = os.link

    def publish(source, destination):
        barrier.wait(timeout=20)
        link(source, destination)

    os.link = publish


def _attempt(path, original, proposal):
    try:
        result = approve(path, original, proposal, absent=11)
    except ApprovalConflict:
        return "conflict", None, os.getpid()
    return "reused" if result.reused else "saved", result.approved_at, os.getpid()


class ApprovalRaceTests(unittest.TestCase):
    def race(self, same_proposal):
        day = json.loads(HALL.read_text(encoding="utf-8"))
        first, second = recover(parse_day(day), absent=11).options
        proposals = [first.proposal(), (first if same_proposal else second).proposal()]
        context = multiprocessing.get_context("spawn")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "decision.json"
            with ProcessPoolExecutor(max_workers=2, mp_context=context, initializer=_synchronize_writers,
                                     initargs=(context.Barrier(2),)) as pool:
                attempts = [pool.submit(_attempt, path, day, plan) for plan in proposals]
                outcomes = [attempt.result() for attempt in attempts]

            self.assertEqual(len({pid for _, _, pid in outcomes}), 2)
            states = [state for state, _, _ in outcomes]
            self.assertCountEqual(states, ["saved", "reused" if same_proposal else "conflict"])
            winner = states.index("saved")
            self.assertEqual(list(path.parent.iterdir()), [path])
            original_bytes = path.read_bytes()
            saved = reopen(path)
            self.assertEqual(saved.after, proposals[winner])
            self.assertEqual(saved.approved_at, outcomes[winner][1])
            if same_proposal:
                self.assertEqual(outcomes[0][1], outcomes[1][1])
            else:
                with self.assertRaises(ApprovalConflict):
                    approve(path, day, proposals[1 - winner], absent=11)
            retry = approve(path, day, proposals[winner], absent=11)
            self.assertTrue(retry.reused)
            self.assertEqual(retry, saved)
            self.assertEqual(path.read_bytes(), original_bytes)

    def test_simultaneous_identical_approvals(self):
        self.race(same_proposal=True)

    def test_simultaneous_different_approvals(self):
        self.race(same_proposal=False)
