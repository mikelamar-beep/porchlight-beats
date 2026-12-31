"""python tests/test_drip.py — one queued song a day, retries, skips, and tag limits."""
import datetime as dt
import json, os, sys, tempfile  # noqa: E401
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sp = Path(tempfile.mkdtemp()) / "t.json"
os.environ.update(STILLCHOSEN_DRY_RUN="1", STILLCHOSEN_STATE=str(sp))
from stillchosen import pipeline, slack, state as st, youtube  # noqa: E402
from stillchosen.config import load_config  # noqa: E402
cfg = load_config()
cfg["backlog"] = {"per_day": 1, "gap_hours": 0, "times": ["18:00"], "days_ahead": 0}
sp.write_text(json.dumps({"tracks": [{"id": c, "title": c, "status": "queued", "queue_order": n, "slack_ts": c}
                                     for n, c in enumerate("abcd")]}))
mode, posted = {"v": "ok"}, []


def fake(cfg, item, state=None):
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
assert posted == ["a"] and get("a")["publish_at"] == "2026-12-28T23:00:00Z"  # 6 PM New York, once
mode["v"] = "fail"; run("2026-12-29T12:00:00")          # noqa: E702
assert get("b")["status"] == "skipped" and get("c")["status"] == "queued" and get("c")["queue_order"] > 3
assert "publish_at" not in get("c") and posted == ["a"]  # a refused upload ends the run
mode["v"] = "short"
try:
    run("2026-12-29T16:00:00")
except RuntimeError:
    pass
assert posted == ["a", "d"] and get("d")["status"] == "approved"  # an uploaded song is never posted twice
mode["v"] = "fail"
for day in ("2027-01-02", "2027-01-03", "2027-01-04"):
    run(day + "T12:00:00")
assert get("c")["status"] == "failed"
Q = lambda ids: [{"id": c, "title": c, "status": "queued", "queue_order": n, "slack_ts": c} for n, c in enumerate(ids)]  # noqa: E731
sp.write_text(json.dumps({"tracks": Q("tuvwxyz") + [
    {"id": "old", "title": "old", "status": "approved", "youtube_id": "1", "approved_at": "2027-01-05T19:53:00Z", "slack_ts": "o"},
    {"id": "new", "title": "new", "status": "scheduled", "publish_on": "2027-01-06", "slack_ts": "n"}]}))
mode["v"], cfg["backlog"] = "ok", {**load_config()["backlog"], "songs_per_24h": 99}
posted.clear()
run("2027-01-05T15:30:00")                               # one run books the next two days
assert posted == ["t", "new", "u"], posted
assert [get(i)["publish_at"] for i in posted] == ["2027-01-05T23:30:00Z", "2027-01-06T14:30:00Z", "2027-01-06T18:30:00Z"]
run("2027-01-05T18:00:00"); run("2027-01-05T19:00:00")  # noqa: E702
live = [get(i)["publish_at"] for i in posted]
assert len(live) == len(set(live)) and max(sum(x[:10] == d for x in live) for d in ("2027-01-06", "2027-01-07")) <= 3
assert posted == ["t", "new", "u", "v", "w", "x", "y"], posted  # full through Jan 7, then it stops
sp.write_text(json.dumps({"tracks": [{"id": "late", "title": "l", "status": "scheduled", "publish_on": "2027-01-06", "slack_ts": "l"}]}))
run("2027-01-06T22:00:00")
assert posted[-1] == "late" and "publish_at" not in get("late")  # its day is nearly over: post now
sp.write_text(json.dumps({"tracks": Q("mn")}))
os.environ["STILLCHOSEN_FORCE"] = "1"; run("2027-01-06T12:00:00"); os.environ["STILLCHOSEN_FORCE"] = ""  # noqa: E702
assert posted[-1] == "m" and "publish_at" not in get("m")
cfg["backlog"]["songs_per_24h"] = 4
sp.write_text(json.dumps({"tracks": Q("123456789")}))
posted.clear()
for h in ("01", "03", "05", "07"):
    run(f"2027-02-01T{h}:00:00")
assert len(posted) == 4                                  # stays under YouTube's daily limit
run("2027-02-02T07:30:00")
assert len(posted) > 4
real = pipeline.publish_song_track


def limited(cfg, item, state=None):
    assert youtube.over_limit(Exception("reason: uploadLimitExceeded")) and item["wait_for_limit"]
    raise youtube.LimitReached("x")


sp.write_text(json.dumps({"tracks": Q("k")}))
pipeline.publish_song_track = limited
for _ in range(5):
    run("2027-02-03T07:30:00")
assert get("k")["status"] == "queued" and "queue_tries" not in get("k") and "wait_for_limit" not in get("k")
tags = youtube.clean_tags(["two words"] + [f"tag number {i} here" for i in range(60)] + ["a,b<c>"])
assert sum(len(t) + 2 for t in tags) + len(tags) <= 500 and youtube.clean_tags(["a,b<c>"]) == ["a bc"]
print("DRIP CHECKS PASSED")

# making a waiting song's video again: the old one is hidden and the song goes back in line for its own day
from stillchosen import slack, state as _st, youtube  # noqa: E402
hid, back = [], []
youtube.set_visibility, slack.cancel_announcements = lambda c, v, p: hid.append((v, p)), back.append
youtube.remove_from_playlist = lambda c, p, v: None
_s = {"tracks": [{"id": "a", "title": "A", "maker": "suno", "status": "approved", "youtube_id": "V", "short_id": "S",
                  "publish_on": "2027-01-04", "publish_at": "2099-01-04T14:30:00Z", "approved_at": "2026-12-30T00:00:00Z"}],
      "all_songs": {"id": "P", "added": ["V", "W"]}}
_save, _st.save = _st.save, lambda s: None
_now, pipeline.now = pipeline.now, lambda c: dt.datetime(2027, 1, 1, tzinfo=dt.timezone.utc)
pipeline.remake({}, _s, ["a"])
_st.save = _save
_t = _s["tracks"][0]
assert hid == [(["V", "S"], "private")] and back == [["V", "S"]] and _s["all_songs"]["added"] == ["W"]
assert _t["status"] == "scheduled" and "youtube_id" not in _t and _t["publish_on"] == "2027-01-04" and _t["replaced"] == ["V", "S"]
# a song that's already public stays up until the new version is posted
_t.update(youtube_id="V2", short_id="S2", status="approved", publish_at="2026-12-31T14:30:00Z")
_st.save = lambda s: None
hid.clear()
pipeline.remake({}, _s, ["a"])
assert not hid and _t["hide_after"] == ["V2", "S2"] and _t["status"] == "scheduled"
pipeline.hide_replaced({}, _s)
assert not hid                      # nothing new is up yet
_b = {"timezone": "America/New_York", "backlog": {"gap_hours": 2.5, "times": ["09:30"], "per_day": 3}}
_n = dt.datetime(2027, 1, 1, tzinfo=dt.timezone.utc)
assert pipeline._next_post(_b, _s, _n) == (_t, _n)      # posted right away, not in a later slot
_t.update(youtube_id="V3", publish_at="2027-01-01T18:30:00Z")
pipeline.hide_replaced({}, _s)
assert not hid                      # the new one isn't public yet
_t["publish_at"] = None
_t["approved_at"] = "2026-12-31T20:00:00Z"
pipeline.hide_replaced({}, _s)
assert hid == [(["V2", "S2"], "private")] and "hide_after" not in _t
_st.save, pipeline.now = _save, _now
print("REMAKE CHECKS PASSED")
