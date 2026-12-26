"""Exercise the local board with temporary cases and real decision files."""

import json
import re
import shutil
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch

from planner import board
from planner.board_session import BoardServer, Session, read_example
from planner.day import decision, parse_day
from planner.day.decision import reopen
from planner.day.recovery import recover


def embedded(page):
    return json.loads(re.search(r'id="data">(.*?)</script>', page)[1])


class ApprovalTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "cases").mkdir()
        for name in ("team-day.json", "hall-repair.json"):
            shutil.copyfile(board.ROOT / "cases" / name, self.root / "cases" / name)
        self.session = Session(self.root)

    def offer(self, name, **event):
        day = parse_day(read_example(self.root, name))
        return [(self.session.offer(name, day, option, event), option.proposal())
                for option in recover(day, **event).options]

    def save(self, key, *gaps):
        return self.session.save({"choice": key, "reschedule": list(gaps)})

    def test_exact_choice_rechecked_then_reused_or_protected(self):
        (first, _), (second, chosen) = self.offer("hall-repair", absent=11)
        with patch.object(decision, "check", wraps=decision.check) as check:
            status, result = self.save(second)
            self.assertEqual(status, 200)
            self.assertEqual(check.call_count, 1)
            self.assertEqual(check.call_args.args[1], chosen)
        path = self.root / result["path"]
        self.assertEqual(path, self.root / "local/board/hall-repair-absent-11.json")
        self.assertFalse(result["reused"])
        content = path.read_bytes()
        saved = reopen(path)
        self.assertEqual(saved.after, chosen)
        self.assertEqual(saved.absent, 11)
        self.assertEqual(saved.approved_at, result["approved_at"])
        self.assertEqual(self.save(second), (200, {**result, "reused": True}))
        self.assertEqual(self.save(first)[0], 409)
        self.assertEqual(path.read_bytes(), content)

    def test_separate_data_directory_reopens_existing_decisions_and_ignores_its_cases(self):
        (first, _), _ = self.offer("hall-repair", absent=11)
        _, receipt = self.save(first)
        old = self.root / receipt["path"]
        original = old.read_bytes()
        with tempfile.TemporaryDirectory() as folder:
            bundle = Path(folder)
            shutil.copytree(self.root / "cases", bundle / "cases")
            (self.root / "cases/team-day.json").write_text("different", encoding="utf-8")
            self.session = Session(bundle, data_dir=self.root)
            key, = self.session.saved_keys()
            self.assertEqual(self.session.load(key).approved_at, receipt["approved_at"])
            day = embedded(board.render(self.session))["team-day"]
            choice = day["absences"][1]["options"][0]["choice"]
            status, result = self.save(choice, "V301")
            self.assertEqual(status, 200)
            self.assertEqual(reopen(self.root / result["path"]).review.uncovered, ("V301",))
            self.assertFalse((bundle / "local").exists())
            self.assertEqual(old.read_bytes(), original)
            (bundle / "cases/team-day.json").unlink()
            with self.assertRaises(FileNotFoundError):
                self.save(choice, "V301")

    def test_unreadable_saved_decision_cannot_be_confirmed_or_replaced(self):
        (key, _), _ = self.offer("hall-repair", absent=11)
        path = self.root / "local/board/hall-repair-absent-11.json"
        path.parent.mkdir(parents=True)
        path.write_bytes(b"partial write")
        status, result = self.save(key)
        self.assertEqual(status, 409)
        self.assertNotIn("approved_at", result)
        self.assertEqual(path.read_bytes(), b"partial write")

    def test_reject_stale_day_even_if_proposal_still_fits(self):
        (key, _), _ = self.offer("hall-repair", absent=11)
        original = read_example(self.root, "hall-repair")
        original["travel_minutes"]["Gate"]["Hall"] += 1
        (self.root / "cases/hall-repair.json").write_text(json.dumps(original), encoding="utf-8")
        self.assertEqual(self.save(key)[0], 409)
        self.session = Session(self.root)
        self.assertEqual(self.save(key)[0], 409)
        self.assertFalse((self.root / "local").exists())

    def test_gap_requires_an_explicit_matching_acknowledgment(self):
        (key, proposal), = self.offer("team-day", absent=38)
        for gaps in [(), ("V103",), ("V301", "V301")]:
            self.assertEqual(self.save(key, *gaps)[0], 400)
        self.assertFalse((self.root / "local").exists())
        status, result = self.save(key, "V301")
        self.assertEqual(status, 200)
        saved = reopen(self.root / result["path"])
        self.assertEqual(saved.review.status, "partial")
        self.assertEqual(saved.review.uncovered, ("V301",))
        self.assertEqual(saved.after, proposal)
        self.assertEqual(self.save(key)[0], 400)

    def test_overruns_keep_distinct_finish_times_and_zero_overtime(self):
        for finish in ("12:59", "13:00"):
            _, (key, proposal) = self.offer("team-day", overrun=("V101", finish))
            status, result = self.save(key)
            self.assertEqual(status, 200)
            saved = reopen(self.root / result["path"])
            self.assertEqual(saved.overrun, ("V101", finish))
            self.assertEqual(saved.after, proposal)
            self.assertTrue(all(r.limit == 0 for r in saved.review.returns))

    def test_reopen_uses_checked_snapshot_even_without_examples_or_search(self):
        examples = embedded(board.render(self.session))
        cases = [
            ("hall-repair", examples["hall-repair"]["absences"][0], 1),
            ("team-day", examples["team-day"]["absences"][1], 0),
            ("team-day", examples["team-day"]["overruns"][4], 1),
        ]
        expected = {}
        for name, row, rank in cases:
            option = row["options"][rank]
            gaps = [g["visit"] for g in option["gaps"]]
            status, result = self.save(option["choice"], *gaps)
            self.assertEqual(status, 200)
            path = self.root / result["path"]
            expected[path.stem] = (name, option, result, path.read_bytes())
        (self.root / "cases/hall-repair.json").unlink()
        (self.root / "cases/team-day.json").write_text("{", encoding="utf-8")
        fresh = Session(self.root)
        with patch.object(board, "recover", side_effect=AssertionError("unexpected search")):
            self.assertIsNone(embedded(board.render(fresh))["team-day"])
            entries = embedded(board.render(fresh, saved=""))["history"]
            self.assertCountEqual([e["key"] for e in entries], expected)
            for key, (name, option, result, raw) in expected.items():
                with patch.object(decision, "check", wraps=decision.check) as check:
                    view = embedded(board.render(fresh, saved=key))["record"]
                    check.assert_called_once()
                self.assertEqual(view["approved_at"], result["approved_at"])
                self.assertEqual(view["original"]["routes"], examples[name]["routes"])
                self.assertEqual(view["plan"]["routes"], option["routes"])
                self.assertEqual(view["plan"]["changes"], option["changes"])
                self.assertEqual(view["uncovered"], [g["visit"] for g in option["gaps"]])
                self.assertEqual((self.root / result["path"]).read_bytes(), raw)
        self.assertEqual(fresh.choices, {})

    def test_one_bad_record_cannot_hide_or_replace_another(self):
        self.assertEqual(self.session.saved_keys(), [])
        (choice, _), _ = self.offer("hall-repair", absent=11)
        _, receipt = self.save(choice)
        path = self.root / receipt["path"]
        raw = path.read_bytes()
        wrong_event = path.with_name("hall-repair-absent-33.json")
        wrong_day = path.with_name("team-day-absent-11.json")
        damaged = path.with_name("team-day-absent-38.json")
        wrong_event.write_bytes(raw)
        wrong_day.write_bytes(raw)
        damaged.write_bytes(b"broken")
        path.with_name("unrelated.json").write_bytes(raw)
        entries = embedded(board.render(self.session, saved=""))["history"]
        self.assertEqual(len(entries), 4)
        self.assertEqual([e["key"] for e in entries if "error" not in e], [path.stem])
        for other in (wrong_event, wrong_day, damaged):
            entry = embedded(board.render(self.session, saved=other.stem))["record"]
            self.assertIn("error", entry)
            self.assertNotIn("plan", entry)
        self.assertEqual(damaged.read_bytes(), b"broken")
        self.assertEqual(path.read_bytes(), raw)

    def test_saved_clock_and_route_order_are_independent_of_simulation_and_json_order(self):
        _, (choice, _) = self.offer("hall-repair", absent=11)
        _, result = self.save(choice)
        path = self.root / result["path"]
        record = json.loads(path.read_bytes())
        record["after"]["assignments"].reverse()
        path.write_text(json.dumps(record), encoding="utf-8")
        current = read_example(self.root, "hall-repair")
        current["now"] = "12:41"
        (self.root / "cases/hall-repair.json").write_text(json.dumps(current), encoding="utf-8")
        session = Session(self.root)
        self.assertEqual(embedded(board.render(session))["hall-repair"]["now"], 761)
        saved = embedded(board.render(session, saved=path.stem))["record"]
        self.assertEqual(saved["original"]["now"], 760)
        route = next(r for r in saved["plan"]["routes"] if r["tech"] == 22)
        self.assertEqual([s["id"] for s in route["stops"]], ["P2", "P1", "P3"])

    def test_reopen_refuses_lost_acknowledgment_and_disallowed_overtime(self):
        (choice, _), = self.offer("team-day", absent=38)
        _, result = self.save(choice, "V301")
        path = self.root / result["path"]
        saved = json.loads(path.read_bytes())
        for changes in ({"reschedule": []}, {"authorized_overtime": [{"technician": 14, "minutes": 5}]}):
            path.write_text(json.dumps({**saved, **changes}), encoding="utf-8")
            view = embedded(board.render(self.session, saved=path.stem))["record"]
            self.assertIn("error", view)
            self.assertNotIn("plan", view)

    def test_local_page_accepts_only_its_own_choices_and_never_serves_files(self):
        with BoardServer(self.root, board.render) as server:
            self.assertEqual(server.server_address[0], "127.0.0.1")
            worker = threading.Thread(target=server.serve_forever, args=(0.02,))
            worker.start()

            def request(path, data=None, **headers):
                client = HTTPConnection(*server.server_address, timeout=5)
                try:
                    client.request("GET" if data is None else "POST", path, data, headers)
                    response = client.getresponse()
                    return response.status, response.read().decode()
                finally:
                    client.close()

            try:
                status, page = request("/")
                self.assertEqual(status, 200)
                data = embedded(page)
                self.assertFalse(data["team-day"]["absences"][0]["options"])
                choice = data["hall-repair"]["absences"][0]["options"][1]["choice"]
                body = json.dumps({"choice": choice, "reschedule": []})
                headers = {"Content-Type": "application/json", "Origin": server.origin}
                for invalid in [{"Origin": "null"}, {"Host": "example.org"}, {"Content-Type": "text/plain"}]:
                    self.assertIn(request("/approve", body, **{**headers, **invalid})[0], (400, 403))
                for bad in ["{", "x" * 1025, body[:-1] + ', "choice": "other"}',
                            body[:-1] + ', "path": "other.json"}', body.replace("[]", "[1, null]")]:
                    self.assertEqual(request("/approve", bad, **headers)[0], 400)
                self.assertFalse((self.root / "local").exists())
                status, response = request("/approve", body, **headers)
                self.assertEqual(status, 200)
                path = json.loads(response)["path"]
                self.assertTrue((self.root / path).is_file())
                self.assertEqual(request("/" + path)[0], 404)
                self.assertEqual(request("/approve")[0], 404)
                self.assertEqual(request("/saved/../cases/hall-repair.json")[0], 404)
                self.assertEqual(request("/saved/hall-repair-absent-11.json")[0], 404)
                self.assertEqual(request("/saved", body, **headers)[0], 403)
                item, = embedded(request("/saved")[1])["history"]
                url = "/saved/" + item["key"]
                self.assertEqual(embedded(request(url)[1])["record"]["changed"], 2)
                (self.root / path).unlink()
                missing = embedded(request(url)[1])["record"]
                self.assertIn("missing", missing["error"])
                self.assertNotIn("plan", missing)
                self.assertEqual(embedded(request("/saved")[1])["history"], [])
            finally:
                server.shutdown()
                worker.join()
