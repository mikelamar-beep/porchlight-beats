"""Song generation via the official ElevenLabs Eleven Music API."""
from __future__ import annotations

import subprocess
from pathlib import Path

from .config import dry_run, env
from .http import APIError, request

URL = "https://api.elevenlabs.io/v1/music"


def build_prompt(cfg: dict, concept: dict, vocal: bool) -> str:
    base = " ".join(cfg["music"]["base_style"].split())
    p = f"{base}. {concept['music_prompt']}"
    if vocal and concept.get("lyrics"):
        p += (" Soft, breathy, intimate vocals sitting low in the mix, lofi bedroom-pop feel. "
              f"Lyrics:\n{concept['lyrics']}")
    else:
        p += " Instrumental only, no vocals."
    return p[:4000]


def generate(cfg: dict, concept: dict, seconds: int, vocal: bool, out: Path) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    if dry_run():
        return _fake(seconds, out)
    body = {
        "prompt": build_prompt(cfg, concept, vocal),
        "music_length_ms": int(seconds * 1000),
        "model_id": cfg["music"]["model_id"],
        "force_instrumental": not vocal,
    }
    headers = {"xi-api-key": env("ELEVENLABS_API_KEY"), "Content-Type": "application/json"}
    params = {"output_format": cfg["music"].get("output_format", "mp3_44100_192")}
    try:
        r = request("POST", URL, params=params, headers=headers, json=body, timeout=600, attempts=3)
    except APIError as e:
        if e.status in (400, 403, 422):
            # Most likely the plan doesn't allow that output format or model; fall back to defaults.
            print(f"[music] retrying with default format/model after: {e}")
            body["model_id"] = "music_v2"
            r = request("POST", URL, headers=headers, json=body, timeout=600, attempts=2)
        else:
            raise
    if not r.content or len(r.content) < 10_000:
        raise RuntimeError("ElevenLabs returned an empty/too-small audio file")
    out.write_bytes(r.content)
    return out


def drum_prompt(cfg: dict, bpm: int, flavor: str) -> str:
    base = " ".join(cfg["music"]["drum_style"].split()).format(bpm=bpm)
    return f"{base} {flavor}".strip()[:4000]


def generate_drums(cfg: dict, bpm: int, flavor: str, seconds: int, out: Path) -> Path:
    """Porchlight Hymns: an original lofi drum groove only. The hymn itself is played by our own synths
    (see hymn.py), so no song titles, lyrics or melodies are ever sent to ElevenLabs."""
    out.parent.mkdir(parents=True, exist_ok=True)
    if dry_run():
        return _fake_drums(bpm, seconds, out)
    body = {"prompt": drum_prompt(cfg, bpm, flavor), "music_length_ms": int(seconds * 1000),
            "model_id": cfg["music"]["model_id"], "force_instrumental": True}
    headers = {"xi-api-key": env("ELEVENLABS_API_KEY"), "Content-Type": "application/json"}
    params = {"output_format": cfg["music"].get("output_format", "mp3_44100_192")}
    try:
        r = request("POST", URL, params=params, headers=headers, json=body, timeout=600, attempts=3)
    except APIError as e:
        if e.status in (400, 403, 422):
            print(f"[music] retrying drums with default format/model after: {e}")
            body["model_id"] = "music_v2"
            r = request("POST", URL, headers=headers, json=body, timeout=600, attempts=2)
        else:
            raise
    if not r.content or len(r.content) < 10_000:
        raise RuntimeError("ElevenLabs returned an empty/too-small audio file")
    out.write_bytes(r.content)
    return out


def _fake_drums(bpm: int, seconds: int, out: Path) -> Path:
    import numpy as np

    from . import synth
    d = synth.drum_kit(bpm, seconds, seed=bpm)
    st = np.stack([d, d], 1)
    st /= max(1e-9, float(np.abs(st).max()))
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "s16le", "-ar", str(synth.SR), "-ac", "2",
                    "-i", "-", "-b:a", "192k", str(out)], input=(st * 30000).astype("<i2").tobytes(), check=True)
    return out


def _fake(seconds: int, out: Path) -> Path:
    """Dry run: synthesize a soft chord + noise bed so the rest of the pipeline runs for real."""
    subprocess.run([
        "ffmpeg", "-y", "-loglevel", "error",
        "-f", "lavfi", "-i", f"sine=frequency=220:duration={seconds}",
        "-f", "lavfi", "-i", f"sine=frequency=277:duration={seconds}",
        "-f", "lavfi", "-i", f"anoisesrc=color=pink:amplitude=0.05:duration={seconds}",
        "-filter_complex", "[0][1][2]amix=inputs=3,tremolo=f=1.2:d=0.4,volume=0.6",
        "-b:a", "192k", str(out)], check=True)
    return out


def compose_song(cfg: dict, chunks: list[dict], out: Path, fallback_prompt: str) -> Path:
    """Porchlight Worship: a full produced song from a section-by-section composition plan, so the
    vocals sing exactly the written lyrics. If the plan is rejected, falls back to a single prompt."""
    from .songs import plan_for_api

    out.parent.mkdir(parents=True, exist_ok=True)
    seconds = sum(c["duration_ms"] for c in chunks) / 1000
    if dry_run():
        return _fake(int(seconds), out)
    headers = {"xi-api-key": env("ELEVENLABS_API_KEY"), "Content-Type": "application/json"}
    params = {"output_format": cfg["music"].get("song_output_format", "mp3_48000_192")}
    model = cfg["music"].get("song_model_id", "music_v2_5")
    body = {"composition_plan": plan_for_api(chunks), "model_id": model}
    try:
        r = request("POST", URL, params=params, headers=headers, json=body, timeout=900, attempts=2)
    except APIError as e:
        print(f"[music] composition plan rejected ({e}); retrying as a single prompt")
        body = {"prompt": fallback_prompt[:4000], "music_length_ms": int(seconds * 1000), "model_id": model}
        try:
            r = request("POST", URL, params=params, headers=headers, json=body, timeout=900, attempts=2)
        except APIError as e2:
            if e2.status in (400, 403, 422):
                r = request("POST", URL, headers=headers, json=body, timeout=900, attempts=2)
            else:
                raise
    if not r.content or len(r.content) < 10_000:
        raise RuntimeError("ElevenLabs returned an empty/too-small audio file")
    out.write_bytes(r.content)
    return out
