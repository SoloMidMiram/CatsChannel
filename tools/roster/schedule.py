"""Relative UTC timing of the owner-selected seven-slot follow-up."""

import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
creators = json.loads((REPO / "docs/discovery/cat-pilot-01/plan.json").read_text())[
    "nine_creator_discovery"
]["creators_in_slot_order"]
ORDER = (3, 7, 0, 2, 1, 5, 4)
OFFSETS = (1251, 14428, 27606, 40784, 53962, 67140, 80318)
CAP = 9
DAY = 86400


def schedule(start):
    return {
        "start": start,
        "deadline": start + DAY,
        "order": list(ORDER),
        "due": [start + n for n in OFFSETS],
    }


def validate(cfg, plan):
    ids = [c["channel_id"] for c in creators]
    if len(set(ids)) != len(ids) or len(ids) != 9 or cfg["channels"] != ids:
        raise ValueError("roster changed")
    expected = schedule(cfg["start"])
    if any(plan[k] != v for k, v in expected.items()) or cfg["deadline"] != expected["deadline"]:
        raise ValueError("cadence changed")
    if (
        cfg["owner_approved"] is not True
        or cfg["max_publications"] != CAP
        or cfg["per_channel"] != 1
        or cfg["limit_per_page"] != 3
        or cfg["already_qualified"] != 1
        or plan["already_confirmed"] != 2
        or plan["max_total"] != CAP
    ):
        raise PermissionError("window scope")
