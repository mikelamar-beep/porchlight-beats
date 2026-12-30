"""python tests/test_seo.py — titles/tags/thumbnails stay in spec, artist names never reach titles or tags."""
import json, sys, tempfile  # noqa: E401
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from PIL import Image  # noqa: E402
from stillchosen import optimize, seo, songs, video  # noqa: E402
from stillchosen import state as st_mod  # noqa: E402
from stillchosen.config import load_config  # noqa: E402
from stillchosen.personas import still_chosen as P  # noqa: E402

orig = json.loads(optimize.BACKUP.read_text()) if optimize.BACKUP.exists() else {
    v["id"]: v for v in json.loads((ROOT / "research/UChoB-wpVwyNFkLT2R6ZzHRg.json").read_text())["videos"]}
plan = optimize.plan(load_config(), orig)
assert len(plan) >= 49
assert len({v["title"] for v in plan.values()}) == len(plan)
older = {t["title"]: t for t in st_mod.load()["tracks"] if t.get("maker") != "suno" and t.get("song", {}).get("persona") == "still_chosen"}
for name, copy in json.loads((ROOT / "stillchosen/data/seo_backfill.json").read_text())["songs"].items():
    if name in older:
        assert not seo.seo_problems({**older[name]["song"], "seo": copy}), name
for v in plan.values():
    assert not seo._names_artist(v["title"]) and not any(seo._names_artist(t) for t in v["tags"]), v["title"]
    assert "For fans of" in v["description"] and "[Link]" not in v["description"]
# applying twice changes nothing
again = optimize.plan(load_config(), {k: {**orig[k], **v} for k, v in plan.items()})
assert all(again[k]["description"] == plan[k]["description"] for k in plan)
# off-spec songwriter output falls back safely
s = {"title": "X", "kind": "Worship Song", "persona": "still_chosen", "theme": "grace",
     "seo": {"search_title": "Brandon Lake Style Worship", "thumb_text": "a" * 40}}
assert seo.song_title(s, "Still Chosen") == "X | Worship Song About Faith and Grace (Lyrics)"
assert seo.song_seo({**s, "seo": None})["thumb_text"] == "X"
for st in P.STYLES.values():
    assert st["kind"] in seo.SC_KIND
    p = P.USER.format(date="d", season="s", theme="t", style_label="l", kind=st["kind"], voice="v", bpm=80, recent="r")
    assert st["kind"] in p.split('"search_title"')[1]
# the genre words can sit anywhere in the search title, and a rejected title still names the subject
ny = {**s, "title": "Brand New Mercy", "seo": {"search_title": "New Year Worship Song 2027", "about": "new mercies"}}
assert seo.song_title(ny, "Still Chosen") == "Brand New Mercy | New Year Worship Song 2027 (Lyrics)"
bad = {**ny, "seo": {"search_title": "New Year Song", "about": "new mercies"}}
assert "search_title" in seo.seo_problems(bad)
assert seo.song_title(bad, "Still Chosen") == "Brand New Mercy | Worship Song About New Mercies (Lyrics)"
# new-style songs: every title is its own, nothing is rejected, no artist names outside the description
state = st_mod.load()
suno_songs = [t for t in state["tracks"] if t.get("maker") == "suno"]
state["all_songs"] = {"id": "PLtest"}
live = {t[k]: {"title": "", "description": ""} for t in suno_songs for k in ("youtube_id", "short_id") if t.get(k)}
new = optimize.plan_new(load_config(), live, state)
assert set(new) == set(live) and len({v["title"] for v in new.values()}) == len(new)
for t in suno_songs:
    assert not seo.seo_problems(t["song"]), (t["title"], seo.seo_problems(t["song"]))
for v in new.values():
    assert len(v["title"]) <= 100 and len(v["description"].encode()) <= 5000
    assert not seo._names_artist(v["title"]) and not any(seo._names_artist(x) for x in v["tags"])
for t in suno_songs:
    if t.get("youtube_id"):
        assert "list=PLtest" in new[t["youtube_id"]]["description"]
        assert t["youtube_id"] not in new[t["youtube_id"]]["description"]  # never "hear next" itself
srt = video.lyrics_srt([{"lines": ["One", "Two"], "line_times": [[1.0, 3.5], [3.0, 5.0]]}, {"lines": []}])
assert srt.startswith("1\n00:00:01,000 --> 00:00:03,000\nOne\n") and "00:00:03,000 --> 00:00:05,000\nTwo" in srt
with tempfile.TemporaryDirectory() as td:
    for t in ("Every wall has to come down", "Yesterday can't follow me into this light", "Hallelujah"):
        box = Image.open(video._hook_layer(Path(f"{td}/h.png"), 1080, 1920, t, "Every Wall Comes Down")).getbbox()
        assert box[0] >= 40 and box[2] <= 1040 and box[3] < 800, (t, box)  # never runs off the Short
with tempfile.TemporaryDirectory() as td:
    Image.new("RGB", (1536, 1024), (40, 60, 90)).save(f"{td}/a.png")
    for t in ("HOPE", "HE CAME IN A WHISPER", "A Really Long Song Title Here Ok"):
        assert Image.open(video.hook_thumbnail(Path(f"{td}/a.png"), Path(f"{td}/o.jpg"), t)).size == (1280, 720)
print("SEO CHECKS PASSED")
