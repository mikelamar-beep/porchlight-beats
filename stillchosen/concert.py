"""Live-worship-night look: cuts the concert shots in assets/concert to a song's sections.
Quiet sections get slow, dim shots; the bridge and choruses get fast cuts, bright light and the full crowd."""
from __future__ import annotations

import json
import random
import tempfile
from pathlib import Path

from . import video

LIB = Path(__file__).resolve().parent.parent / "assets" / "concert"
SHOT_SECONDS = {"calm": 6.5, "build": 4.5, "big": 3.0}
DIM = {"calm": -0.17, "build": -0.12, "big": -0.08}   # white lyrics must stay readable
FPS = 24


def library(root: Path = LIB) -> list[dict]:
    index = root / "library.json"
    shots = json.loads(index.read_text()) if index.exists() else []
    return [{**s, "path": root / s["file"]} for s in shots if (root / s["file"]).exists()]


def ready(cfg: dict) -> bool:
    c = cfg.get("concert") or {}
    return bool(c.get("enabled")) and len(library()) >= c.get("min_shots", 10)


def energy(name: str) -> str:
    n = name.lower()
    if "pre" in n:
        return "build"
    if any(k in n for k in ("chorus", "bridge", "hook", "tag", "refrain")):
        return "big"
    if any(k in n for k in ("instrumental", "break", "build", "verse 2", "verse 3")):
        return "build"
    return "calm"


def timeline(sections: list[dict], start: float, total: float) -> list[tuple[float, float, str]]:
    """(from, to, energy) covering the whole video, gaps between sections included."""
    marks = [(0.0, "calm")]
    for s in sorted(sections, key=lambda s: s["start"]):
        a = s["start"] - start
        if a >= total:
            break
        marks = [m for m in marks if m[0] < max(0.0, a)] + [(max(0.0, a), energy(s["name"]))]
    ends = [m[0] for m in marks[1:]] + [total]
    return [(a, b, e) for (a, e), b in zip(marks, ends) if b - a > 0.05]


def plan(sections: list[dict], start: float, total: float, shots: list[dict], seed: str) -> list[dict]:
    """Shot list. Never the same shot twice in a row, and the least-used shots come first."""
    rng, used, last, out = random.Random(seed), {s["file"]: 0 for s in shots}, None, []
    for a, b, e in timeline(sections, start, total):
        count = max(1, round((b - a) / SHOT_SECONDS[e]))
        for k in range(count):
            pool = [s for s in shots if e in s["energy"] and s["file"] != last] or \
                   [s for s in shots if s["file"] != last] or shots
            low = min(used[s["file"]] for s in pool)
            pick = rng.choice([s for s in pool if used[s["file"]] == low])
            used[pick["file"]] += 1
            last = pick["file"]
            out.append({"path": pick["path"], "energy": e, "seconds": (b - a) / count, "zoom_in": rng.random() < 0.6,
                        "pan": rng.choice([-1, 1]), "flip": used[pick["file"]] % 2 == 0})
    return out


def _segment(shot: dict, frames: int, size: tuple[int, int], out: Path) -> None:
    W, H = size
    grade = f"eq=brightness={DIM[shot['energy']]}:saturation=1.05"
    flip = "hflip," if shot["flip"] else ""
    fit = f"scale={W}:{H}:force_original_aspect_ratio=increase:flags=bicubic,crop={W}:{H}"
    enc = ["-frames:v", str(frames), "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
           "-pix_fmt", "yuv420p", "-r", str(FPS), str(out)]
    if shot["path"].suffix == ".mp4":
        have = video.duration(shot["path"])
        slow = max(1.0, frames / FPS / max(0.1, have - 0.1))   # stretch a short clip instead of looping it
        video._run(["-i", str(shot["path"]), "-vf",
                    f"setpts={slow:.4f}*PTS,fps={FPS},{flip}{fit},tpad=stop_mode=clone:stop=-1,{grade},setsar=1", *enc])
    else:
        z = f"1.03+0.10*on/{frames}" if shot["zoom_in"] else f"1.13-0.10*on/{frames}"
        x = f"(iw-iw/zoom)*(0.5+{shot['pan'] * 0.35}*(on/{frames}-0.5))"
        big = f"scale={W * 2}:{H * 2}:force_original_aspect_ratio=increase:flags=bicubic,crop={W * 2}:{H * 2}"
        video._run(["-loop", "1", "-framerate", str(FPS), "-i", str(shot["path"]), "-vf",
                    f"{flip}{big},zoompan=z='{z}':x='{x}':y='(ih-ih/zoom)/2':d=1:s={W}x{H}:fps={FPS},{grade},setsar=1",
                    *enc])


def background(sections: list[dict], start: float, total: float, size: tuple[int, int], out: Path,
               seed: str, shots: list[dict] | None = None) -> Path:
    """Silent concert footage exactly `total` seconds long, cut to the song."""
    todo = plan(sections, start, total, shots or library(), seed)
    with tempfile.TemporaryDirectory() as td:
        tmp, clock, done, names = Path(td), 0.0, 0, []
        for k, shot in enumerate(todo):
            clock += shot["seconds"]
            frames = round(clock * FPS) - done          # rounding never drifts from the song
            if frames < 1:
                continue
            done += frames
            _segment(shot, frames, size, tmp / f"{k:03}.mp4")
            names.append(f"file '{tmp / f'{k:03}.mp4'}'")
        (tmp / "list.txt").write_text("\n".join(names))
        video._run(["-f", "concat", "-safe", "0", "-i", str(tmp / "list.txt"), "-c", "copy", str(out)])
    return out
