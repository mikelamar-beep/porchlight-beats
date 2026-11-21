"""End-to-end dry run: a simulated week with fake APIs but real ffmpeg rendering.

  STILLCHOSEN_DRY_RUN=1 python tests/test_dry_run.py
"""
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
tmp = Path(tempfile.mkdtemp())
os.environ["STILLCHOSEN_DRY_RUN"] = "1"
os.environ["STILLCHOSEN_STATE"] = str(tmp / "tracks.json")

import yaml  # noqa: E402

cfg_text = (ROOT / "config.yaml").read_text().replace("track_seconds: [228, 240]", "track_seconds: [12, 16]")
cfg_text = cfg_text.replace('format: "hymns"', 'format: "lofi"')  # this test covers the original lofi format
(tmp / "config.yaml").write_text(cfg_text)
os.environ["STILLCHOSEN_CONFIG"] = str(tmp / "config.yaml")

shutil.rmtree(ROOT / ".local_storage", ignore_errors=True)

from stillchosen import pipeline, slack, state as st  # noqa: E402
from stillchosen.config import load_config  # noqa: E402

cfg = load_config()
react_file = slack.FAKE_DIR / "reactions.json"


def react(ts, name):
    data = json.loads(react_file.read_text()) if react_file.exists() else {}
    data.setdefault(ts, []).append(name)
    react_file.parent.mkdir(parents=True, exist_ok=True)
    react_file.write_text(json.dumps(data))


# Before 9 AM: nothing happens
os.environ["STILLCHOSEN_NOW"] = "2026-11-09T08:30:00"
pipeline.daily(cfg)
assert not st.load()["tracks"], "should not run before 9"

# Mon..Sat: generate, approve (Tue gets a re-roll first, Wed skipped)
for day in range(9, 15):
    os.environ["STILLCHOSEN_NOW"] = f"2026-11-{day:02d}T09:10:00"
    pipeline.daily(cfg)
    pipeline.daily(cfg)  # second cron run must be a no-op
    s = st.load()
    t = [x for x in s["tracks"] if x["status"] == "pending"][-1]
    if day == 10:
        react(t["slack_ts"], "repeat")
        pipeline.poll(cfg)
        s = st.load()
        t = [x for x in s["tracks"] if x["status"] == "pending"][-1]
        assert t["id"].endswith("-r1")
    react(t["slack_ts"], "x" if day == 11 else "white_check_mark")
    pipeline.poll(cfg)

s = st.load()
statuses = {t["id"]: t["status"] for t in s["tracks"]}
print("tracks:", statuses)
assert statuses["2026-11-10"] == "replaced" and statuses["2026-11-10-r1"] == "approved"
assert statuses["2026-11-11"] == "skipped"
assert sum(v == "approved" for v in statuses.values()) == 5
assert [t["vocal"] for t in s["tracks"] if t["date"] == "2026-11-13"][0] is True  # Friday

# Sunday: daily + weekly mix + EP kit
os.environ["STILLCHOSEN_NOW"] = "2026-11-15T09:10:00"
pipeline.daily(cfg)
s = st.load()
assert len(s["mixes"]) == 1 and s["mixes"][0]["status"] == "pending", s["mixes"]
assert len(s["mixes"][0]["track_ids"]) == 5
assert len(s["eps"]) == 1
mix = s["mixes"][0]
react(mix["slack_ts"], "white_check_mark")
pipeline.poll(cfg)
s = st.load()
assert s["mixes"][0]["status"] == "approved"
pipeline.daily(cfg)  # rerun Sunday: no duplicate mix
assert len(st.load()["mixes"]) == 1

kit = list((ROOT / ".local_storage" / "ep-1").glob("*.zip"))[0]
import zipfile  # noqa: E402
names = zipfile.ZipFile(kit).namelist()
print("kit:", names)
assert "cover-3000x3000.jpg" in names and "RELEASE-INFO.txt" in names
assert sum(n.endswith(".flac") for n in names) == 5

log = (slack.FAKE_DIR / "messages.log").read_text()
assert log.count(".mp4") == 6, log.count(".mp4")  # 5 track videos + 1 mix video delivered
print("ledger:", s["ledger"])
print("\nALL CHECKS PASSED")
