"""All ffmpeg work: animated video, thumbnail, square cover, weekly mix, WAV export."""
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from pathlib import Path

FPS = 30
LOOP_SECONDS = 20

FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/Library/Fonts/Arial Bold.ttf",
]


def _run(args: list[str]) -> None:
    res = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"ffmpeg failed: {res.stderr[-1500:]}")


def _font() -> str | None:
    for f in FONT_CANDIDATES:
        if Path(f).exists():
            return f
    if shutil.which("fc-match"):
        out = subprocess.run(["fc-match", "-f", "%{file}", "sans:bold"], capture_output=True, text=True).stdout
        if out and Path(out).exists():
            return out
    return None


def duration(path: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                          "-of", "json", str(path)], capture_output=True, text=True, check=True).stdout
    return float(json.loads(out)["format"]["duration"])


def _text_layer(path: Path, w: int, h: int, lines: list[tuple[str, int, str, str]]) -> Path:
    """Transparent PNG with the text, drawn with Pillow and composited with ffmpeg's `overlay`.
    This avoids ffmpeg's drawtext filter, which many static ffmpeg builds don't include.
    lines: (text, fontsize, x, y) where x is a number or "center" and y may be negative (from bottom)."""
    from PIL import Image, ImageDraw, ImageFont

    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    font_path = _font()
    for text, size, x, y in lines:
        try:
            font = ImageFont.truetype(font_path, size) if font_path else ImageFont.load_default(size=size)
        except Exception:
            font = ImageFont.load_default()
        box = draw.textbbox((0, 0), text, font=font)
        tw, th = box[2] - box[0], box[3] - box[1]
        px = (w - tw) // 2 if x == "center" else int(x)
        py = h + int(y) - th if int(y) < 0 else int(y)
        draw.text((px + 3, py + 3), text, font=font, fill=(0, 0, 0, 150))
        draw.text((px, py), text, font=font, fill=(255, 255, 255, 235))
    img.save(path)
    return path


def prepare_audio(audio: Path, out: Path, plays: int = 1, crossfade: float = 6.0) -> Path:
    """YouTube audio: optionally repeat the song with smooth crossfades, then loudness-normalize
    with true-peak headroom so nothing clips (clipping is what sounds 'scratchy')."""
    plays = max(1, int(plays))
    inputs: list[str] = []
    for _ in range(plays):
        inputs += ["-i", str(audio)]
    chain, prev = [], "[0:a]"
    for i in range(1, plays):
        chain.append(f"{prev}[{i}:a]acrossfade=d={crossfade}:c1=qsin:c2=qsin[x{i}]")
        prev = f"[x{i}]"
    chain.append(f"{prev}loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[out]")
    _run([*inputs, "-filter_complex", ";".join(chain), "-map", "[out]",
          "-c:a", "pcm_s16le", str(out)])
    return out


