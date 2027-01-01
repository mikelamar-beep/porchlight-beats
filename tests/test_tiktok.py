"""python tests/test_tiktok.py — the clip starts in the build, hits at the loudness jump, shows the lyrics and has sound."""
import json, sys, tempfile  # noqa: E401
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from stillchosen import concert, tiktok, video  # noqa: E402
# 120 s song: quiet, then a huge jump at 80 s
secs = [{"name": f"Part {i}", "start": 10.0 * i, "end": 10.0 * i + 10, "lines": ["Holy, holy, the elders fall", "You are Lord"],
         "line_times": [[10.0 * i + 0.4, 10.0 * i + 4.5], [10.0 * i + 5.2, 10.0 * i + 9.5]]} for i in range(12)]
loud = [-28.0] * 160 + [-14.0] * 80
drop = tiktok.find_drop(secs, loud)
assert abs(drop - 80) <= 1, drop
two = [-28.0] * 60 + [-16.0] * 40 + [-28.0] * 60 + [-14.0] * 80
assert abs(tiktok.find_drop(secs, two) - 80) <= 1 and abs(tiktok.find_drop(secs, two, avoid=80) - 30) <= 1
start, total = tiktok.window(secs, drop)
assert 4.5 <= drop - start <= 14 and 27 <= total <= 41 and start + total < 120
assert [r[0] for r in tiktok.lyric_rows("Holy, holy, the elders fall", 1)] == ["HOLY, HOLY,", "THE ELDERS FALL"]
caps = tiktok.captions(secs, start, total)
assert caps and all(a < b <= total for a, b, _ in caps) and all(x[1] <= y[0] + 1e-6 for x, y in zip(caps, caps[1:]))
shots = [{**s, "to": s.get("to") or 5} for s in concert.library()]
todo = tiktok.shot_list(drop - start, total, shots, "x")
assert abs(sum(s["seconds"] for s in todo) - total) < 1e-6 and sum(s["hit"] for s in todo) == 1
hit = next(i for i, s in enumerate(todo) if s["hit"])
assert abs(sum(s["seconds"] for s in todo[:hit]) - (drop - start)) < 1e-6 and todo[hit]["file"] in tiktok.CROWD
assert not any(s["file"] in tiktok.SKIP for s in todo) and sum(s["sweep"] for s in todo[hit:]) >= 4
for t in json.loads((ROOT / "state" / "tracks.json").read_text())["tracks"]:
    if t.get("maker") == "suno":
        c = tiktok.caption(t["song"])
        assert t["title"] in c and "http" not in c and len(c) < 600, c
with tempfile.TemporaryDirectory() as td:
    T = Path(td)
    video._run(["-f", "lavfi", "-i", "sine=f=220:d=120", "-af", "volume='if(lt(t,80),0.05,0.9)':eval=frame", str(T / "a.mp3")])
    for i in range(3):
        video._run(["-f", "lavfi", "-i", f"testsrc2=s=640x360:r=24:d=12,hue=h={i * 90},eq=brightness=-0.3", "-pix_fmt", "yuv420p", str(T / f"{i}.mp4")])
    lib = [{"file": n, "path": T / f"{i}.mp4", "to": 11} for i, n in enumerate(["arena-peak.mp4", "b.mp4", "c.mp4"])]
    info = tiktok.render(T / "a.mp3", secs, "Song", "Still Chosen", "He came for me", T / "out.mp4", "x", shots=lib)
    assert abs(video.duration(T / "out.mp4") - info["seconds"]) < 0.3
    video._run(["-i", str(T / "out.mp4"), "-c:v", "copy", "-af", "volume=0", str(T / "mute.mp4")])
    try:
        tiktok.check_sound(T / "mute.mp4")
        raise AssertionError("a silent TikTok passed")
    except RuntimeError:
        pass
print("tiktok ok")
