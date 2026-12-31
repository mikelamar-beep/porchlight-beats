"""Live-worship-night look: cuts the concert shots in assets/concert to a song's sections.
Quiet sections get slow, dim shots; the bridge and choruses get fast cuts, bright light and the full crowd.
Only moving footage is used (Mike, Dec 30 2026: "high energy videos, not just static shots"). Most of it is real worship
concert video from Pexels and Mixkit, downloaded when a video is made; the raw clips are never stored in this public repo."""
from __future__ import annotations

import json
import os
import random
import subprocess
import tempfile
import urllib.request
from pathlib import Path

from . import video

LIB = Path(__file__).resolve().parent.parent / "assets" / "concert"
CACHE = Path(os.environ.get("CONCERT_CACHE") or Path(tempfile.gettempdir()) / "concert-footage")
SHOT_SECONDS = {"calm": 5.0, "build": 3.2, "big": 1.9}
DIM = {"calm": -0.17, "build": -0.12, "big": -0.08}   # white lyrics must stay readable
FPS = 24


def library(root: Path = LIB) -> list[dict]:
    index = root / "library.json"
    shots = json.loads(index.read_text()) if index.exists() else []
    return [{**s, "path": (CACHE if s.get("url") else root) / s["file"]} for s in shots
            if s.get("url") or (root / s["file"]).exists()]


def ready(cfg: dict) -> bool:
    c = cfg.get("concert") or {}
    return bool(c.get("enabled")) and len(library()) >= c.get("min_shots", 10)


def fetch(shots: list[dict]) -> list[dict]:
    """Download the footage once per machine. Clips that can't be fetched are left out; photos only fill in when
    there are too few moving clips."""
    CACHE.mkdir(parents=True, exist_ok=True)
    for s in shots:
        if s.get("url") and not s["path"].exists():
            part = s["path"].with_suffix(".part")
            try:
                req = urllib.request.Request(s["url"], headers={"User-Agent": "Mozilla/5.0 (still-chosen)"})
                with urllib.request.urlopen(req, timeout=120) as r:
                    part.write_bytes(r.read())
                video.duration(part)  # a broken file fails here
                part.replace(s["path"])
            except Exception as e:
                print(f"[concert] {s['file']} is unavailable: {e!r}")
    have = [s for s in shots if s["path"].exists()]
    moving = [s for s in have if s["path"].suffix == ".mp4"]
    print(f"[concert] {len(moving)} moving clips ready")
    return moving if len(moving) >= 8 else have


