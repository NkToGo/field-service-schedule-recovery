"""Independent lift visit for exercising the reader without using trial reports."""

LINES = ["The part is here.", "Tech 7 is free at 10:08."]
ANSWER = {"action": "delay", "technician": 7, "until": "10:08", "reason": None, "evidence": [2]}


def visit():
    tech = {
        "id": 7, "skills": ["lift"], "shift": ["08:00", "15:00"],
        "availability": [["09:00", "09:30"], ["10:00", "10:40"]],
        "outbound_minutes": 5, "return_minutes": 5,
    }
    return {
        "earliest_departure": "09:00", "required_skill": "lift",
        "duration_minutes": 20, "customer_window": ["09:00", "11:00"],
        "technicians": [tech, dict(tech, id=8, skills=["other"])],
    }
