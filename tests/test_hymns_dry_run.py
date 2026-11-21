"""End-to-end dry run of the Still Chosen Hymns format: a simulated week with fake APIs
but real hymn arrangement, synthesis, ffmpeg video/Short rendering, compilations and the Spotify kit.

  python tests/test_hymns_dry_run.py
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
assert 'format: "hymns"' in cfg_text
cfg_text = cfg_text.replace("track_seconds: [228, 240]", "track_seconds: [40, 44]")
cfg_text = cfg_text.replace("minutes: 60 ", "minutes: 3 ")
cfg_text = cfg_text.replace("video_plays: 3", "video_plays: 2")
(tmp / "config.yaml").write_text(cfg_text)
os.environ["STILLCHOSEN_CONFIG"] = str(tmp / "config.yaml")
shutil.rmtree(ROOT / ".local_storage", ignore_errors=True)

from stillchosen import hymn, pipeline, seo, slack, state as st  # noqa: E402
from stillchosen.config import load_config  # noqa: E402

cfg = load_config()
assert cfg["compilations"]["minutes"] == 3
react_file = slack.FAKE_DIR / "reactions.json"


def react(ts, name):
    data = json.loads(react_file.read_text()) if react_file.exists() else {}
    data.setdefault(ts, []).append(name)
    react_file.parent.mkdir(parents=True, exist_ok=True)
    react_file.write_text(json.dumps(data))


# catalog sanity: the four voices line up (mostly consonant against the melody) and the melody range is sane
cat = hymn.catalog()
assert len(cat) >= 40, len(cat)
for h in cat:
    V, bad, tot = h["voices"], 0, 0
    for o, _, p in V["soprano"]:
        for name in ("alto", "tenor", "bass"):
            for q in [q for oo, dd, q in V[name] if oo <= o + 1e-6 < oo + dd]:
                tot += 1
                bad += (p - q) % 12 in (1, 2, 6, 10, 11)
    assert bad / max(tot, 1) < 0.3, (h["id"], bad / tot)
    assert 55 <= h["range"][0] and h["range"][1] <= 84, (h["id"], h["range"])
    assert seo.track_title(h) and len(seo.track_title(h)) <= 100
    ev, total, pass_len = hymn.arrange(h, 3, 1)
    assert ev and total > pass_len * 3, h["id"]

# Mon..Sat: generate, approve (Tue gets a re-roll first, Wed skipped)
for day in range(9, 15):
    os.environ["STILLCHOSEN_NOW"] = f"2026-11-{day:02d}T09:10:00"
    pipeline.daily(cfg)
    pipeline.daily(cfg)  # second cron run must be a no-op
    s = st.load()
    t = [x for x in s["tracks"] if x["status"] == "pending"][-1]
    assert t["hymn_id"] and t["series"] == "hymns" and t["melody_start"] > 0
    if day == 10:
        hid = t["hymn_id"]
        react(t["slack_ts"], "repeat")
        pipeline.poll(cfg)
        s = st.load()
        t = [x for x in s["tracks"] if x["status"] == "pending"][-1]
        assert t["id"].endswith("-r1") and t["hymn_id"] == hid  # re-roll keeps the hymn
    react(t["slack_ts"], "x" if day == 11 else "white_check_mark")
    pipeline.poll(cfg)

s = st.load()
statuses = {t["id"]: t["status"] for t in s["tracks"]}
print("tracks:", {t["id"]: (t["status"], t["title"]) for t in s["tracks"]})
assert statuses["2026-11-10"] == "replaced" and statuses["2026-11-10-r1"] == "approved"
assert sum(v == "approved" for v in statuses.values()) == 5
assert len({t["hymn_id"] for t in s["tracks"] if t["status"] != "replaced"}) == 6  # no repeats
comps = {m["id"]: m["status"] for m in s["mixes"]}
assert comps.get("comp-2026-11-10-sleep") == "skipped-few", comps  # library too small on Tuesday

# Sunday: track + Sunday compilation + Spotify kit
os.environ["STILLCHOSEN_NOW"] = "2026-11-15T09:10:00"
pipeline.daily(cfg)
s = st.load()
comp = next(m for m in s["mixes"] if m["id"] == "comp-2026-11-15-sunday")
assert comp["status"] == "pending" and comp["seconds"] >= 170, comp
assert len(s["eps"]) == 1 and len(s["eps"][0]["track_ids"]) == 5
react(comp["slack_ts"], "white_check_mark")
pipeline.poll(cfg)
s = st.load()
assert next(m for m in s["mixes"] if m["id"] == comp["id"])["status"] == "approved"
pipeline.daily(cfg)  # rerun Sunday: no duplicates
s = st.load()
assert len([m for m in s["mixes"] if m["id"] == comp["id"]]) == 1 and len(s["eps"]) == 1

kit = list((ROOT / ".local_storage" / "hymn-ep-1").glob("*.zip"))[0]
names = zipfile.ZipFile(kit).namelist()
print("kit:", names)
assert "cover-3000x3000.jpg" in names and sum(n.endswith(".flac") for n in names) == 5
info = zipfile.ZipFile(kit).read("RELEASE-INFO.txt").decode()
assert "PUBLIC-DOMAIN" in info

log = (slack.FAKE_DIR / "messages.log").read_text()
assert log.count("short.mp4") == 5, log.count("short.mp4")  # one Short per approved hymn
assert log.count(".mp4") >= 11  # 5 videos + 5 shorts + 1 compilation
assert "(Lofi Hymn)" in log and "#lofihymns" in log and "Lyrics (verse 1, public domain)" in log
print("ledger:", s["ledger"])
print("\nALL CHECKS PASSED")
