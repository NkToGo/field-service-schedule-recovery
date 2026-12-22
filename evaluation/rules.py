"""Conservative baseline for explicit, single-technician status reports."""

import re

TECH = re.compile(r"\btech(?:nician)?\s+([0-9]+)\b", re.I)
UNCERTAIN = re.compile(r"\b(may|might|maybe|possibly|probably|unsure)\b|\?", re.I)
ABSENCE = re.compile(r"(?:absent|out|unavailable) (?:today|for (?:the rest of )?the day)", re.I)
DELAY = re.compile(r"(?:delayed until|unavailable until|free at|available at) ([0-9]{2}:[0-9]{2})", re.I)


def interpret(inputs):
    lines = inputs["report"]
    roster = {t["id"] for t in inputs["visit"]["technicians"]}
    mentions = [(line["line"], int(n)) for line in lines for n in TECH.findall(line["text"])]

    def refer(reason, refs):
        return {"action": "refer", "technician": None, "until": None,
                "reason": reason, "evidence": sorted(set(refs))}

    all_lines = [line["line"] for line in lines]
    if not mentions:
        return refer("missing_id", all_lines)
    if any(n not in roster for _, n in mentions):
        return refer("unknown_id", [i for i, n in mentions if n not in roster])
    if any(UNCERTAIN.search(line["text"]) for line in lines):
        return refer("uncertain", all_lines)

    matches = []
    for line in lines:
        text = line["text"].strip().rstrip(".")
        tech = TECH.match(text)
        if not tech:
            continue
        status = re.sub(r"^is\s+", "", text[tech.end():].strip(), flags=re.I)
        delay = DELAY.fullmatch(status)
        if delay or ABSENCE.fullmatch(status):
            matches.append({
                "action": "delay" if delay else "absent",
                "technician": int(tech[1]), "until": delay[1] if delay else None,
                "reason": None, "evidence": [line["line"]],
            })
    if len(matches) == 1 and len(mentions) == 1:
        return matches[0]
    return refer("conflict" if len(matches) > 1 else "unclear", all_lines)
