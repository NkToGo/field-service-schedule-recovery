import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from planner.day import parse_day
from planner.day.check import check
from planner.day.decision import ApprovalConflict, Rejected, approve, export_proposal, reopen
from planner.day.recovery import recover

ROOT = Path(__file__).resolve().parents[1]
HALL = ROOT / "cases/hall-repair.json"
TEAM = ROOT / "cases/team-day.json"
MARKET = ROOT / "cases/move-market.json"
GAP = ROOT / "cases/market-uncovered.json"
LATE = ROOT / "cases/late-repairs.json"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


class DecisionTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)
        self.target = self.folder / "decision.json"
        self.proposal = self.folder / "proposal.json"

    def test_recheck_at_approval_and_reopen_from_independent_snapshots(self):
        original, proposal = read(TEAM), read(MARKET)
        with patch("planner.day.decision.check", wraps=check) as validator:
            saved = approve(self.target, original, proposal, overrun=("V101", "13:00"))
            self.assertEqual(validator.call_count, 1)
            original["visits"].clear()
            proposal["assignments"].clear()
            self.assertEqual(reopen(self.target), saved)
            self.assertEqual(validator.call_count, 2)
        self.assertEqual(saved.before, parse_day(read(TEAM)))
        self.assertEqual(saved.after, read(MARKET))
        self.assertEqual(saved.overrun, ("V101", "13:00"))
        self.assertEqual(saved.review.status, "complete")
        self.assertEqual(read(self.target)["before"], read(TEAM))
        self.assertEqual(read(self.target)["after"], read(MARKET))

    def test_new_finish_invalidates_previously_checked_proposal(self):
        day, proposal = read(TEAM), read(MARKET)
        self.assertEqual(check(parse_day(day), proposal, overrun=("V101", "13:00")).status, "complete")
        with self.assertRaisesRegex(Rejected, "V102.*13:16"):
            approve(self.target, day, proposal, overrun=("V101", "13:01"))
        self.assertFalse(self.target.exists())

    def test_recheck_current_drive_without_substituting_a_different_plan(self):
        data = read(HALL)
        result = recover(parse_day(data), absent=11)
        export_proposal(self.proposal, result, "option", 1)
        data["travel_minutes"]["Depot"]["Hall"] += 1
        with self.assertRaisesRegex(Rejected, "P1.*13:11"):
            approve(self.target, data, read(self.proposal), absent=11)
        self.assertFalse(self.target.exists())

    def test_partial_plan_requires_exact_acknowledgment_and_keeps_the_gap(self):
        for visits in [(), ("V103",), ("V301", "V301"), ("V301", "V103")]:
            with self.subTest(visits=visits), self.assertRaisesRegex(Rejected, "V301"):
                approve(self.target, read(TEAM), read(GAP), absent=38, reschedule=visits)
            self.assertFalse(self.target.exists())
        approve(self.target, read(TEAM), read(GAP), absent=38, reschedule=("V301",))
        saved = reopen(self.target)
        self.assertEqual(saved.review.status, "partial")
        self.assertEqual(saved.review.uncovered, ("V301",))
        self.assertEqual(saved.after, read(GAP))
        self.assertEqual(read(self.target)["reschedule"], ["V301"])

    def test_partial_overtime_request_needs_both_decisions(self):
        data = read(LATE)
        result = recover(parse_day(data), absent=7, consider_overtime={42: 10, 56: 15})
        request = result.requests[1].proposal()
        with self.assertRaisesRegex(Rejected, "overtime"):
            approve(self.target, data, request, absent=7, reschedule=("R2",))
        with self.assertRaisesRegex(Rejected, "R2"):
            approve(self.target, data, request, absent=7, overtime={42: 5})
        approve(self.target, data, request, absent=7, overtime={42: 5}, reschedule=("R2",))
        saved = reopen(self.target)
        self.assertEqual(saved.review.uncovered, ("R2",))
        self.assertEqual([(r.technician, r.overtime, r.limit) for r in saved.review.returns],
                         [(42, 5, 5), (56, 0, 0)])

    def test_duplicate_and_alternative_never_replace_a_decision_or_export(self):
        day = read(HALL)
        result = recover(parse_day(day), absent=11)
        export_proposal(self.proposal, result, "option", 2)
        second = read(self.proposal)
        self.assertEqual(second, result.options[1].proposal())
        with self.assertRaises(FileExistsError):
            export_proposal(self.proposal, result, "option", 1)
        self.assertEqual(read(self.proposal), second)
        first_save = approve(self.target, day, second, absent=11)
        self.assertFalse(first_save.reused)
        initial = self.target.read_bytes()
        retry = approve(self.target, day, second, absent=11)
        self.assertTrue(retry.reused)
        self.assertEqual(retry, first_save)
        with self.assertRaisesRegex(ApprovalConflict, "assignments"):
            approve(self.target, day, result.options[0].proposal(), absent=11)
        self.assertEqual(self.target.read_bytes(), initial)
        self.assertCountEqual(self.folder.iterdir(), [self.proposal, self.target])

    def test_equivalent_retry_uses_the_original_time_and_row_order(self):
        day, proposal = read(TEAM), read(MARKET)
        event = ("V101", "13:00")
        approve(self.target, day, proposal, overrun=event, overtime={14: 2, 38: 3})
        # A previous session saved the same decision in a different order.
        original = read(self.target)
        original["approved_at"] = "2024-01-02T03:04:05Z"
        self.target.write_text(json.dumps(original), encoding="utf-8")
        initial = self.target.read_bytes()
        day["technicians"].reverse()
        day["visits"].reverse()
        day["technicians"][0]["skills"].reverse()
        proposal["assignments"].reverse()
        with patch("planner.day.decision.check", wraps=check) as validator:
            retry = approve(self.target, day, proposal, overrun=event, overtime={38: 3, 14: 2})
            self.assertEqual(validator.call_count, 2)
        self.assertTrue(retry.reused)
        self.assertEqual(retry.approved_at, original["approved_at"])
        self.assertEqual(retry.after, read(MARKET))
        self.assertEqual(self.target.read_bytes(), initial)

    def test_feasible_changes_to_original_facts_or_allowances_are_conflicts(self):
        day, proposal = read(TEAM), read(MARKET)
        event = ("V101", "13:00")
        saved = approve(self.target, day, proposal, overrun=event)
        initial = self.target.read_bytes()
        changed = read(TEAM)
        changed["travel_minutes"]["Market"]["Depot"] += 1
        for reason, source, finish, limits in [
            ("original schedule", changed, event, {}),
            ("disruption", day, ("V101", "12:59"), {}),
            ("overtime allowances", day, event, {38: 1}),
        ]:
            with self.subTest(reason=reason), self.assertRaisesRegex(ApprovalConflict, reason):
                approve(self.target, source, proposal, overrun=finish, overtime=limits)
        self.assertEqual(self.target.read_bytes(), initial)
        self.assertEqual(reopen(self.target), saved)

    def test_gap_order_and_explicit_zero_do_not_change_the_decision(self):
        day = read(LATE)
        proposal = recover(parse_day(day), absent=7).options[0].proposal()
        saved = approve(self.target, day, proposal, absent=7, reschedule=("R1", "R2"))
        proposal["uncovered"].reverse()
        retry = approve(self.target, day, proposal, absent=7, reschedule=("R2", "R1"), overtime={42: 0})
        self.assertTrue(retry.reused)
        self.assertEqual(retry, saved)

    def test_retry_cannot_borrow_saved_authorization_or_rescheduling(self):
        day = read(LATE)
        result = recover(parse_day(day), absent=7, consider_overtime={42: 10, 56: 15})
        partial = result.requests[1].proposal()
        approve(self.target, day, partial, absent=7, reschedule=("R2",), overtime={42: 5})
        initial = self.target.read_bytes()
        with self.assertRaisesRegex(Rejected, "0 min authorized"):
            approve(self.target, day, partial, absent=7, reschedule=("R2",))
        with self.assertRaisesRegex(Rejected, "required IDs R2"):
            approve(self.target, day, partial, absent=7, overtime={42: 5})
        with self.assertRaisesRegex(ApprovalConflict, "uncovered visits"):
            approve(self.target, day, result.requests[0].proposal(), absent=7, overtime={42: 5, 56: 12})
        self.assertEqual(self.target.read_bytes(), initial)

    def test_unrelated_simulations_can_use_the_same_day(self):
        day = read(HALL)
        first, second = recover(parse_day(day), absent=11).options
        other = self.folder / "other.json"
        one = approve(self.target, day, first.proposal(), absent=11)
        two = approve(other, day, second.proposal(), absent=11)
        self.assertFalse(one.reused or two.reused)
        self.assertNotEqual(one.after, two.after)
        self.assertEqual(reopen(self.target), one)
        self.assertEqual(reopen(other), two)

    def test_unverifiable_file_never_counts_as_a_retry(self):
        day, proposal = read(TEAM), read(MARKET)
        event = ("V101", "13:00")
        approve(self.target, day, proposal, overrun=event)
        invalid = read(self.target)
        invalid["disruption"]["overrun"][1] = "13:01"
        for content in [b"{", MARKET.read_bytes(), json.dumps(invalid).encode()]:
            self.target.write_bytes(content)
            with self.assertRaisesRegex(Rejected, "cannot verify"):
                approve(self.target, day, proposal, overrun=event)
            self.assertEqual(content, self.target.read_bytes())

    def test_failed_write_leaves_no_decision_or_temporary_file(self):
        for operation in ["fsync", "link"]:
            with self.subTest(operation=operation), patch("os." + operation, side_effect=OSError):
                with self.assertRaises(OSError):
                    approve(self.target, read(TEAM), read(MARKET), overrun=("V101", "13:00"))
            self.assertFalse(list(self.folder.iterdir()))

    def test_reopen_rejects_malformed_or_infeasible_records(self):
        approve(self.target, read(TEAM), read(MARKET), overrun=("V101", "13:00"))
        data = read(self.target)
        allowance = {"technician": 14, "minutes": 5}
        for edit in [
            {"format": "unknown"}, {"approved_at": "yesterday"}, {"extra": True},
            {"authorized_overtime": [allowance, allowance]}, {"reschedule": ["V101"]},
            {"disruption": {"overrun": ["V101", "13:01"], "absent": None}},
            {"after": dict(read(MARKET), overtime={14: 20})},
        ]:
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                self.target.write_text(json.dumps(dict(data, **edit)), encoding="utf-8")
                reopen(self.target)
        self.target.write_text('{"format":1,"format":2}', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "duplicate JSON field"):
            reopen(self.target)

    def command(self, *args, code=0):
        run = subprocess.run([sys.executable, "-m", "planner.day", *args],
                             cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(run.returncode, code, run.stdout + run.stderr)
        return run.stdout if code == 0 else run.stderr

    def test_export_approve_and_reopen_without_input_files(self):
        output = self.folder / "local" / "hall.json"
        with tempfile.TemporaryDirectory() as source:
            day, plan = Path(source) / "day.json", Path(source) / "plan.json"
            day.write_bytes(HALL.read_bytes())
            preview = self.command(day, "--absent", "11", "--recover", "--export", "option", "1", plan)
            self.assertIn("for review only", preview)
            self.assertFalse(output.exists())
            saved = self.command(day, "--absent", "11", "--approve", plan, output)
            self.assertIn("Saved simulated approval", saved)
            self.assertIn("Tech 11 13:00-13:30 -> Tech 33 13:10-13:40", saved)
            retry = self.command(day, "--absent", "11", "--approve", plan, output)
            self.assertEqual(retry, saved.replace("Saved simulated", "Reused simulated", 1))
            self.command(day, "--absent", "11", "--recover", "--export", "option", "2", self.proposal)
            error = self.command(day, "--absent", "11", "--approve", self.proposal, output, code=1)
            self.assertIn("Approval conflict", error)
            self.assertIn("assignments", error)
            self.assertIn("--reopen", error)
        initial = output.read_bytes()
        opened = self.command(output, "--reopen")
        self.assertEqual(opened, saved.replace("Saved simulated", "Reopened simulated", 1))
        self.assertEqual(output.read_bytes(), initial)

    def test_overrun_finish_and_uncovered_work_stay_visible(self):
        saved = self.command(TEAM, "--overrun", "V101", "13:00", "--approve", MARKET, self.target)
        self.assertIn("Tech 14 12:15-12:55 -> Tech 14 12:15-13:00", saved)
        output = self.folder / "partial.json"
        args = (TEAM, "--absent", "38", "--approve", GAP, output)
        self.assertIn("V301", self.command(*args, code=1))
        self.command(*args, "--reschedule", "V301")
        opened = self.command(output, "--reopen")
        self.assertIn("PARTIAL", opened)
        self.assertIn("V301 | Market | Tech 38 13:20-13:50 -> uncovered | needs rescheduling", opened)

    def test_overtime_comparison_does_not_authorize_an_approval(self):
        self.command(LATE, "--absent", "7", "--recover", "--consider-overtime", "42", "10",
                     "--consider-overtime", "56", "15", "--export", "request", "1", self.proposal, code=1)
        self.assertEqual(set(read(self.proposal)), {"assignments", "uncovered"})
        approve_args = (LATE, "--absent", "7", "--approve", self.proposal, self.target)
        self.assertIn("0 min authorized", self.command(*approve_args, code=1))
        for minutes in ("11", "12"):
            self.command(*approve_args, "--authorize-overtime", "42", "5",
                         "--authorize-overtime", "56", minutes, code=1 if minutes == "11" else 0)
        opened = self.command(self.target, "--reopen")
        self.assertIn("Tech 56 | back 16:42 | overtime 12 min of 12 min authorized", opened)
        self.assertIn("Tech 42 | back 15:50 | overtime 5 min of 5 min authorized", opened)

    def test_invalid_or_ambiguous_commands_do_not_write(self):
        action = ("--approve", MARKET, self.target)
        event = ("--overrun", "V101", "13:00")
        allowance = ("--authorize-overtime", "14", "10")
        for args in [action, allowance, ("--reschedule", "V301"), ("--reopen", *event),
                     (*event, *action, *action), (*event, *action, *allowance, *allowance),
                     (*event, *action, "--overtime-limit", "14", "10"),
                     (*event, *action, "--consider-overtime", "14", "10"),
                     (*event, "--recover", "--export", "option", "0", self.target),
                     (*event, "--recover", "--export", "request", "1", self.target)]:
            with self.subTest(args=args):
                self.command(TEAM, *args, code=2)
                self.assertFalse(self.target.exists())
