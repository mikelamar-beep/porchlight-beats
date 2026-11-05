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


def render_video(image: Path, audio: Path, out: Path, title: str, artist: str) -> Path:
    """Seamless 20s slow 'breathing' zoom loop, then stream-copied for the song's full length.
    Rendering only 20s keeps even hour-long mixes fast and cheap on GitHub's runners."""
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        frames = FPS * LOOP_SECONDS
        z = f"1.0+0.05*(1-cos(2*PI*on/{frames}))/2"
        layer = _text_layer(tmp / "text.png", 1920, 1080, [
            (artist, 30, "60", "50"),
            (title, 54, "60", "-70"),
        ])
        fc = ("[0:v]crop=iw:iw*9/16,scale=3840:2160:flags=lanczos,"
              f"zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=1920x1080:fps={FPS},"
              "vignette=PI/5[bg];[bg][1:v]overlay=0:0,format=yuv420p[v]")
        loop = tmp / "loop.mp4"
        _run(["-i", str(image), "-i", str(layer), "-filter_complex", fc, "-map", "[v]",
              "-frames:v", str(frames), "-c:v", "libx264",
              "-preset", "veryfast", "-crf", "20", "-g", str(FPS * 2), str(loop)])
        # explicit -t (not -shortest): with an infinite stream-copied loop, -shortest can run forever
        length = duration(audio)
        loops = int(length // LOOP_SECONDS) + 1
        _run(["-stream_loop", str(loops), "-i", str(loop), "-i", str(audio),
              "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
              "-t", f"{length:.3f}", "-movflags", "+faststart", str(out)])
    return out


def thumbnail(image: Path, out: Path, title: str) -> Path:
    with tempfile.TemporaryDirectory() as td:
        layer = _text_layer(Path(td) / "text.png", 1280, 720, [(title, 96, "center", "-90")])
        _run(["-i", str(image), "-i", str(layer), "-filter_complex",
              "[0:v]crop=iw:iw*9/16,scale=1280:720:flags=lanczos,vignette=PI/5[bg];[bg][1:v]overlay=0:0",
              "-frames:v", "1", "-q:v", "3", str(out)])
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


def fmt_ts(sec: float) -> str:
    sec = int(sec)
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"
