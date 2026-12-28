"""python tests/test_drip.py — one queued song a day, retries, skips, and tag limits."""
import json, os, sys, tempfile  # noqa: E401
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sp = Path(tempfile.mkdtemp()) / "t.json"
os.environ.update(STILLCHOSEN_DRY_RUN="1", STILLCHOSEN_STATE=str(sp))
from stillchosen import pipeline, slack, state as st, youtube  # noqa: E402
from stillchosen.config import load_config  # noqa: E402
cfg = load_config()
cfg["backlog"] = {"per_day": 1, "gap_hours": 0}
sp.write_text(json.dumps({"tracks": [{"id": c, "title": c, "status": "queued", "queue_order": n, "slack_ts": c}
                                     for n, c in enumerate("abcd")]}))
mode, posted = {"v": "ok"}, []


def fake(cfg, item):
    if mode["v"] != "fail":
        item["youtube_id"] = "yt" + item["id"]
        posted.append(item["id"])
    if mode["v"] == "short":
        raise RuntimeError("short failed")
    item["status"] = "approved"
    item["approved_at"] = pipeline.now(cfg).astimezone(pipeline.dt.timezone.utc).replace(tzinfo=None).isoformat() + "Z"


pipeline.publish_song_track = fake
slack.decision = lambda cfg, ts: "skip" if ts == "b" else None
run = lambda day: (os.environ.__setitem__("STILLCHOSEN_NOW", day), pipeline.drip(cfg))  # noqa: E731
get = lambda i: next(t for t in st.load()["tracks"] if t["id"] == i)  # noqa: E731
run("2026-12-28T12:00:00"); run("2026-12-28T22:30:00")  # noqa: E702
assert posted == ["a"]                                   # once a day, even late evening (next day in UTC)
mode["v"] = "fail"; run("2026-12-29T12:00:00")          # noqa: E702
assert get("b")["status"] == "skipped" and get("c")["status"] == "queued" and get("c")["queue_order"] > 3
mode["v"] = "short"
try:
    run("2026-12-29T16:00:00")
except RuntimeError:
    pass
assert posted == ["a", "d"] and get("d")["status"] == "approved"  # live song is never posted twice
mode["v"] = "fail"
for day in ("2027-01-02", "2027-01-03", "2027-01-04"):
    run(day + "T12:00:00")
assert get("c")["status"] == "failed"
sp.write_text(json.dumps({"tracks": [{"id": c, "title": c, "status": "queued", "queue_order": n, "slack_ts": c}
                                     for n, c in enumerate("vwxyz")]}))
mode["v"], cfg["backlog"] = "ok", {"per_day": 3, "gap_hours": 2.5}
posted.clear()
for hm in ("07:00", "08:00", "10:00", "13:00", "16:00", "23:00"):
    run(f"2027-01-06T{hm}:00")
assert posted == ["v", "w", "x"]                         # three a day, spaced out
run("2027-01-07T07:00:00")
assert posted[-1] == "y"
tags = youtube.clean_tags(["two words"] + [f"tag number {i} here" for i in range(60)] + ["a,b<c>"])
assert sum(len(t) + 2 for t in tags) + len(tags) <= 500 and youtube.clean_tags(["a,b<c>"]) == ["a bc"]
print("DRIP CHECKS PASSED")