def render_video(image: Path, audio: Path, out: Path, title: str, artist: str,
                 plays: int = 1, size: tuple[int, int] = (2560, 1440), crf: int = 18) -> Path:
    """1440p video: a seamless 20s slow 'breathing' zoom loop, stream-copied for the full length.
    1440p (not 1080p) makes YouTube use its higher-quality encoder, so the art stays sharp.
    Rendering only 20s keeps even hour-long mixes fast and cheap on GitHub's runners."""
    out.parent.mkdir(parents=True, exist_ok=True)
    W, H = size
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        frames = FPS * LOOP_SECONDS
        z = f"1.0+0.03*(1-cos(2*PI*on/{frames}))/2"
        layer = _text_layer(tmp / "text.png", W, H, [
            (artist, int(40 * H / 1440), str(int(80 * W / 2560)), str(int(66 * H / 1440))),
            (title, int(72 * H / 1440), str(int(80 * W / 2560)), str(int(-94 * H / 1440))),
        ])
        # Upscale well beyond the output size first so zoompan's pixel rounding doesn't shimmer/blur.
        fc = (f"[0:v]crop=iw:iw*9/16,scale={W*2}:{H*2}:flags=lanczos,"
              f"zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={W}x{H}:fps={FPS},"
              "unsharp=5:5:0.6,vignette=PI/5[bg];[bg][1:v]overlay=0:0,format=yuv420p[v]")
        loop = tmp / "loop.mp4"
        _run(["-i", str(image), "-i", str(layer), "-filter_complex", fc, "-map", "[v]",
              "-frames:v", str(frames), "-c:v", "libx264", "-preset", "fast",
              "-tune", "stillimage", "-crf", str(crf), "-maxrate", "8M", "-bufsize", "16M",
              "-g", str(FPS * 2), str(loop)])
        wav = prepare_audio(audio, tmp / "audio.wav", plays)
        # explicit -t (not -shortest): with an infinite stream-copied loop, -shortest can run forever
        length = duration(wav)
        loops = int(length // LOOP_SECONDS) + 1
        _run(["-stream_loop", str(loops), "-i", str(loop), "-i", str(wav),
              "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "384k",
              "-t", f"{length:.3f}", "-movflags", "+faststart", str(out)])
    return out


def thumbnail(image: Path, out: Path, title: str, subtitle: str | None = None) -> Path:
    with tempfile.TemporaryDirectory() as td:
        title = title.split(" (")[0]
        size = 96
        try:  # shrink until the title fits the frame with margins
            from PIL import ImageFont
            fp = _font()
            while size > 40 and fp and ImageFont.truetype(fp, size).getlength(title) > 1180:
                size -= 4
        except Exception:
            size = 96 if len(title) <= 22 else 72 if len(title) <= 30 else 56
        lines = [(title, size, "center", "-90")]
        if subtitle:
            lines = [(subtitle, 46, "center", "60"), (title, size, "center", "-90")]
        layer = _text_layer(Path(td) / "text.png", 1280, 720, lines)
        _run(["-i", str(image), "-i", str(layer), "-filter_complex",
              "[0:v]crop=iw:iw*9/16,scale=1280:720:flags=lanczos,vignette=PI/5[bg];[bg][1:v]overlay=0:0",
              "-frames:v", "1", "-q:v", "3", str(out)])
    return out


def hook_thumbnail(image: Path, out: Path, text: str) -> Path:
    """Thumbnail that reads on a phone: brightened art, two or three huge words per line, last line gold."""
    from PIL import Image, ImageDraw, ImageEnhance, ImageFont

    W, H = 1280, 720
    im = Image.open(image).convert("RGB")
    ch = im.width * 9 // 16
    top = max(0, (im.height - ch) // 2)
    im = im.crop((0, top, im.width, min(im.height, top + ch))).resize((W, H), Image.LANCZOS)
    mean = sum(i * n for i, n in enumerate(im.convert("L").histogram())) / (W * H)
    im = ImageEnhance.Brightness(im).enhance(min(1.7, max(1.15, 92 / max(mean, 1))))  # dark scenes get more light
    im = ImageEnhance.Contrast(ImageEnhance.Color(im).enhance(1.25)).enhance(1.06)
    shade = Image.linear_gradient("L").resize((W, H)).point(lambda v: int(max(0, v - 90) * 1.15))
    im.paste(Image.new("RGB", (W, H), (4, 10, 20)), (0, 0), shade)
    words = text.upper().split()
    best = [words]
    if len(words) > 1:  # the most even two-line split
        cut = min(range(1, len(words)), key=lambda i: abs(len(" ".join(words[:i])) - len(" ".join(words[i:]))))
        best = [words[:cut], words[cut:]]
    rows = [" ".join(r) for r in best]
    path = str(Path(__file__).resolve().parent.parent / "assets" / "fonts" / "Anton-Regular.ttf")
    size = 236 if len(rows) > 1 else 260  # as big as fits: most people see this an inch wide on a phone
    room = [W - 130] * (len(rows) - 1) + [W - 250]  # the last line stays clear of YouTube's time stamp
    while size > 80 and any(ImageFont.truetype(path, size).getlength(r) > m for r, m in zip(rows, room)):
        size -= 4
    font, d = ImageFont.truetype(path, size), ImageDraw.Draw(im)
    step = int(size * 1.12)
    base = H - 48 - step * (len(rows) - 1)
    for i, r in enumerate(rows):
        fill = (255, 200, 61) if i == len(rows) - 1 else (255, 255, 255)
        d.text((56, base + i * step), r, font=font, fill=fill, anchor="ls", stroke_width=max(5, size // 26),
               stroke_fill=(5, 10, 18))
    im.save(out, quality=92)
    return out


def render_short(image: Path, audio: Path, out: Path, title: str, start: float,
                 seconds: float = 45.0, tag: str = "lofi hymn") -> Path:
    """Vertical 1080x1920 YouTube Short: blurred art background, the art in the middle, big title."""
    W, H = 1080, 1920
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        words, rows, cur = title.split(), [], ""
        for w in words:  # wrap the title to ~16 characters per line
            if len(cur) + len(w) + 1 > 16 and cur:
                rows.append(cur)
                cur = w
            else:
                cur = f"{cur} {w}".strip()
        rows.append(cur)
        lines = [(r, 86, "center", str(300 + i * 104)) for i, r in enumerate(rows[:4])]
        lines.append((tag, 52, "center", "-330"))
        layer = _text_layer(tmp / "text.png", W, H, lines)
        # compose the still frame once, then encode it (per-frame blur filters are slow)
        frame = tmp / "frame.png"
        fc = (f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},boxblur=28:2,"
              "eq=brightness=-0.08[bg];"
              f"[0:v]scale={W}:-2:flags=lanczos[fg];[bg][fg]overlay=0:(H-h)/2[m];"
              "[m][1:v]overlay=0:0[v]")
        _run(["-i", str(image), "-i", str(layer), "-filter_complex", fc, "-map", "[v]",
              "-frames:v", "1", str(frame)])
        af = (f"afade=t=in:d=1.5,afade=t=out:st={seconds - 2.5}:d=2.5,"
              "loudnorm=I=-14:TP=-1.5,aresample=48000")
        _run(["-loop", "1", "-framerate", "30", "-i", str(frame), "-ss", f"{max(0.0, start):.2f}",
              "-t", f"{seconds:.2f}", "-i", str(audio), "-map", "0:v", "-map", "1:a", "-af", af,
              "-c:v", "libx264", "-preset", "fast", "-tune", "stillimage", "-crf", "20",
              "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "256k",
              "-t", f"{seconds:.2f}", "-movflags", "+faststart", str(out)])
    return out


def _wrap(text: str, width: int) -> list[str]:
    words, rows, cur = text.split(), [], ""
    for w in words:
        if len(cur) + len(w) + 1 > width and cur:
            rows.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    if cur:
        rows.append(cur)
    return rows


def _lyric_layer(path: Path, w: int, h: int, lines: list[str], header: str, size: int) -> Path:
    rows = [r for ln in lines for r in _wrap(ln, 46 if w > h else 24)]
    while len(rows) * size * 1.35 > h * 0.62 and size > 30:
        size -= 4
    block = len(rows) * int(size * 1.35)
    top = (h - block) // 2 + (int(h * 0.04) if w > h else int(h * 0.12))
    spec = [(header, int(size * 0.55), "center", str(top - int(size * 1.4)))] if header else []
    spec += [(r, size, "center", str(top + i * int(size * 1.35))) for i, r in enumerate(rows)]
    return _text_layer(path, w, h, spec)


LIVE_FONT = Path(__file__).resolve().parent.parent / "assets" / "fonts" / "Anton-Regular.ttf"


def _hook_layer(path: Path, w: int, h: int, hook: str, under: str) -> Path:
    """The Short's opening words, big and always inside the frame, with the song's name beneath."""
    from PIL import Image, ImageDraw, ImageFont

    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d, size, room = ImageDraw.Draw(img), int(w * 0.105), int(w * 0.86)
    while True:
        font = ImageFont.truetype(str(LIVE_FONT), size)
        rows = _wrap(hook.upper(), max(8, int(room / font.getlength("N"))))
        if size <= 48 or (len(rows) <= 3 and max(font.getlength(r) for r in rows) <= room):
            break
        size -= 4
    y = int(h * 0.1)
    for r in rows:
        d.text((w / 2, y), r, font=font, fill=(255, 255, 255, 250), anchor="mt", stroke_width=max(4, size // 18),
               stroke_fill=(5, 10, 18, 235))
        y += int(size * 1.25)
    small = int(w * 0.05)
    while small > 28 and ImageFont.truetype(str(LIVE_FONT), small).getlength(under) > room:
        small -= 2
    d.text((w / 2, y + 12), under, font=ImageFont.truetype(str(LIVE_FONT), small), fill=(255, 200, 61, 250),
           anchor="mt", stroke_width=4, stroke_fill=(5, 10, 18, 235))
    img.save(path)
    return path


def lyrics_srt(sections: list[dict]) -> str:
    """Caption file with every sung line at the time it's sung; empty if the song has no real timings."""
    def ts(x: float) -> str:
        ms = int(round(max(0.0, x) * 1000))
        return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"
    rows = [(a, b, x) for s in sections if s.get("line_times") for x, (a, b) in zip(s["lines"], s["line_times"])]
    out = []
    for i, (a, b, x) in enumerate(rows):
        end = max(b, a + 1.0)
        if i + 1 < len(rows):
            end = min(end, max(a + 0.2, rows[i + 1][0]))
        out.append(f"{i + 1}\n{ts(a)} --> {ts(end)}\n{x}\n")
    return "\n".join(out)


def live_captions(sections: list[dict], most: int = 4) -> list[dict]:
    """Split long sections so at most `most` lines show at once, timed by how much there is to sing."""
    out = []
    for s in sections:
        lines = s["lines"]
        if lines and s.get("line_times"):  # real timings: words come up as they're sung and clear in the gaps
            n = -(-len(lines) // most)
            per = -(-len(lines) // n)
            for i in range(0, len(lines), per):
                t = s["line_times"][i:i + per]
                following = s["line_times"][i + per][0] - 0.3 if i + per < len(lines) else s["end"]
                out.append({**s, "lines": lines[i:i + per], "start": max(0.0, t[0][0] - 0.3),
                            "end": max(t[-1][1], min(following, t[-1][1] + 2.5))})
            continue
        n = max(1, -(-len(lines) // most))
        per = -(-len(lines) // n) if lines else 0
        groups = [lines[i:i + per] for i in range(0, len(lines), per)] if lines else []
        weight, clock = sum(len(x) for x in lines) or 1, s["start"]
        for g in groups:
            end = clock + (s["end"] - s["start"]) * sum(len(x) for x in g) / weight
            out.append({**s, "lines": g, "start": clock, "end": end})
            clock = end
    for this, after in zip(out, out[1:]):  # never two captions on top of each other
        this["end"] = max(this["start"], min(this["end"], after["start"]))
    return out


def _live_lyric_layer(path: Path, w: int, h: int, lines: list[str]) -> Path:
    """Bold lyrics low on the screen over a soft shadow, so the concert stays visible."""
    from PIL import Image, ImageDraw, ImageFilter, ImageFont

    size = int(h * (0.036 if h > w else 0.058))
    font = ImageFont.truetype(str(LIVE_FONT), size)
    rows = [r for ln in lines for r in _wrap(ln.upper(), 60 if w > h else 29)]
    step, floor = int(size * 1.32), int(h * (0.80 if h > w else 0.90))
    top = floor - step * len(rows)
    shade = Image.new("L", (1, h), 0)
    for y in range(h):
        up = (y - (top - h * 0.16)) / (h * 0.22)
        shade.putpixel((0, y), int(165 * min(1.0, max(0.0, up))))
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    img.putalpha(shade.resize((w, h)))
    glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw, sharp = ImageDraw.Draw(glow), []
    for i, row in enumerate(rows):
        x = (w - draw.textlength(row, font=font)) / 2
        draw.text((x, top + i * step + 3), row, font=font, fill=(0, 0, 0, 230))
        sharp.append((x, top + i * step, row))
    img = Image.alpha_composite(img, glow.filter(ImageFilter.GaussianBlur(size * 0.12)))
    draw = ImageDraw.Draw(img)
    for x, y, row in sharp:
        draw.text((x, y), row, font=font, fill=(255, 255, 255, 250))
    img.save(path)
    return path


class LyricsMissing(RuntimeError):
    """The finished video doesn't show its words, so it must not be uploaded."""


def check_words(video_file: Path, layers: list[tuple[Path, float]]) -> None:
    """Look at the finished video at each (text layer, second) and fail unless the white letters are really there."""
    import numpy as np
    from PIL import Image

    gone = []
    for layer, at in layers:
        rgba = np.asarray(Image.open(layer).convert("RGBA")).astype(int)
        letters = (rgba[..., 3] >= 245) & (rgba[..., :3].min(axis=2) >= 250)
        h, w = letters.shape
        raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", f"{at:.2f}", "-i", str(video_file), "-frames:v", "1",
                              "-f", "rawvideo", "-pix_fmt", "gray", "-"], check=True, capture_output=True).stdout
        frame = np.frombuffer(raw, dtype=np.uint8)
        if frame.size != h * w or not letters.any() or (frame.reshape(h, w)[letters] > 170).mean() < 0.8:
            gone.append(round(at, 1))
    if gone:
        raise LyricsMissing(f"the lyrics aren't visible in the video at {gone[:6]} seconds, so it was not uploaded")
    print(f"[video] lyrics visible at all {len(layers)} places checked")


def render_lyric_video(image: Path, audio: Path, out: Path, sections: list[dict], title: str, artist: str,
                       size: tuple[int, int] = (1920, 1080), start: float = 0.0, seconds: float | None = None,
                       vertical_title: str | None = None, footage: Path | None = None) -> Path:
    """Lyric video: the song's artwork, dimmed, with each section's lyrics shown while it plays.
    sections: [{start, end, name, lines}]. With start/seconds it renders an excerpt (used for Shorts).
    footage: a silent video to use as the background instead of the still artwork."""
    W, H = size
    if footage:
        sections = live_captions(sections)
    total = seconds if seconds is not None else duration(audio) - start
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        # background: art filling the frame, darkened so white lyrics read well
        bg = tmp / "bg.png"
        fc = (f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
              "eq=brightness=-0.16:saturation=0.9[v]")
        if H > W:  # vertical: blurred fill + art in the middle
            fc = (f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},boxblur=26:2,"
                  f"eq=brightness=-0.2[b];[0:v]scale={W}:-2[f];[b][f]overlay=0:(H-h)/2,eq=brightness=-0.12[v]")
        _run(["-i", str(image), "-filter_complex", fc, "-map", "[v]", "-frames:v", "1", str(bg)])
        if vertical_title and H > W:
            title_layer = _hook_layer(tmp / "title.png", W, H, vertical_title,
                                      title if vertical_title.lower() != title.lower() else artist)
        else:
            title_layer = _text_layer(tmp / "title.png", W, H,
                                      [(title, int(H * 0.06), "center", str(int(H * 0.09)))] if W > H else [])
        artist_layer = _text_layer(tmp / "artist.png", W, H,
                                   [(artist, int(H * 0.028), "center", str(-int(H * (0.05 if H > W else 0.06))))])
        back = ["-i", str(footage)] if footage else ["-loop", "1", "-framerate", "24", "-i", str(bg)]
        inputs = [*back, "-i", str(title_layer), "-i", str(artist_layer)]
        chain, last = [], "[0:v]"
        idx = 3
        win0, win1 = start, start + total
        shown = [s for s in sections if s["lines"] and s["end"] > win0 and s["start"] < win1]
        words: list[tuple[Path, float]] = []
        for k, s in enumerate(shown):
            lay = _live_lyric_layer(tmp / f"l{k}.png", W, H, s["lines"]) if footage else \
                _lyric_layer(tmp / f"l{k}.png", W, H, s["lines"], "", int(H * (0.034 if H > W else 0.05)))
            inputs += ["-i", str(lay)]
            a, b = max(0.0, s["start"] - start - 0.3), min(total, s["end"] - start - 0.3)
            chain.append(f"{last}[{idx}:v]overlay=0:0:enable='between(t,{a:.2f},{b:.2f})'[o{k}]")
            last = f"[o{k}]"
            idx += 1
            if b - a > 0.5:
                words.append((lay, (a + b) / 2))
        # the title shows until the first lyrics appear (and in Shorts the whole time)
        first = (shown[0]["start"] - start - 0.3) if (shown and H < W) else total
        chain.append(f"{last}[1:v]overlay=0:0:enable='lt(t,{max(0.0, first):.2f})'[t]")
        chain.append("[t][2:v]overlay=0:0,format=yuv420p[v]")
        af = "loudnorm=I=-14:TP=-1.5,aresample=48000"
        if seconds is not None:
            af = f"afade=t=in:d=0.8,afade=t=out:st={max(0.0, total - 2.0):.2f}:d=2," + af
        _run(inputs + ["-ss", f"{start:.2f}", "-t", f"{total:.2f}", "-i", str(audio),
                       "-filter_complex", ";".join(chain), "-map", "[v]", "-map", f"{idx}:a", "-af", af,
                       "-c:v", "libx264", "-preset", "veryfast", *([] if footage else ["-tune", "stillimage"]), "-crf", "20",
                       "-r", "24",
                       "-c:a", "aac", "-b:a", "256k", "-t", f"{total:.2f}", "-movflags", "+faststart", str(out)])
        if footage:
            check_words(out, words)
    return out


def square_cover(image: Path, out: Path) -> Path:
    """3000x3000 JPG for Spotify/DistroKid (no text, per store rules)."""
    _run(["-i", str(image), "-vf", "crop=ih:ih,scale=3000:3000:flags=lanczos",
          "-frames:v", "1", "-q:v", "2", str(out)])
    return out


def to_master(audio: Path, out: Path) -> Path:
    """16-bit/44.1kHz lossless (FLAC, half the size of WAV; DistroKid accepts it),
    loudness-normalized to streaming level (-14 LUFS)."""
    _run(["-i", str(audio), "-af", "loudnorm=I=-14:TP=-1.0:LRA=11",
          "-ar", "44100", "-sample_fmt", "s16", str(out)])
    return out


def make_mix(audios: list[Path], out: Path, crossfade: float) -> list[float]:
    """Crossfaded mix. Returns each track's start time (seconds) for YouTube chapters."""
    durs = [duration(a) for a in audios]
    starts, t = [], 0.0
    for i, d in enumerate(durs):
        starts.append(t)
        t += d - (crossfade if i < len(durs) - 1 else 0)
    inputs: list[str] = []
    for a in audios:
        inputs += ["-i", str(a)]
    if len(audios) == 1:
        fc = "[0:a]loudnorm=I=-14:TP=-1.0[out]"
    else:
        chain, prev = [], "[0:a]"
        for i in range(1, len(audios)):
            lbl = f"[m{i}]"
            chain.append(f"{prev}[{i}:a]acrossfade=d={crossfade}:c1=tri:c2=tri{lbl}")
            prev = lbl
        chain.append(f"{prev}loudnorm=I=-14:TP=-1.0[out]")
        fc = ";".join(chain)
    _run([*inputs, "-filter_complex", fc, "-map", "[out]", "-b:a", "192k", str(out)])
    return starts


def join(parts: list[Path], out: Path) -> Path:
    """Put finished videos (same size and settings) one after another without re-encoding."""
    names = out.with_suffix(".txt")
    names.write_text("".join(f"file '{Path(p).resolve()}'\n" for p in parts), encoding="utf-8")
    _run(["-f", "concat", "-safe", "0", "-i", str(names), "-c", "copy",
          "-movflags", "+faststart", str(out)])
    return out


def fmt_ts(sec: float) -> str:
    sec = int(sec)
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"
