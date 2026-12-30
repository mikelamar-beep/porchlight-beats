"""python tests/test_suno.py: import a song, time its lyrics, post on its day, weekly playlist and kit."""
import json, os, subprocess, sys, tempfile  # noqa: E401
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sp = Path(tempfile.mkdtemp()) / "t.json"
os.environ.update(STILLCHOSEN_DRY_RUN="1", STILLCHOSEN_STATE=str(sp))
from stillchosen import pipeline, slack, state as st, suno, video, youtube  # noqa: E402
from stillchosen.config import load_config  # noqa: E402
cfg = load_config()
song = lambda n: {"title": f"Song {n}", "scripture": "Joshua 6:20", "art_scene": "stage", "description": "d",  # noqa: E731
                  "tags": ["worship"], "suno_id": f"s{n}", "bpm": 74, "theme": "praise", "sections": [
    {"name": "Verse 1", "lines": ["When I had no fight left in me", "You were singing over me"]},
    {"name": "Chorus", "lines": ["Every wall comes down", "At the sound of Your name"]},
    {"name": "Bridge", "lines": ["We will sing until they fall", "You're greater than it all"]},
    {"name": "Chorus 2", "lines": ["Every wall comes down", "At the sound of Your name"]}]}
want = [18, 25, 44, 51, 80, 86, 100, 107]
heard = []
for i, (x, t) in enumerate(zip([l for s in song(0)["sections"] for l in s["lines"]], want)):
    if i != 3:  # one line the listener missed completely
        heard += [(" " + w, t + k * .4, t + k * .4 + .3) for k, w in enumerate(x.replace("wall", "war").split())]
times = suno.line_times(song(0)["sections"], heard, 120)
assert all(abs(t[0] - w) < 1.2 for i, (t, w) in enumerate(zip(times, want)) if i != 3), times
assert 45 < times[3][0] < 80
assert suno.line_times(song(0)["sections"], heard[:6], 120) is None
c = suno.build_chunks(song(0)["sections"], times, 120)
assert c[0]["name"] == "Intro" and c[0]["start"] == 0 and c[-1]["end"] == 120
assert all(a["end"] == b["start"] and a["end"] > a["start"] for a, b in zip(c, c[1:]))
cap = video.live_captions(c)
assert all(a["end"] <= b["start"] + .01 for a, b in zip(cap, cap[1:])), cap
flat = suno.build_chunks(song(0)["sections"], None, 120)
assert flat[0]["start"] == 0 and flat[-1]["end"] == 120


def tone(url, out):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=f=220:d=120", str(out)], check=True)


make = song
song = lambda n: {**make(n), **({"hymn_credit": "Words: Horatio Spafford, 1873"} if n == 4 else {})}  # noqa: E731
for n, day in enumerate(("2027-01-04", "2027-01-05", "2027-01-06", "2027-01-07", "2027-01-08")):
    suno.add(cfg, song(n), "https://x", day, fetch=tone, listen=lambda p: heard)
suno.add(cfg, song(0), "https://x", "2027-01-11", fetch=tone)  # the same song twice is ignored
lt = [[i * 10 + 1, i * 10 + 5] for i in range(8)]
suno.add(cfg, {**song(1), "redo": True, "fade_from": 100, "line_times": lt}, "https://x", "2027-01-05", fetch=tone)
fixed = next(t for t in st.load()["tracks"] if t.get("suno_id") == "s1")
assert abs(fixed["seconds"] - 109) < .2 and fixed["publish_on"] == "2027-01-05" and fixed["song"]["chunks"][-1]["line_times"][-1] == lt[-1]
s = st.load()
assert len(s["tracks"]) == 5 and all(t["lyrics_timed"] for t in s["tracks"])
s["tracks"].append({"id": "old", "title": "old", "status": "queued", "queue_order": 0, "slack_ts": "o"})
st.save(s)
posted, added = [], []


def fake(cfg, item, state=None):
    posted.append(item["id"]); item["youtube_id"] = "yt" + item["id"]; item["status"] = "approved"  # noqa: E702
    item["approved_at"] = pipeline.now(cfg).astimezone(pipeline.dt.timezone.utc).replace(tzinfo=None).isoformat() + "Z"


s = st.load(); s["tracks"][0].update(id="moved", publish_on="2027-02-01"); st.save(s)  # noqa: E702
assert suno.add(cfg, song(9), "https://x", "2027-01-04", fetch=tone)["tag"] == "track-2027-01-04-w2"  # files kept apart
s = st.load(); s["tracks"].pop(); s["tracks"][0].update(id="2027-01-04-w", publish_on="2027-01-04"); st.save(s)  # noqa: E702

