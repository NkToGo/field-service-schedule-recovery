"""Local approvals for the two simulated days. Never serve files from disk."""

import json
import re
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .__main__ import _unique_fields
from .day import Day, parse_day
from .day.decision import ApprovalConflict, Decision, Rejected, approve, reopen
from .day.recovery import Option
from .inputs import _fields
from .paths import data_root

# The two schematics have fixed locations and three technician lanes.
SITES = {"team-day": {"Mill", "Clinic", "Market", "School"},
         "hall-repair": {"Hall", "Shop", "Gate", "Pool"}}
KEY = re.compile(r"(team-day|hall-repair)-(?:absent-[0-9]+|overrun-[0-9]{4})")


def check_layout(name: str, day: Day):
    sites = SITES[name]
    if (day.depot != "Depot" or len(day.technicians) != 3
            or {v.location for v in day.visits} != sites
            or any(t.location != day.depot and t.location not in sites for t in day.technicians)):
        raise ValueError(f"{name} does not match the route map")


def _key(name, absent=None, overrun=None):
    incident = f"absent-{absent}" if absent is not None else "overrun-" + overrun[1].replace(":", "")
    return f"{name}-{incident}"


def read_example(root: Path, name: str) -> dict:
    source = (root / "cases" / f"{name}.json").read_text(encoding="utf-8")
    return json.loads(source, object_pairs_hook=_unique_fields)


class Session:
    def __init__(self, root: Path, *, data_dir: Path | None = None):
        self.root = root
        self.data_dir = data_dir if data_dir is not None else data_root(root)
        self.choices = {}

    def _folder(self) -> Path:
        folder = self.data_dir.resolve() / "local/board"
        try:
            target = folder.resolve()
        except RuntimeError as error:
            raise OSError("Cannot resolve decision folder") from error
        if target != folder:
            raise OSError("The decision folder must be local to the board.")
        return folder

    def saved_keys(self) -> list[str]:
        folder = self._folder()
        try:
            return sorted(p.stem for p in folder.iterdir() if p.suffix == ".json" and KEY.fullmatch(p.stem))
        except FileNotFoundError:
            return []

    def load(self, key: str) -> Decision:
        match = KEY.fullmatch(key)
        if not match:
            raise ValueError("unknown incident")
        path = self._folder() / (key + ".json")
        if path.is_symlink() or path.resolve() != path or not path.is_file():
            raise FileNotFoundError(key)
        saved = reopen(path)
        name, day = match[1], saved.before
        if _key(name, saved.absent, saved.overrun) != key:
            raise ValueError("incident does not match the decision file")
        # A valid command-line decision can still be outside the board's layouts.
        check_layout(name, day)
        if (any(r.limit for r in saved.review.returns)
                or any(v.technician != saved.absent for v in day.visits if v.id in saved.review.uncovered)):
            raise ValueError("unsupported board decision")
        return saved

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
        path = self._folder() / (_key(name, **event) + ".json")
        relative = "local/board/" + path.name
        try:
            decision = approve(path, original, proposal, **event, reschedule=pending)
        except ApprovalConflict:
            return 409, {"error": f"A different decision is already saved in {relative}. "
                                  "It has not been replaced."}
        except Rejected:
            return 409, {"error": "The proposal or existing decision failed its check. No changes were saved."}
        return 200, {"choice": key, "path": relative, "approved_at": decision.approved_at,
                     "reused": decision.reused}


class BoardServer(ThreadingHTTPServer):
    def __init__(self, root: Path, render, *, data_dir: Path | None = None):
        self.session = Session(root, data_dir=data_dir)
        self.render = render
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
        if self.headers.get("Host") == self.server.host:
            if self.path == "/":
                return self._send(200, self.server.page)
            key = self.path.removeprefix("/saved/")
            if self.path == "/saved" or (self.path.startswith("/saved/") and KEY.fullmatch(key)):
                # Read and validate again even if this page was just listed.
                page = self.server.render(self.server.session, saved="" if self.path == "/saved" else key)
                return self._send(200, page.encode("utf-8"))
        self._send(404, {"error": "Unknown page."})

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
