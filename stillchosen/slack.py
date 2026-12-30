"""Slack: post previews, upload files into threads, read approval reactions."""
from __future__ import annotations

import json
import time
from pathlib import Path

from .config import ROOT, dry_run, env
from .http import request

API = "https://slack.com/api/"
FAKE_DIR = ROOT / ".local_storage" / "_slack"


def _call(method: str, **payload) -> dict:
    r = request("POST", API + method,
                headers={"Authorization": f"Bearer {env('SLACK_BOT_TOKEN')}",
                         "Content-Type": "application/json; charset=utf-8"},
                data=json.dumps(payload))
    data = r.json()
    if not data.get("ok"):
        raise RuntimeError(f"Slack {method} error: {data.get('error')} {data.get('response_metadata', '')}")
    return data


def _channel() -> str:
    return env("SLACK_CHANNEL_ID")


def post(text: str, thread_ts: str | None = None) -> str:
    if dry_run():
        FAKE_DIR.mkdir(parents=True, exist_ok=True)
        ts = f"{time.time():.6f}"
        with open(FAKE_DIR / "messages.log", "a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": ts, "thread": thread_ts, "text": text}) + "\n")
        return ts
    payload = {"channel": _channel(), "text": text, "unfurl_links": False, "unfurl_media": False}
    if thread_ts:
        payload["thread_ts"] = thread_ts
    return _call("chat.postMessage", **payload)["ts"]


def announce(text: str, at: float | None = None) -> None:
    """A finished-news message with the video preview, sent now or (Slack holds it) at `at`, in epoch seconds."""
    if at is None or at < time.time() + 60:
        at = None
    if dry_run():
        post(f"[at {at:.0f}] {text}" if at else text)
        return
    payload = {"channel": _channel(), "text": text, "unfurl_links": True, "unfurl_media": True}
    if at:
        _call("chat.scheduleMessage", post_at=int(at), **payload)
    else:
        _call("chat.postMessage", **payload)


def cancel_announcements(words: list[str]) -> None:
    """Take back messages that are waiting to go out and mention any of these words (a replaced video's ID)."""
    if dry_run():
        post(f"[cancel] {' '.join(words)}")
        return
    for m in _call("chat.scheduledMessages.list", channel=_channel(), limit=100).get("scheduled_messages", []):
        if any(w in m.get("text", "") for w in words):
            _call("chat.deleteScheduledMessage", channel=_channel(), scheduled_message_id=m["id"])
            print(f"[slack] took back a waiting message ({m['id']})")


def upload(path: Path, thread_ts: str | None = None, title: str | None = None, comment: str | None = None) -> None:
    """Slack's current upload flow (files.getUploadURLExternal -> PUT -> complete)."""
    path = Path(path)
    if dry_run():
        post(f"[file] {path.name} ({path.stat().st_size} bytes) {comment or ''}", thread_ts)
        return
    token = env("SLACK_BOT_TOKEN")
    size = path.stat().st_size
    r = request("POST", API + "files.getUploadURLExternal",
                headers={"Authorization": f"Bearer {token}"},
                data={"filename": path.name, "length": str(size)})
    info = r.json()
    if not info.get("ok"):
        raise RuntimeError(f"Slack upload URL error: {info.get('error')}")
    with open(path, "rb") as f:
        request("POST", info["upload_url"], data=f.read(), timeout=600)
    done = {"files": [{"id": info["file_id"], "title": title or path.name}], "channel_id": _channel()}
    if thread_ts:
        done["thread_ts"] = thread_ts
    if comment:
        done["initial_comment"] = comment
    _call("files.completeUploadExternal", **done)


def reactions(ts: str) -> set[str]:
    if dry_run():
        f = FAKE_DIR / "reactions.json"
        if f.exists():
            return set(json.loads(f.read_text()).get(ts, []))
        return set()
    r = request("GET", API + "reactions.get",
                headers={"Authorization": f"Bearer {env('SLACK_BOT_TOKEN')}"},
                params={"channel": _channel(), "timestamp": ts, "full": "true"})
    data = r.json()
    if not data.get("ok"):
        raise RuntimeError(f"Slack reactions.get error: {data.get('error')}")
    return {x["name"].split("::")[0] for x in data.get("message", {}).get("reactions", [])}


def decision(cfg: dict, ts: str) -> str | None:
    names = reactions(ts)
    s = cfg["slack"]
    if names & set(s["skip"]):
        return "skip"
    if names & set(s["reroll"]):
        return "reroll"
    if names & set(s["approve"]):
        return "approve"
    return None
