"""python tests/test_concert.py — concert footage covers the song exactly, varies, and matches its energy."""
import json, sys, tempfile  # noqa: E401
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from stillchosen import concert, video  # noqa: E402
names = ["Verse 1", "Pre-Chorus", "Chorus", "Verse 2", "Chorus", "Bridge", "Final Chorus", "Outro"]
secs = [{"name": n, "start": 12.0 + 25 * i, "end": 34.0 + 25 * i, "lines": ["la"]} for i, n in enumerate(names)]
lib = concert.library()
assert lib and all(set(s["energy"]) <= {"calm", "build", "big"} for s in lib)
tl = concert.timeline(secs, 0, 230)
assert tl[0][0] == 0 and tl[-1][1] == 230 and all(a[1] == b[0] for a, b in zip(tl, tl[1:]))
assert [e for *_, e in tl] == ["calm", "calm", "build", "big", "build", "big", "big", "big", "calm"]
shots = [{"file": f"{i}.jpg", "path": Path(f"{i}.jpg"), "energy": ["calm", "build", "big"]} for i in range(12)]
p = concert.plan(secs, 0, 230, shots, "x")
assert abs(sum(s["seconds"] for s in p) - 230) < 1e-6 and all(a["path"] != b["path"] for a, b in zip(p, p[1:]))
assert p == concert.plan(secs, 0, 230, shots, "x") and len({s["path"] for s in p}) == 12
assert concert.timeline(secs, 62, 45)[0][2] == "big"
assert not concert.ready({}) and not concert.ready({"concert": {"enabled": True, "min_shots": 999}})
caps = video.live_captions([{"name": "Verse", "start": 10, "end": 30, "lines": ["one two three"] * 8}])
assert [len(c["lines"]) for c in caps] == [4, 4] and caps[0]["end"] == caps[1]["start"] == 20 and caps[-1]["end"] == 30
# a line sung right at a section change must not overlap the section before it (Brand New Mercy, Jan 1 2027)
over = video.live_captions([{"name": "Bridge", "start": 0, "end": 10, "lines": ["a"], "line_times": [[1, 9.5]]},
                            {"name": "Chorus", "start": 10, "end": 20, "lines": ["b"], "line_times": [[9.2, 12]]}])
assert over[0]["end"] == over[1]["start"] and abs(over[0]["end"] - 8.9) < 1e-6 and over[1]["end"] > 12
with tempfile.TemporaryDirectory() as td:
    out = concert.background(secs, 60.5, 10, (540, 960), Path(td) / "v.mp4", "t")
    assert abs(video.duration(out) - 10) < 0.1
b = concert.on_the_beat([{"seconds": 2.0} for _ in range(5)], [(2.2, 1.0), (1.9, 0.2), (3.8, 0.9), (9.9, 5.0)])
assert abs(sum(s["seconds"] for s in b) - 10) < 1e-9 and b[0]["seconds"] == 2.2 and abs(b[1]["seconds"] - 1.6) < 1e-9
w = concert.plan(secs, 0, 230, [{**s, "from": 2, "to": 12} for s in shots], "x")
assert all(2 <= s["at"] and s["at"] + s["seconds"] <= 12 for s in w) and len({round(s["at"], 1) for s in w}) > 20
# Dec 31 2026: clips with different colour settings made ffmpeg 7 drop the title and every lyric after the first cut
with tempfile.TemporaryDirectory() as td:
    T = Path(td)
    clips = []
    for i, (pix, tags) in enumerate([("yuv420p", ["-color_range", "tv"]), ("yuvj420p", ["-color_range", "pc", "-colorspace", "bt709"]),
                                     ("yuv420p", [])]):
        video._run(["-f", "lavfi", "-i", f"testsrc2=s=640x360:r=24:d=12,eq=brightness=-0.3", "-pix_fmt", pix, *tags, str(T / f"{i}.mp4")])
        clips.append({"file": f"{i}.mp4", "path": T / f"{i}.mp4", "energy": ["calm", "build", "big"]})
    video._run(["-f", "lavfi", "-i", "color=gray:s=640x360", "-frames:v", "1", str(T / "art.png")])
    video._run(["-f", "lavfi", "-i", "sine=d=16", str(T / "a.mp3")])
    song = [{"name": "Chorus", "start": 2.0 + 6 * i, "end": 7.0 + 6 * i, "lines": ["You carried me here"]} for i in range(2)]
    back = concert.background(song, 0, 16, (640, 360), T / "b.mp4", "t", shots=clips)
    video.render_lyric_video(T / "art.png", T / "a.mp3", T / "v.mp4", song, "T", "A", size=(640, 360), footage=back)  # checks itself
    layer = video._live_lyric_layer(T / "l.png", 640, 360, ["You carried me here"])
    try:
        video.check_words(back, [(layer, 4.0)])  # the footage alone has no words
        raise SystemExit("a video without lyrics got through")
    except video.LyricsMissing:
        pass
print("CONCERT CHECKS PASSED")
