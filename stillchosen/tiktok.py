"""TikTok clips: about 30 seconds around the song's biggest moment (Mike, Jan 1 2027).
The clip opens on the build, the chorus explodes a few seconds in, and the lyrics are on screen the whole time over
worship-night footage with real crowd pans. Different from the YouTube Short, which plays the final chorus only."""
from __future__ import annotations

import random
import re
import subprocess
import tempfile
from pathlib import Path

from . import concert, video

W, H, FPS = 1080, 1920, 30
LEAD, LENGTH = 9.0, 33.0      # seconds of build before the drop, and of clip in all
GOLD, WHITE = (255, 200, 61, 255), (255, 255, 255, 255)
# Wide crowd shots: the vertical frame sweeps across them, which is the crowd pan.
CROWD = {"pexels-26744649.mp4", "pexels-26744501.mp4", "pexels-34059094.mp4", "pexels-37849426.mp4", "mixkit-4188.mp4",
         "wide-singer.mp4", "arena-peak.mp4", "pexels-37639709.mp4", "pexels-37639524.mp4"}
OPENERS = ["arena-peak.mp4", "pexels-37849426.mp4", "wide-singer.mp4", "mixkit-4188.mp4", "pexels-26744649.mp4"]
SKIP = {"pexels-39499296.mp4"}   # a screen with someone else's words on it