loud = Path(tempfile.mkdtemp()) / "swell.mp3"                    # quiet last line, then a loud swell with nobody singing
subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=f=220:d=120", "-af",
                "volume='if(gt(t,112),1,0.1)':eval=frame", str(loud)], check=True)
assert suno.swell_after(loud, (105, 109), [("name", 108, 109)], 120) == 110
assert suno.swell_after(loud, (105, 109), [("name", 108, 109), ("oh", 117, 119)], 120) is None  # still singing: leave it

try:
    suno.add(cfg, song(9), "https://x", "2027-01-09", fetch=tone)
    raise SystemExit("a weekend song should be refused")
except RuntimeError as e:
    assert "weekend" in str(e)


def clip(cfg, item, tmp):
    out = tmp / "video.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=navy:s=320x180:r=24:d=12", "-f", "lavfi",
                    "-i", "sine=f=220:d=12", "-c:v", "libx264", "-c:a", "aac", "-shortest", str(out)], check=True)
    return out


ups = []


def up(cfg, mp4, title, desc, tags, thumb=None, publish_at=None):
    ups.append((title, desc, round(video.duration(mp4)), publish_at)); return "MIX"  # noqa: E702


pipeline._lyric_video, youtube.upload = clip, up
cfg["youtube"]["mode"] = "api"
real, pipeline.publish_song_track = pipeline.publish_song_track, fake
slack.decision = lambda cfg, ts: None
everything = []  # the lasting playlist of all the new songs, separate from each week's
youtube.create_playlist = lambda cfg, title, d: (everything.append(title) or "ALL") if title.startswith("Worship Songs") \
    else (added.append(title) or "PL1")
youtube.playlist_videos = lambda p: [v for v in everything if len(v) < 12]
youtube.add_to_playlist = lambda cfg, p, v: (everything if p == "ALL" else added).append(v)
run = lambda t: (os.environ.__setitem__("STILLCHOSEN_NOW", t), pipeline.drip(cfg))  # noqa: E731
for d in range(3, 10):
    run(f"2027-01-{d:02d}T12:00:00")
    assert bool(added) == (d == 9) and bool(ups) == (d == 9), d
    if d == 5:
        m = pipeline.dt.datetime(2027, 1, 8, 18, tzinfo=pipeline.ZoneInfo(cfg["timezone"]))
        pipeline.weekly_mix(cfg, {"tracks": [], "mixes": []}, m)  # too few songs: nothing is made
assert sorted(posted) == sorted(["old"] + [f"2027-01-0{d}-w" for d in range(4, 9)])
for t in st.load()["tracks"]:                                   # uploaded early, public at 9:30 on its own day
    if t["id"] != "old":
        assert t["publish_at"] == t["publish_on"] + "T14:30:00Z", t
assert added[0] == "New Worship Songs | Week of Jan 4-8, 2027 | Still Chosen" and len(added) == 6
run("2027-01-09T14:00:00"); run("2027-01-10T14:00:00")  # noqa: E702
assert len(ups) == 1 and ups[0][2] == 60 and "0:48 Song 4" in ups[0][1], ups  # one playlist video, Saturday only
assert len(added) == 6                                         # one playlist a week
assert len(everything) == 6 and len(set(everything)) == 6, everything  # made once, each song added once
assert "list=ALL" in ups[0][1]
os.environ["STILLCHOSEN_NOW"] = "2027-01-10T08:00:00"
pipeline.compilation = lambda *a: None
s = st.load(); s["tracks"] = [t for t in s["tracks"] if t["id"] != "old"]; st.save(s)  # noqa: E702
pipeline.daily(cfg); pipeline.daily(cfg)  # noqa: E702
s = st.load()
assert len(s["tracks"]) == 5 and len(s["eps"]) == 1 and len(s["eps"][0]["track_ids"]) == 5
import zipfile  # noqa: E402
z = zipfile.ZipFile(next((ROOT / ".local_storage" / s["eps"][0]["id"]).glob("*.zip")))
info = z.read("RELEASE-INFO.txt").decode()
assert "Suno, Pro" in info and "ElevenLabs" not in info and "Tidal" in info and len(z.namelist()) == 7
assert "PUBLIC-DOMAIN" in info and "05. Song 4: Words: Horatio Spafford, 1873" in info
from stillchosen import seo  # noqa: E402
new, old = (seo.song_description(cfg, s["tracks"][i]["song"], "x", []) + seo.song_short_description(cfg, s["tracks"][i]["song"]) for i in (0, 4))
assert "an original" in new and "Spafford" not in new
assert "original" not in old.lower() and old.count("Spafford") == 2 and "classic hymn" in old
print("SUNO CHECKS PASSED")
