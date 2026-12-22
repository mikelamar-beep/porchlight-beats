"""python tests/test_seo.py — titles/tags/thumbnails stay in spec, artist names never reach titles or tags."""
import json, sys, tempfile  # noqa: E401
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from PIL import Image  # noqa: E402
from stillchosen import optimize, seo, songs, video  # noqa: E402
from stillchosen.config import load_config  # noqa: E402
from stillchosen.personas import still_chosen as P  # noqa: E402

orig = json.loads(optimize.BACKUP.read_text()) if optimize.BACKUP.exists() else {
    v["id"]: v for v in json.loads((ROOT / "research/UChoB-wpVwyNFkLT2R6ZzHRg.json").read_text())["videos"]}
plan = optimize.plan(load_config(), orig)
assert len(plan) >= 49
assert len({v["title"] for v in plan.values()}) == len(plan)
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
with tempfile.TemporaryDirectory() as td:
    Image.new("RGB", (1536, 1024), (40, 60, 90)).save(f"{td}/a.png")
    for t in ("HOPE", "HE CAME IN A WHISPER", "A Really Long Song Title Here Ok"):
        assert Image.open(video.hook_thumbnail(Path(f"{td}/a.png"), Path(f"{td}/o.jpg"), t)).size == (1280, 720)
print("SEO CHECKS PASSED")