def hits(audio: Path, start: float, total: float) -> list[tuple[float, float]]:
    """(time, strength) of the drum hits and chord changes, so cuts can land on them."""
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", str(start), "-t", str(total), "-i", str(audio), "-ac", "1",
                          "-ar", "8000", "-f", "s16le", "-"], check=True, capture_output=True).stdout
    x = np.frombuffer(raw, dtype=np.int16).astype(float) / 32768
    hop = 160
    e = np.log10((x[:len(x) // hop * hop].reshape(-1, hop) ** 2).mean(axis=1) + 1e-6)
    rise = np.maximum(0, e[3:] - e[:-3])
    return [((i + 2) * hop / 8000, float(v)) for i, v in enumerate(rise)]


def on_the_beat(shots: list[dict], beats: list[tuple[float, float]], reach: float = 0.35) -> list[dict]:
    """Move each cut to the strongest hit nearby. The total length stays the same."""
    clock, cuts = 0.0, []
    for s in shots:
        clock += s["seconds"]
        cuts.append(clock)
    last = 0.0
    for k, s in enumerate(shots):
        cut = cuts[k]
        if k < len(shots) - 1:
            near = [(v, t) for t, v in beats if abs(t - cut) <= reach and t - last >= 0.7 and cuts[k + 1] - t >= 0.7]
            if near:
                cut = max(near)[1]
        s["seconds"] = cut - last
        last = cut
    return shots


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
            nth = used[pick["file"]]
            used[pick["file"]] += 1
            last = pick["file"]
            first, end = pick.get("from", 0.0), pick.get("to")
            room = max(0.0, (end or 0.0) - first - (b - a) / count - 0.8)
            at = first + room * ((nth * 0.618 + rng.random() * 0.2) % 1.0)   # another part of the clip each time
            out.append({"path": pick["path"], "energy": e, "at": at, "end": end, "crop": pick.get("crop"), "seconds": (b - a) / count, "zoom_in": rng.random() < 0.6,
                        "pan": rng.choice([-1, 1]), "flip": used[pick["file"]] % 2 == 0})
    return out


def _segment(shot: dict, frames: int, size: tuple[int, int], out: Path) -> None:
    W, H = size
    grade = f"eq=brightness={DIM[shot['energy']]}:saturation=1.05"
    flip = "hflip," if shot["flip"] else ""
    fit = f"scale={W}:{H}:force_original_aspect_ratio=increase:flags=bicubic,crop={W}:{H}"
    # Every shot must carry the same colour settings. ffmpeg 7 restarts the picture when they change between two shots,
    # which wiped the title and all lyrics from the first cut on (Dec 31 2026).
    same = "scale=out_range=tv,format=yuv420p,setparams=range=tv:colorspace=bt709:color_primaries=bt709:color_trc=bt709,setsar=1"
    enc = ["-frames:v", str(frames), "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
           "-pix_fmt", "yuv420p", "-color_range", "tv", "-colorspace", "bt709", "-color_primaries", "bt709",
           "-color_trc", "bt709", "-r", str(FPS), str(out)]
    if shot["path"].suffix == ".mp4":
        at = shot.get("at", 0.0)
        have = (shot.get("end") or video.duration(shot["path"])) - at
        cut = ""
        if shot.get("crop"):
            x0, y0, share = shot["crop"]
            cut = f"crop=iw*{share}:ih*{share}:iw*{x0}:ih*{y0},"
        push = 0.0025 if shot["energy"] == "big" else 0.0008       # a camera push on top of the real movement
        zoom = (f"scale={W * 5 // 4 // 2 * 2}:{H * 5 // 4 // 2 * 2},crop=w='{W}':h='{H}':"
                f"x='(iw-ow)/2+(iw-ow)/2*{shot['pan']}*sin(n*{push * 8:.4f})':y='(ih-oh)/2',")
        slow = max(1.0, frames / FPS / max(0.1, have - 0.1))   # stretch a short clip instead of looping it
        video._run(["-ss", f"{at:.3f}", "-t", f"{have:.3f}", "-i", str(shot["path"]), "-vf",
                    f"setpts={slow:.4f}*(PTS-STARTPTS),fps={FPS},{cut}{flip}{fit},{zoom}tpad=stop_mode=clone:stop=-1,{grade},{same}", *enc])
    else:
        z = f"1.03+0.10*on/{frames}" if shot["zoom_in"] else f"1.13-0.10*on/{frames}"
        x = f"(iw-iw/zoom)*(0.5+{shot['pan'] * 0.35}*(on/{frames}-0.5))"
        big = f"scale={W * 2}:{H * 2}:force_original_aspect_ratio=increase:flags=bicubic,crop={W * 2}:{H * 2}"
        video._run(["-loop", "1", "-framerate", str(FPS), "-i", str(shot["path"]), "-vf",
                    f"{flip}{big},zoompan=z='{z}':x='{x}':y='(ih-ih/zoom)/2':d=1:s={W}x{H}:fps={FPS},{grade},{same}",
                    *enc])


def background(sections: list[dict], start: float, total: float, size: tuple[int, int], out: Path,
               seed: str, shots: list[dict] | None = None, audio: Path | None = None) -> Path:
    """Silent concert footage exactly `total` seconds long, cut to the song."""
    todo = plan(sections, start, total, shots or fetch(library()), seed)
    if audio:
        try:
            todo = on_the_beat(todo, hits(audio, start, total))
        except Exception as e:
            print(f"[concert] cuts not matched to the beat: {e!r}")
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
