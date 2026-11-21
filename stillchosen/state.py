"""Tiny JSON state file committed back to the repo after each run."""
from __future__ import annotations

import json
import os
from pathlib import Path

from .config import ROOT

STATE_PATH = Path(os.environ.get("STILLCHOSEN_STATE", ROOT / "state" / "tracks.json"))

EMPTY = {"tracks": [], "mixes": [], "eps": [], "ledger": {}, "counters": {"weekly": 0}}


def load() -> dict:
    if STATE_PATH.exists():
        data = json.loads(STATE_PATH.read_text(encoding="utf-8"))
        for k, v in EMPTY.items():
            data.setdefault(k, json.loads(json.dumps(v)))
        return data
    return json.loads(json.dumps(EMPTY))


def save(state: dict) -> None:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(STATE_PATH)


def pending_items(state: dict) -> list[dict]:
    """Tracks and mixes waiting on a Slack reaction."""
    items = [t for t in state["tracks"] if t.get("status") == "pending" and t.get("slack_ts")]
    items += [m for m in state["mixes"] if m.get("status") == "pending" and m.get("slack_ts")]
    return items


def minutes_used(state: dict, month_key: str) -> float:
    return state["ledger"].get(month_key, 0) / 60.0


def add_usage(state: dict, month_key: str, seconds: int) -> None:
    state["ledger"][month_key] = state["ledger"].get(month_key, 0) + int(seconds)