def loudness(audio: Path) -> list[float]:
    """dB for every half second."""
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(audio), "-ac", "1", "-ar", "16000", "-f", "s16le", "-"],
                         check=True, capture_output=True).stdout
    x = np.frombuffer(raw, dtype=np.int16).astype(float) / 32768
    x = x[:len(x) // 8000 * 8000].reshape(-1, 8000)
    return [float(v) for v in 10 * np.log10((x ** 2).mean(axis=1) + 1e-7)]


def find_drop(sections: list[dict], loud: list[float], avoid: float | None = None) -> float:
    """The moment the song explodes: the section start with the biggest jump into the loudest music, late in the song."""
    def mean(a: float, b: float) -> float:
        part = loud[max(0, int(a * 2)):max(1, int(b * 2))]
        return sum(part) / len(part) if part else -60.0
    total, best = len(loud) / 2, None
    for s in sections:
        if not s["lines"] or s["start"] < total * (0.45 if avoid is None else 0.15) or s["start"] + LENGTH - LEAD > total - 5:
            continue
        t = s["line_times"][0][0] if s.get("line_times") else s["start"]
        if avoid is not None and abs(t - avoid) < 20:      # a second cut needs a different part of the song
            continue
        after, before = mean(t, t + 14), mean(t - 9, t - 0.5)
        score = after + min(10.0, after - before)      # loud, and a real jump from what came just before
        if best is None or score > best[0]:
            best = (score, t)
    if best is None:
        raise ValueError("no big moment found")
    # the band comes in up to a second or so before or after the singer: take the sharpest rise nearby
    t = best[1]
    near = [(loud[i + 1] - loud[i - 2], (i + 0.0) / 2) for i in range(int(t * 2) - 4, int(t * 2) + 3) if 2 <= i < len(loud) - 1]
    rise, at = max(near)
    return at if rise >= 4 else t


def window(sections: list[dict], drop: float) -> tuple[float, float]:
    """(start, seconds): begins on a sung line in the build and ends after a finished line."""
    times = sorted(t for s in sections for t in s.get("line_times") or [])
    opens = [a for a, _ in times if 4.5 <= drop - a <= 13.5]
    start = min(opens, key=lambda a: abs(drop - a - LEAD)) - 0.35 if opens else drop - LEAD
    ends = [b for _, b in times if 27 <= b - start <= 39]
    end = min(ends, key=lambda b: abs(b - start - LENGTH)) + 0.9 if ends else start + LENGTH
    return max(0.0, start), end - max(0.0, start)


def shot_list(drop: float, total: float, shots: list[dict], seed: str) -> list[dict]:
    """Longer, closer shots in the build; at the drop a sweeping arena shot, then fast cuts where every other one is crowd."""
    rng = random.Random(seed)
    shots = [s for s in shots if s["file"] not in SKIP]
    crowd, close = [s for s in shots if s["file"] in CROWD], [s for s in shots if s["file"] not in CROWD]
    rng.shuffle(crowd)
    rng.shuffle(close)
    opener = next((s for n in rng.sample(OPENERS, len(OPENERS)) for s in crowd if s["file"] == n), (crowd or shots)[0])
    crowd = [s for s in crowd if s is not opener] + [opener]
    out, used = [], {}

    def add(pick: dict, secs: float, energy: str, hit: bool = False) -> None:
        k = used[pick["file"]] = used.get(pick["file"], 0) + 1
        first, end = pick.get("from", 0.0), pick.get("to") or video.duration(pick["path"])
        room = max(0.0, end - first - secs - 0.3)
        out.append({**pick, "seconds": secs, "energy": energy, "hit": hit, "at": first + room * ((k * 0.618) % 1.0 if k > 1 else 0.15),
                    "sweep": pick["file"] in CROWD, "way": rng.choice([-1, 1])})
    n = max(2, round(drop / 3.0))
    for i in range(n):
        add(close[i % len(close)], drop / n, "build")
    add(opener, 3.4, "big", hit=True)
    left = total - drop - 3.4
    m = max(1, round(left / 1.9))
    a = b = 0
    for i in range(m):
        if i % 2:
            pick, a = crowd[a % len(crowd)], a + 1
        else:
            pick, b = close[(n + b) % len(close)], b + 1
        add(pick, left / m, "big")
    return out


def segment(shot: dict, frames: int, out: Path) -> None:
    secs = frames / FPS
    have = (shot.get("to") or video.duration(shot["path"])) - shot["at"]
    slow = max(1.0, secs / max(0.1, have - 0.1))
    dim = -0.10 if shot["energy"] == "build" else -0.05
    cut = ""
    if shot.get("crop"):
        x0, y0, share = shot["crop"]
        cut = f"crop=iw*{share}:ih*{share}:iw*{x0}:ih*{y0},"
    if shot["sweep"]:    # travel across the crowd, about 280 px a second
        go = f"min(iw-ow,{280 * secs:.0f})"
        move = f"scale=-2:{H}:flags=bicubic,crop={W}:{H}:x='(iw-ow)/2+{shot['way']}*{go}*(n/{max(1, frames)}-0.5)':y=0"
    else:                # a slow push in
        big = f"scale={W * 9 // 8 // 2 * 2}:{H * 9 // 8 // 2 * 2}:force_original_aspect_ratio=increase:flags=bicubic"
        move = f"{big},crop={W}:{H}:x='(iw-ow)/2+40*{shot['way']}*(n/{max(1, frames)}-0.5)':y='(ih-oh)*(0.35+0.3*n/{max(1, frames)})'"
    flash = f"{dim}+0.55*exp(-7*t)" if shot["hit"] else f"{dim}"
    same = "scale=out_range=tv,format=yuv420p,setparams=range=tv:colorspace=bt709:color_primaries=bt709:color_trc=bt709,setsar=1"
    video._run(["-ss", f"{shot['at']:.3f}", "-t", f"{have:.3f}", "-i", str(shot["path"]), "-vf",
                f"setpts={slow:.4f}*(PTS-STARTPTS),fps={FPS},{cut}{move},tpad=stop_mode=clone:stop=-1,"
                f"eq=brightness='{flash}':saturation=1.12:contrast=1.06:eval=frame,{same}",
                "-frames:v", str(frames), "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-pix_fmt", "yuv420p",
                "-color_range", "tv", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
                "-r", str(FPS), str(out)])


def words(path: Path, rows: list[tuple[str, int, tuple]], top: int, room: int = 860) -> Path:
    """Centered bold text, each row (text, size, colour), shrunk together if a row is too wide, with a soft shadow."""
    from PIL import Image, ImageDraw, ImageFilter, ImageFont
    fonts = lambda k: [ImageFont.truetype(str(video.LIVE_FONT), int(s * k)) for _, s, _ in rows]
    widest = max(f.getlength(t) for f, (t, _, _) in zip(fonts(1), rows))
    k = min(1.0, room / widest)
    img, sharp = Image.new("RGBA", (W, H), (0, 0, 0, 0)), []
    d, y = ImageDraw.Draw(img), top
    for f, (t, s, colour) in zip(fonts(k), rows):
        d.text((W / 2, y + 4), t, font=f, fill=(0, 0, 0, 255), anchor="mt", stroke_width=int(s * k * 0.09), stroke_fill=(0, 0, 0, 255))
        sharp.append((y, t, f, colour, s))
        y += int(s * k * 1.24)
    shadow = img.filter(ImageFilter.GaussianBlur(14))
    img = Image.alpha_composite(shadow, shadow)
    d = ImageDraw.Draw(img)
    for y, t, f, colour, s in sharp:
        d.text((W / 2, y), t, font=f, fill=colour, anchor="mt", stroke_width=max(2, s // 40), stroke_fill=(0, 0, 0, 255))
    img.save(path)
    return path


def lyric_rows(line: str, size: int) -> list[tuple[str, int, tuple]]:
    """One sung line, split at its comma when it has one, otherwise wrapped evenly."""
    line = line.upper().strip()
    parts = []
    for p in re.split(r"(?<=,)\s", line):      # "HOLY, HOLY," stays together
        if parts and len(parts[-1]) + len(p) + 1 <= 17:
            parts[-1] += " " + p
        else:
            parts.append(p)
    rows = []
    for p in (parts if 1 < len(parts) <= 3 else [line]):
        n = -(-len(p) // 17)
        best = video._wrap(p, 17)
        for w in range(max(8, len(p) // max(1, n)), 18):   # the narrowest wrap with the same number of rows is the evenest
            if len(video._wrap(p, w)) == len(best):
                best = video._wrap(p, w)
                break
        rows += best
    return [(r, size, WHITE) for r in rows]


def captions(sections: list[dict], start: float, total: float) -> list[tuple[float, float, str]]:
    lines = sorted((t[0], t[1], x) for s in sections for x, t in zip(s["lines"], s.get("line_times") or []))
    out = []
    for i, (a, b, x) in enumerate(lines):
        nxt = lines[i + 1][0] if i + 1 < len(lines) else b + 2
        a, b = a - start - 0.15, min(nxt - 0.15, b + 1.2) - start
        if b > 0.3 and a < total - 1.8:     # no line that only flashes up at the end
            out.append((max(0.0, a), min(total, b), x))
    return out


def render(audio: Path, sections: list[dict], title: str, artist: str, hook: str, out: Path, seed: str,
           shots: list[dict] | None = None, avoid: float | None = None) -> dict:
    if not any(s.get("line_times") for s in sections):
        raise ValueError("this song has no line timings, so its lyrics can't be shown in time")
    drop_at = find_drop(sections, loudness(audio), avoid)
    start, total = window(sections, drop_at)
    drop = drop_at - start
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        todo = shot_list(drop, total, shots or concert.fetch(concert.library()), seed)
        beats, hit = concert.hits(audio, start, total), next(i for i, s in enumerate(todo) if s["hit"])
        todo = concert.on_the_beat(todo[:hit] + [dict(todo[hit], seconds=0.0)], [])[:hit] + concert.on_the_beat(
            todo[hit:], [(t - drop, v) for t, v in beats])          # the drop itself never moves
        clock, done, names = 0.0, 0, []
        for k, shot in enumerate(todo):
            clock += shot["seconds"]
            frames = round(clock * FPS) - done
            if frames > 0:
                done += frames
                segment(shot, frames, tmp / f"{k:03}.mp4")
                names.append(f"file '{tmp / f'{k:03}.mp4'}'")
        (tmp / "list.txt").write_text("\n".join(names))
        video._run(["-f", "concat", "-safe", "0", "-i", str(tmp / "list.txt"), "-c", "copy", str(tmp / "bg.mp4")])

        layers = [(words(tmp / "hook.png", [(r, 84, GOLD) for r in video._wrap(hook.upper(), 20)], 250), 0.0, drop)]
        layers.append((words(tmp / "name.png", [(title.upper(), 46, GOLD), (artist.upper(), 34, WHITE)], 250), drop, total - 3.2))
        layers.append((words(tmp / "end.png", [("FULL SONG ON YOUTUBE", 58, GOLD), (artist.upper(), 50, WHITE)], 250), total - 3.2, total))
        sung = []
        for i, (a, b, x) in enumerate(captions(sections, start, total)):
            rows = lyric_rows(x, 104 if b <= drop + 0.5 else 124)
            high = sum(int(s * 1.24) for _, s, _ in rows)
            lay = words(tmp / f"l{i}.png", rows, int(H * 0.60) - high // 2)
            layers.append((lay, a, b))
            sung.append((lay, (a + b) / 2))
        inputs, chain, last = ["-i", str(tmp / "bg.mp4")], [], "[0:v]"
        for i, (lay, a, b) in enumerate(layers, 1):
            inputs += ["-i", str(lay)]
            chain.append(f"{last}[{i}:v]overlay=0:0:enable='gte(t,{a:.2f})*lt(t,{b:.2f})'[o{i}]")
            last = f"[o{i}]"
        chain.append(f"{last}format=yuv420p[v]")
        # One fixed gain for the whole clip. loudnorm would lift the quiet build and flatten the crescendo.
        part = loudness(audio)[int(drop_at * 2):int((start + total) * 2)]
        gain = max(-6.0, min(8.0, -12.5 - sum(part) / len(part)))
        af = (f"volume={gain:.2f}dB,alimiter=limit=0.89:level=false,afade=t=in:d=0.25,"
              f"afade=t=out:st={total - 1.3:.2f}:d=1.3,aresample=48000")
        video._run(inputs + ["-ss", f"{start:.3f}", "-t", f"{total:.3f}", "-i", str(audio), "-filter_complex", ";".join(chain),
                             "-map", "[v]", "-map", f"{len(layers) + 1}:a", "-af", af, "-c:v", "libx264", "-preset", "medium",
                             "-crf", "20", "-maxrate", "12M", "-bufsize", "24M", "-r", str(FPS), "-c:a", "aac", "-b:a", "256k",
                             "-t", f"{total:.3f}", "-movflags", "+faststart", str(out)])
        video.check_words(out, sung)
    check_sound(out)
    return {"start": round(start, 2), "drop": round(drop, 2), "seconds": round(total, 1)}


def check_sound(path: Path) -> None:
    """Hard rule: a TikTok never goes out silent."""
    raw = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(path), "-map", "0:a:0", "-af", "volumedetect", "-f", "null", "-"],
                         capture_output=True, text=True)
    m = re.search(r"mean_volume: (-?[\d.]+) dB", raw.stderr)
    if raw.returncode or not m or float(m.group(1)) < -35:
        raise RuntimeError("the TikTok has no audible sound, so it must not be posted")


def caption(song: dict) -> str:
    """Hook, song, a question to answer, hashtags. No artist names and no links."""
    from . import seo
    x, tags = seo.song_seo(song), "#worship #christiantiktok #worshipsongs #christianmusic #jesus"
    hook = x["short_hook"].rstrip()
    hook += "" if hook[-1:] in ".!?" else "."
    return f"{hook} 🙌\n\n\"{song['title']}\" by Still Chosen ({song['scripture']}). {x['question']}\n\n{tags}"


def make_all(cfg: dict, state: dict, save, most: int = 6) -> list[str]:
    """Cut two clips for every new-style song and keep them with the song's other files: `tiktok` is the biggest moment,
    `tiktok2` another big part of the song, for the days with no new song. Each holds the public link and caption."""
    import os
    from .storage import get_storage
    made = []
    jobs = [(t, key) for key in ("tiktok", "tiktok2") for t in state["tracks"]
            if t.get("maker") == "suno" and t.get("status") in ("approved", "scheduled") and not t.get(key)]
    for t, key in jobs:
        if len(made) >= most:
            break
        song, name = t["song"], f"{key}.mp4"
        first = t.get("tiktok")
        if key == "tiktok2" and not first:
            continue
        try:
            with tempfile.TemporaryDirectory() as td:
                tmp = Path(td)
                get_storage().get(t["tag"], tmp)
                hook = _hook(song) if key == "tiktok" else song["title"]
                info = render(tmp / "audio.mp3", song["chunks"], t["title"], cfg["brand"], hook, tmp / name, t["id"] + key[6:],
                              avoid=first["start"] + first["drop"] if key == "tiktok2" else None)
                get_storage().add(t["tag"], [tmp / name])
        except Exception as e:      # one bad song never stops the others
            print(f"[tiktok] {t['title']} {key} failed: {e!r}")
            continue
        repo = os.environ.get("GITHUB_REPOSITORY", "")
        t[key] = {**info, "url": f"https://github.com/{repo}/releases/download/{t['tag']}/{name}",
                  "caption": caption(song) if key == "tiktok" else second_caption(song)}
        save(state)
        made.append(f"{t['title']} {key}")
        print(f"[tiktok] {t['title']} {key}: {info}")
    print(f"[tiktok] {len(made)} clips made")
    return made


def second_caption(song: dict) -> str:
    from . import seo
    x = seo.song_seo(song)
    return (f"{x['question']} 🙏\n\n\"{song['title']}\" by Still Chosen ({song['scripture']}).\n\n"
            "#worship #worshipmusic #christiantiktok #praiseandworship #faith")


def _hook(song: dict) -> str:
    from . import seo
    return seo.song_seo(song)["short_hook"]
