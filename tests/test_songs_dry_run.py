"""End-to-end dry run of the Still Chosen format (original songs): a simulated week with fake
APIs but real composition plans, lyric videos, Shorts, compilations and the Spotify kit.

  python tests/test_songs_dry_run.py
"""
import json
import os
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
tmp = Path(tempfile.mkdtemp())
os.environ["STILLCHOSEN_DRY_RUN"] = "1"
os.environ["STILLCHOSEN_STATE"] = str(tmp / "tracks.json")
cfg_text = (ROOT / "config.yaml").read_text()
assert 'format: "songs"' in cfg_text
cfg_text = cfg_text.replace('mode: "api"', 'mode: "manual"')  # check the Slack hand-off text too
cfg_text = cfg_text.replace("song_max_seconds: 230", "song_max_seconds: 50").replace("minutes: 60 ", "minutes: 2 ")
cfg_text = cfg_text.replace('provider: "suno"', 'provider: "elevenlabs"')      # the in-pipeline songwriter still works
(tmp / "config.yaml").write_text(cfg_text)
os.environ["STILLCHOSEN_CONFIG"] = str(tmp / "config.yaml")
shutil.rmtree(ROOT / ".local_storage", ignore_errors=True)

from stillchosen import pipeline, seo, slack, songs, state as st  # noqa: E402
from stillchosen.config import load_config  # noqa: E402

cfg = load_config()
react_file = slack.FAKE_DIR / "reactions.json"


def react(ts, name):
    data = json.loads(react_file.read_text()) if react_file.exists() else {}
    data.setdefault(ts, []).append(name)
    react_file.parent.mkdir(parents=True, exist_ok=True)
    react_file.write_text(json.dumps(data))


# composition plan sanity at full length
import datetime as dt, random  # noqa: E402,E401
song = songs._fallback(dt.date(2026, 11, 11))
for style in songs.STYLES:
    for bpm in songs.STYLES[style]["bpm"]:
        ch = songs.build_plan(song, style, songs.VOICES[0], bpm)
        total = sum(c["duration_ms"] for c in ch) / 1000
        assert 120 <= total <= 231, (style, bpm, total)
        assert all(3000 <= c["duration_ms"] <= 120000 for c in ch) and len(ch) <= 30
        assert len(ch[0]["positive_styles"]) >= 7
        assert all(not k.startswith("_") for c in songs.plan_for_api(ch)["chunks"] for k in c)
assert len(seo.song_title({**song, "style": "acoustic_worship"}, "Still Chosen")) <= 100

for day in range(9, 15):
    os.environ["STILLCHOSEN_NOW"] = f"2026-11-{day:02d}T09:10:00"
    pipeline.daily(cfg)
    pipeline.daily(cfg)
    s = st.load()
    t = [x for x in s["tracks"] if x["status"] == "pending"][-1]
    assert t["song"]["chunks"] and t["series"] == "songs"
    if day == 10:
        react(t["slack_ts"], "repeat")
        pipeline.poll(cfg)
        s = st.load()
        t = [x for x in s["tracks"] if x["status"] == "pending"][-1]
        assert t["id"].endswith("-r1")
    react(t["slack_ts"], "x" if day == 11 else "white_check_mark")
    pipeline.poll(cfg)

s = st.load()
print("tracks:", {t["id"]: (t["status"], t["song_style"], t["song_voice"]) for t in s["tracks"]})
assert sum(t["status"] == "approved" for t in s["tracks"]) == 5
styles = [t["song_style"] for t in s["tracks"]]
assert all(styles[i] != styles[i + 1] for i in range(len(styles) - 1))  # style rotates

os.environ["STILLCHOSEN_NOW"] = "2026-11-15T09:10:00"
pipeline.daily(cfg)
s = st.load()
comp = next(m for m in s["mixes"] if m["id"] == "comp-2026-11-15-sunday")
assert comp["status"] == "pending" and comp["songs"] and "Sunday Worship Songs" in comp["title"]
react(comp["slack_ts"], "white_check_mark")
pipeline.poll(cfg)
kit = list((ROOT / ".local_storage" / "hymn-ep-1").glob("*.zip"))[0]
info = zipfile.ZipFile(kit).read("RELEASE-INFO.txt").decode()
assert "original" in info and "[Chorus]" in info, info[:400]
log = "\n".join(json.loads(x)["text"] for x in (slack.FAKE_DIR / "messages.log").read_text().splitlines())
assert log.count("short.mp4") == 5 and "(Lyrics)" in log and "For fans of" in log and "📖 Lyrics" in log and "*Lyrics*" in log
assert "Intro & " in log or "00:00" in log

# previews: a bonus song with the normal ✅ flow that never replaces the day's song
os.environ["STILLCHOSEN_NOW"] = "2026-11-16T06:30:00"
s = st.load()
p = pipeline.create_song_track(cfg, s, dt.date(2026, 11, 16), preview=True)
st.save(s)
assert p["id"] == "2026-11-16-p1" and p["preview"]
react(p["slack_ts"], "repeat")
pipeline.poll(cfg)
s = st.load()
p2 = [t for t in s["tracks"] if t.get("preview") and t["status"] == "pending"][-1]
assert p2["id"] == "2026-11-16-p2", p2["id"]
react(p2["slack_ts"], "white_check_mark")
pipeline.poll(cfg)
s = st.load()
assert next(t for t in s["tracks"] if t["id"] == "2026-11-16-p2")["status"] == "approved"
os.environ["STILLCHOSEN_NOW"] = "2026-11-16T06:56:00"
pipeline.daily(cfg)
s = st.load()
assert any(t["id"] == "2026-11-16" and t["status"] == "pending" for t in s["tracks"])  # daily still made
assert next(t for t in s["tracks"] if t["id"] == "2026-11-16-p2")["status"] == "approved"
print("\nALL CHECKS PASSED")
