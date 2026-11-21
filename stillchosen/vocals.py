"""AI singing for Still Chosen Hymns.

The hymn's real melody and its public-domain words are sung by SoulX-Singer (Apache-2.0,
github.com/Soul-AILab/SoulX-Singer), a score-conditioned singing-voice model: we hand it each note's
pitch, length and syllable, so it sings the actual tune in time with our arrangement.

Voices come from short a cappella "timbre prompts" (assets/voices/*.mp3) that Eleven Music generated
for this channel, so no real singer's voice is cloned.

Runs on CPU in GitHub Actions. SOULX_DIR must point at a SoulX-Singer checkout with
pretrained_models/SoulX-Singer/model.pt (the workflows set this up and cache it).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import numpy as np

SR_MODEL = 24000
HOP = 480
VOICE_DIR = Path(__file__).resolve().parent.parent / "assets" / "voices"
VOICES = {
    "female": {"file": "female.mp3", "octave": 0, "label": "soft female voice"},
    "male": {"file": "male.mp3", "octave": -12, "label": "warm male voice"},
}


# ---------------------------------------------------------------- lyrics -> words on notes

def _clean(s: str) -> str:
    return re.sub(r"[^A-Za-z']", "", s.replace("‑", "")).strip("'") or ""


def words_on_notes(syllables: list[str | None]) -> list[tuple[str, int]]:
    """Per note: (word, type). type 2 = a new word starts, 3 = still singing the previous word
    (later syllables of a multi-syllable word, or a held/melisma note). SoulX-Singer wants the
    whole word on every note it spans."""
    out: list[tuple[str, int]] = []
    i, n = 0, len(syllables)
    while i < n:
        s = syllables[i]
        if s is None:
            out.append((out[-1][0] if out else "", 3))
            i += 1
            continue
        parts, j = [s], i
        while parts[-1].rstrip().endswith("-") and j + 1 < n:  # gather the rest of the word
            j += 1
            if syllables[j] is not None:
                parts.append(syllables[j])
        word = _clean("".join(p.rstrip().rstrip("-") for p in parts))
        out.append((word, 2))
        for k in range(i + 1, j + 1):
            out.append((word, 3))
        i = j + 1
    return out[:n]


def _phonemes(word: str) -> str:
    if os.environ.get("STILLCHOSEN_DRY_RUN") == "1":
        return "en_" + "-".join(["AH0"] * max(1, len(re.findall(r"[aeiouy]+", word.lower()))))
    from g2p_en import G2p
    global _G2P
    try:
        g = _G2P
    except NameError:
        g = _G2P = G2p()
    ph = [p for p in g(word.lower()) if p.strip() and p not in ("'", "-")]
    return "en_" + "-".join(ph) if ph else "<SP>"


def build_segments(notes: list[dict], phrase_seconds: float = 10.0, max_seconds: float = 40.0,
                   gap: float = 0.45) -> list[dict]:
    """notes: [{t, dur, midi, word, type, phrase_end}] in seconds on the song timeline -> SoulX target
    metadata segments, split at the ends of lyric phrases (or breaths) so each stays short."""
    segs, cur = [], []
    for nt in sorted(notes, key=lambda x: x["t"]):
        if cur and nt["type"] == 2:
            span = nt["t"] + nt["dur"] - cur[0]["t"]
            prev_end = cur[-1]["t"] + cur[-1]["dur"]
            phrase = any(x.get("phrase_end") for x in cur[-2:])
            if nt["t"] - prev_end > gap or (span > phrase_seconds and phrase) or span > max_seconds:
                segs.append(cur)
                cur = []
        cur.append(nt)
    if cur:
        segs.append(cur)
    out = []
    cache: dict[str, str] = {}
    for seg in segs:
        t0 = max(0.0, seg[0]["t"] - 0.3)
        durs, texts, phs, pitches, types = [], [], [], [], []
        pos = t0
        for nt in seg:
            if 0 < nt["t"] - pos <= 0.12 and durs:  # tiny articulation gap: let the previous note ring
                durs[-1] += nt["t"] - pos
                pos = nt["t"]
            if nt["t"] - pos > 0.12:  # a real rest / breath before this note
                durs.append(nt["t"] - pos)
                texts.append("<SP>")
                phs.append("<SP>")
                pitches.append(0)
                types.append(1)
            d = max(0.06, nt["t"] + nt["dur"] - max(pos, nt["t"]))
            w = nt["word"] or "ah"
            if w not in cache:
                cache[w] = _phonemes(w)
            durs.append(d)
            texts.append(w)
            phs.append(cache[w])
            pitches.append(int(nt["midi"]))
            types.append(nt["type"] if cache[w] != "<SP>" else 1)
            pos = nt["t"] + nt["dur"]
        durs.append(0.3)
        texts.append("<SP>")
        phs.append("<SP>")
        pitches.append(0)
        types.append(1)
        out.append({"index": f"seg_{len(out)}", "language": "English",
                    "time": [int(t0 * 1000), int((t0 + sum(durs)) * 1000)],
                    "duration": " ".join(f"{d:.3f}" for d in durs), "text": " ".join(texts),
                    "phoneme": " ".join(phs), "note_pitch": " ".join(map(str, pitches)),
                    "note_type": " ".join(map(str, types))})
    return out


# ---------------------------------------------------------------- timbre prompts

def prompt_meta(wav_path: Path, max_seconds: float = 10.0) -> dict:
    """Describe a wordless 'ooh' prompt clip as notes, from its pitch track (no transcription models needed)."""
    import librosa

    y, _ = librosa.load(str(wav_path), sr=SR_MODEL, mono=True, duration=max_seconds)
    f0, voiced, _ = librosa.pyin(y, fmin=70, fmax=1000, sr=SR_MODEL, frame_length=1920, hop_length=HOP)
    f0 = np.where(voiced, f0, 0.0)
    f0 = np.nan_to_num(f0)
    fps = SR_MODEL / HOP
    notes, cur = [], None  # [start_frame, end_frame, midi]
    for i, hz in enumerate(f0):
        m = librosa.hz_to_midi(hz) if hz > 0 else None
        if m is None:
            if cur:
                notes.append(cur)
                cur = None
            continue
        if cur and abs(m - cur[2]) < 0.8:
            cur[1] = i + 1
        else:
            if cur:
                notes.append(cur)
            cur = [i, i + 1, m]
    if cur:
        notes.append(cur)
    notes = [n for n in notes if n[1] - n[0] >= 4]
    durs, texts, phs, pitches, types = [], [], [], [], []
    pos = 0
    for a, b, m in notes:
        if a > pos:
            durs.append((a - pos) / fps)
            texts.append("<SP>")
            phs.append("<SP>")
            pitches.append(0)
            types.append(1)
        durs.append((b - a) / fps)
        texts.append("Ooh")
        phs.append("en_UW1")
        pitches.append(int(round(float(np.median(librosa.hz_to_midi(f0[a:b]))))))
        types.append(2)
        pos = b
    if pos < len(f0):
        durs.append((len(f0) - pos) / fps)
        texts.append("<SP>")
        phs.append("<SP>")
        pitches.append(0)
        types.append(1)
    return {"index": "prompt", "language": "English", "time": [0, int(len(y) / SR_MODEL * 1000)],
            "duration": " ".join(f"{d:.3f}" for d in durs), "text": " ".join(texts),
            "phoneme": " ".join(phs), "note_pitch": " ".join(map(str, pitches)),
            "note_type": " ".join(map(str, types)), "f0": " ".join(f"{x:.1f}" for x in f0)}


# ---------------------------------------------------------------- model

_MODEL = None


def _soulx():
    global _MODEL
    root = Path(os.environ.get("SOULX_DIR", "SoulX-Singer")).resolve()
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    if _MODEL is None:
        import torch
        from cli.inference import build_model
        from soulxsinger.utils.data_processor import DataProcessor
        from soulxsinger.utils.file_utils import load_config

        torch.set_num_threads(max(1, os.cpu_count() or 1))
        cfg = load_config(str(root / "soulxsinger/config/soulxsinger.yaml"))
        model = build_model(str(root / "pretrained_models/SoulX-Singer/model.pt"), cfg, device="cpu")
        dp = DataProcessor(hop_size=cfg.audio.hop_size, sample_rate=cfg.audio.sample_rate,
                           phoneset_path=str(root / "soulxsinger/utils/phoneme/phone_set.json"), device="cpu")
        _MODEL = (model, dp, cfg)
    return _MODEL


def _prompt_files(voice: str) -> tuple[Path, Path]:
    mp3 = VOICE_DIR / VOICES[voice]["file"]
    wav = mp3.with_suffix(".wav")
    meta = mp3.with_suffix(".json")
    if not wav.exists():
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(mp3), "-ac", "1", "-ar", str(SR_MODEL),
                        "-t", "10", str(wav)], check=True)
    if not meta.exists():
        meta.write_text(json.dumps([prompt_meta(wav)]))
    return wav, meta


def _fake_sing(notes: list[dict], length: float) -> np.ndarray:
    """Dry runs: a soft sung-ish tone on each note so the mix can be checked without the model."""
    out = np.zeros(int(length * SR_MODEL) + SR_MODEL, dtype=np.float32)
    build_segments(notes)  # exercise the metadata builder
    for nt in notes:
        n = int(nt["dur"] * SR_MODEL)
        t = np.arange(n) / SR_MODEL
        f = 440 * 2 ** ((nt["midi"] - 69) / 12) * (1 + 0.004 * np.sin(2 * np.pi * 5.5 * t))
        y = (np.sin(2 * np.pi * np.cumsum(f) / SR_MODEL) + 0.3 * np.sin(4 * np.pi * np.cumsum(f) / SR_MODEL))
        y *= np.minimum(1, t / 0.05) * np.minimum(1, (n / SR_MODEL - t) / 0.05) * 0.3
        i = int(nt["t"] * SR_MODEL)
        out[i:i + n] += y[: max(0, len(out) - i)].astype(np.float32)
    return out


def sing(notes: list[dict], voice: str, length: float, steps: int | None = None) -> np.ndarray:
    """Returns mono float audio at 24 kHz, `length` seconds long, with the notes sung in place."""
    if os.environ.get("STILLCHOSEN_DRY_RUN") == "1":
        return _fake_sing(notes, length)
    import torch

    model, dp, cfg = _soulx()
    wav, meta = _prompt_files(voice)
    prompt = dp.process(json.loads(meta.read_text())[0], str(wav))
    out = np.zeros(int(length * SR_MODEL) + SR_MODEL, dtype=np.float32)
    for seg in build_segments(notes):
        target = dp.process(seg, None)
        with torch.no_grad():
            audio = model.infer({"prompt": prompt, "target": target}, auto_shift=False, pitch_shift=0,
                                n_steps=steps or cfg.infer.n_steps, cfg=cfg.infer.cfg, control="score")
        audio = audio.squeeze().cpu().numpy().astype(np.float32)
        i = int(seg["time"][0] / 1000 * SR_MODEL)
        n = min(len(audio), len(out) - i)
        if n > 0:
            fade = min(n, int(0.03 * SR_MODEL))
            audio[:fade] *= np.linspace(0, 1, fade)
            audio[n - fade:n] *= np.linspace(1, 0, fade)
            out[i:i + n] += audio[:n]
    return out


def to_mix_rate(y: np.ndarray, sr_out: int = 44100) -> np.ndarray:
    import librosa
    return librosa.resample(y.astype(np.float32), orig_sr=SR_MODEL, target_sr=sr_out).astype(float)


def available() -> bool:
    root = Path(os.environ.get("SOULX_DIR", "SoulX-Singer"))
    return (root / "pretrained_models/SoulX-Singer/model.pt").exists() and all(
        (VOICE_DIR / v["file"]).exists() for v in VOICES.values())
