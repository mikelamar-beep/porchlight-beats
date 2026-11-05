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


def _text_filters(tmp: Path, lines: list[tuple[str, int, str, str]]) -> str:
    """lines: (text, fontsize, x_expr, y_expr). Uses textfile= so titles never need escaping."""
    font = _font()
    if not font:
        return ""
    parts = []
    for i, (text, size, x, y) in enumerate(lines):
        tf = tmp / f"t{i}.txt"
        tf.write_text(text, encoding="utf-8")
        parts.append(f"drawtext=fontfile='{font}':textfile='{tf}':fontsize={size}:fontcolor=white@0.92:"
                     f"shadowcolor=black@0.6:shadowx=2:shadowy=2:x={x}:y={y}")
    return "," + ",".join(parts)


def render_video(image: Path, audio: Path, out: Path, title: str, artist: str) -> Path:
    """Seamless 20s slow 'breathing' zoom loop, then stream-copied for the song's full length.
    Rendering only 20s keeps even hour-long mixes fast and cheap on GitHub's runners."""
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        frames = FPS * LOOP_SECONDS
        z = f"1.0+0.05*(1-cos(2*PI*on/{frames}))/2"
        text = _text_filters(tmp, [
            (artist, 30, "60", "50"),
            (title, 54, "60", "h-120"),
        ])
        vf = ("crop=iw:iw*9/16,scale=3840:2160:flags=lanczos,"
              f"zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=1920x1080:fps={FPS},"
              "vignette=PI/5" + text + ",format=yuv420p")
        loop = tmp / "loop.mp4"
        _run(["-i", str(image), "-vf", vf, "-frames:v", str(frames), "-c:v", "libx264",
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
        text = _text_filters(Path(td), [(title, 96, "(w-text_w)/2", "h-190")])
        _run(["-i", str(image), "-vf", "crop=iw:iw*9/16,scale=1280:720:flags=lanczos,vignette=PI/5" + text,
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
