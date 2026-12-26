"""Local approvals for the two simulated days. Never serve files from disk."""

import json
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .__main__ import _unique_fields
from .day import Day, parse_day
from .day.decision import ApprovalConflict, Rejected, approve
from .day.recovery import Option
from .inputs import _fields


def read_example(root: Path, name: str) -> dict:
    source = (root / "cases" / f"{name}.json").read_text(encoding="utf-8")
    return json.loads(source, object_pairs_hook=_unique_fields)


class Session:
    def __init__(self, root: Path):
        self.root = root
        self.choices = {}

    def offer(self, name: str, day: Day, option: Option, event: dict) -> str:
        # A choice is valid for this page's inputs and exact stops, regardless of rank.
        key = secrets.token_urlsafe(24)
        self.choices[key] = (name, day, option.proposal(), event)
        return key

    def save(self, request: dict) -> tuple[int, dict]:
        _fields(request, "approval", {"choice", "reschedule"})
        key, pending = request["choice"], request["reschedule"]
        if (not isinstance(key, str) or not isinstance(pending, list)
                or not all(isinstance(v, str) for v in pending)):
            raise ValueError("invalid approval")
        if key not in self.choices:
            return 409, {"error": "This preview has expired. Reload the board and review the plan again."}
        name, day, proposal, event = self.choices[key]
        original = read_example(self.root, name)
        if parse_day(original) != day:
            return 409, {"error": "The original day changed. Restart the board and review the new day."}
        if sorted(pending) != sorted(proposal["uncovered"]):
            return 400, {"error": "Acknowledge every uncovered visit before approving."}

        # All alternatives and retries for one incident share a single decision file.
        incident = (f"absent-{event['absent']}" if "absent" in event
                    else "overrun-" + event["overrun"][1].replace(":", ""))
        path = Path("local/board") / f"{name}-{incident}.json"
        try:
            decision = approve(self.root / path, original, proposal, **event, reschedule=pending)
        except ApprovalConflict:
            return 409, {"error": f"A different decision is already saved in {path.as_posix()}. "
                                  "It has not been replaced."}
        except Rejected:
            return 409, {"error": "The proposal or existing decision failed its check. No changes were saved."}
        return 200, {"choice": key, "path": path.as_posix(), "approved_at": decision.approved_at,
                     "reused": decision.reused}


class BoardServer(ThreadingHTTPServer):
    def __init__(self, root: Path, render):
        self.session = Session(root)
        self.page = render(self.session).encode("utf-8")
        super().__init__(("127.0.0.1", 0), _Handler)
        self.host = f"127.0.0.1:{self.server_port}"
        self.origin = "http://" + self.host


class _Handler(BaseHTTPRequestHandler):
    timeout = 10

    def log_request(self, *args):
        # Keep the launch address visible without printing each browser interaction.
        pass

    def _send(self, status, data):
        page = isinstance(data, bytes)
        body = data if page else json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", ("text/html" if page else "application/json") + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'; "
                         "style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path != "/" or self.headers.get("Host") != self.server.host:
            return self._send(404, {"error": "Unknown page."})
        self._send(200, self.server.page)

    def do_POST(self):
        if (self.path != "/approve" or self.headers.get("Host") != self.server.host
                or self.headers.get("Origin") != self.server.origin):
            return self._send(403, {"error": "Use the local board to approve a plan."})
        length = self.headers.get("Content-Length", "")
        if (self.headers.get_content_type() != "application/json" or "Transfer-Encoding" in self.headers
                or not length.isdecimal() or len(length) > 4 or not 0 < int(length) <= 1024):
            return self._send(400, {"error": "Invalid approval request."})
        try:
            body = self.rfile.read(int(length))
            if len(body) != int(length):
                raise ValueError("incomplete approval")
            request = json.loads(body.decode("utf-8"), object_pairs_hook=_unique_fields)
            status, result = self.server.session.save(request)
        except ValueError:
            return self._send(400, {"error": "Could not validate the request or the simulated day."})
        except OSError:
            return self._send(500, {"error": "Could not read the day or save the decision. Check local file access."})
        self._send(status, result)
