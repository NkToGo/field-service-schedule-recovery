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
                data = json.loads(re.search(r'id="data">(.*?)</script>', page)[1])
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
            finally:
                server.shutdown()
                worker.join()
