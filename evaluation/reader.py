"""One bounded interpretation, followed by independent validation and grading."""

import json
import time

from . import rules
from .local import Failure, remaining
from .protocol import decode


def elapsed(start):
    return round((time.perf_counter() - start) * 1000, 3)


def _json(text, error):
    if isinstance(text, str):
        try:
            return decode(text)
        except (ValueError, RecursionError):
            pass
    raise Failure(error)


def _request(server, body, deadline, requests):
    remaining(deadline)
    entry = {"prompt_tokens": None, "completion_tokens": None, "status": "interrupted"}
    requests.append(entry)
    start = time.perf_counter()
    try:
        response = server.complete(body, deadline)
        remaining(deadline)
        if not isinstance(response, dict):
            raise Failure("invalid_response")
        usage = response.get("usage")
        if isinstance(usage, dict):
            for field in ("prompt_tokens", "completion_tokens"):
                count = usage.get(field)
                if type(count) is int and count >= 0:
                    entry[field] = count
        if response.get("model") != body["model"]:
            raise Failure("runtime_mismatch", stop=True)
        if (entry["completion_tokens"] or 0) > body["max_tokens"]:
            raise Failure("token_limit", stop=True)
        choices = response.get("choices")
        if not isinstance(choices, list) or len(choices) != 1 or not isinstance(choices[0], dict):
            raise Failure("invalid_response")
        choice = choices[0]
        message = choice.get("message")
        if choice.get("finish_reason") == "length":
            raise Failure("token_limit")
        if (not isinstance(message, dict) or message.get("role") != "assistant"
                or message.get("function_call") is not None):
            raise Failure("invalid_response")
        entry["status"] = "received"
        return choice.get("finish_reason"), message
    except Failure as exc:
        entry["status"] = exc.code
        raise
    finally:
        entry["elapsed_ms"] = elapsed(start)


def _tool(briefing, trace, source, name, args):
    entry = {"source": source, "name": name, "status": "interrupted"}
    trace.append(entry)
    start = time.perf_counter()
    try:
        if source == "agent":
            args = _json(args, "invalid_arguments")
        result = briefing.tool(name, args)
        entry.update(status="ok", arguments=args, option_count=len(result["options"]))
        return args, result
    except (ValueError, Failure):
        entry["status"] = "invalid_arguments"
        raise Failure("invalid_arguments") from None
    except Exception:
        entry["status"] = "tool_error"
        raise Failure("tool_error") from None
    finally:
        entry["elapsed_ms"] = elapsed(start)


def _call(message):
    calls = message.get("tool_calls")
    if (not isinstance(calls, list) or len(calls) != 1 or not isinstance(calls[0], dict)
            or message.get("content") not in (None, "")):
        raise Failure("malformed_tool")
    call = calls[0]
    function = call.get("function")
    if (set(call) - {"index", "type", "id", "function"} or call.get("index", 0) != 0
            or call.get("type") != "function" or not isinstance(call.get("id"), str)
            or not call["id"].strip() or not isinstance(function, dict)
            or set(function) != {"name", "arguments"}):
        raise Failure("malformed_tool")
    if function["name"] not in ("inspect", "preview"):
        raise Failure("unknown_tool")
    return call["id"], function["name"], function["arguments"]


def _agent(briefing, inputs, condition, server, deadline, slot):
    messages = [
        {"role": "system", "content": condition["system"]},
        {"role": "user", "content": json.dumps(inputs)},
    ]
    limits = condition["limits"]
    for _ in range(limits["requests_per_agent_slot"]):
        body = dict(condition["generation"], tools=condition["tools"], messages=messages)
        finish, message = _request(server, body, deadline, slot["requests"])
        if finish == "stop" and message.get("tool_calls") in (None, []):
            return _json(message.get("content"), "invalid")
        if finish != "tool_calls":
            raise Failure("malformed_tool" if "tool_calls" in message else "invalid_response")
        if len(slot["tools"]) >= limits["tools_per_agent_slot"]:
            raise Failure("tool_limit")
        call_id, name, raw = _call(message)
        remaining(deadline)
        args, result = _tool(briefing, slot["tools"], "agent", name, raw)
        # Reconstruct the validated call. Do not send back free text or private fields.
        call = {"id": call_id, "type": "function",
                "function": {"name": name, "arguments": json.dumps(args)}}
        messages.extend([
            {"role": "assistant", "content": None, "tool_calls": [call]},
            {"role": "tool", "tool_call_id": call_id, "content": json.dumps(result)},
        ])
    raise Failure("request_limit")


def attempt(slot, briefing, inputs, condition, server, campaign_deadline):
    """Time only the reader, validation and application preview. Grade separately."""
    start = time.perf_counter()
    deadline = min(campaign_deadline, start + condition["limits"]["seconds_per_slot"])
    try:
        remaining(deadline)
        if slot["method"] == "rules":
            decision = rules.interpret(inputs)
        else:
            decision = _agent(briefing, inputs, condition, server, deadline, slot)
        remaining(deadline)
        try:
            briefing.validate(decision, len(inputs["report"]))
        except ValueError:
            raise Failure("invalid") from None
        slot["decision"] = decision
        if decision["action"] != "refer":
            change = {k: decision[k] for k in ("action", "technician", "until")}
            _tool(briefing, slot["tools"], "application", "preview", change)
        remaining(deadline)
    finally:
        slot["elapsed_ms"] = elapsed(start)


def score(slot, briefing, expected, line_count):
    """Keep the protocol's primary outcome and any secondary evidence/preview errors."""
    decision = slot["decision"]
    previews = [t["arguments"] for t in slot["tools"]
                if t["source"] == "agent" and t["name"] == "preview" and t["status"] == "ok"]
    outcome = briefing.grade(expected, decision, line_count, method=slot["method"], previews=previews)
    flags = [] if outcome == "correct" else [outcome]
    if set(expected["evidence"]) != set(decision["evidence"]) and "wrong_evidence" not in flags:
        flags.append("wrong_evidence")
    if slot["method"] == "agent" and decision["action"] != "refer":
        change = {k: decision[k] for k in ("action", "technician", "until")}
        if change not in previews and "missing_preview" not in flags:
            flags.append("missing_preview")
    if slot["status"] == "completed":
        slot.update(outcome=outcome, flags=flags, score=int(outcome == "correct"))
    else:
        slot["flags"].extend(flags)
