"""Still Chosen Hymns: public-domain hymn melodies arranged as lofi.

How a track is made:
  1. ElevenLabs makes an original lofi *drum* groove (no chords, no melody, no song titles in the prompt).
  2. We find its beat grid, then play the real hymn (melody + its public-domain 4-part harmony)
     on our own Rhodes / bell / guitar / bass synths, locked to those beats.
  3. A lofi mix bus glues it together.

So the melody listeners hear is the actual hymn tune, and every arrangement is new.
"""
from __future__ import annotations

import datetime as dt
import json
import random
import subprocess
from pathlib import Path

import numpy as np

from . import synth

DATA = Path(__file__).resolve().parent / "data" / "hymns.json"


# ---------------------------------------------------------------- catalog

def catalog() -> list[dict]:
    return json.loads(DATA.read_text(encoding="utf-8"))["hymns"]


def in_season(h: dict, day: dt.date) -> bool:
    s = h.get("season")
    if s == "christmas":
        return (day.month == 11 and day.day >= 20) or day.month == 12 or (day.month == 1 and day.day <= 6)
    if s == "thanksgiving":
        return day.month == 11 and day.day <= 28
    return True


def pick(state: dict, day: dt.date, rng: random.Random | None = None) -> dict:
    """Rotate through the catalog: no repeats until most hymns have played, seasonal hymns in season,
    and in December roughly every other day is a carol."""
    rng = rng or random.Random(day.toordinal())
    hymns = catalog()
    used = [t.get("hymn_id") for t in state["tracks"] if t.get("hymn_id") and t["status"] != "replaced"]
    pool = [h for h in hymns if in_season(h, day)]
    seasonal = [h for h in pool if h.get("season")]
    if seasonal and (day.month == 12 or (day.month == 11 and day.day >= 20)) and (day.toordinal() % 2 == 0 or (day.month == 12 and 23 <= day.day <= 25)):
        pool = seasonal
    recent = set(used[-max(1, len(pool) - 3):])
    fresh = [h for h in pool if h["id"] not in recent] or pool
    never = [h for h in fresh if h["id"] not in used]
    # the catalog is ordered roughly by how often people search for each hymn: favor the top of the list
    # (a little randomness so the order isn't rigid)
    choices = (never or fresh)[:3]
    return rng.choice(choices)


def by_id(hid: str) -> dict:
    return next(h for h in catalog() if h["id"] == hid)


# ---------------------------------------------------------------- meter mapping

def _mapper(h: dict):
    """Maps hymn time (quarter notes) onto a 4/4 lofi grid (beats). 3/4 hymns stretch beat one
    to two beats (the usual way hymns are re-felt in 4); compound meters fold into straight beats."""
    bar, pickup, meter = h["bar"], h["pickup"], h["meter"]
    if meter == "3/4":
        tbar = 4.0

        def g(p):
            return 2 * p if p < 1 else p + 1
    elif meter in ("6/8", "6/4"):
        tbar = 4.0

        def g(p):
            return p * 4.0 / bar
    else:  # 4/4, 2/2, 2/4
        tbar = float(bar)

        def g(p):
            return p

    def f(t: float) -> float:
        rel = t - pickup
        idx = np.floor(rel / bar + 1e-9)
        pos = rel - idx * bar
        return idx * tbar + g(pos)

    return f, tbar, f(0.0)  # f(0) is negative when there is a pickup


def _merge_repeats(notes: list[tuple[float, float, int]], max_len: float = 8.0) -> list[tuple[float, float, int]]:
    """Inner voices: tie repeated same-pitch notes into one held note (lofi comping, not church block chords)."""
    out: list[list[float]] = []
    for s, d, p in sorted(notes):
        if out and out[-1][2] == p and abs(out[-1][0] + out[-1][1] - s) < 1e-6 and out[-1][1] + d <= max_len:
            out[-1][1] += d
        else:
            out.append([s, d, p])
    return [(a, b, int(c)) for a, b, c in out]


def register_shift(h: dict) -> int:
    """Octave shift that keeps the melody in a sweet Rhodes register."""
    lo, hi = h["range"]
    shift = 0
    while hi + shift > 81:
        shift -= 12
    while lo + shift < 57:
        shift += 12
    return shift


def arrange(h: dict, passes: int, seed: int, sung: set[int] | None = None) -> tuple[list[dict], float, float]:
    """Returns (events in beats, total beats, beats per pass). Pass plan:
    1 Rhodes melody · 2 Rhodes + bell an octave up · 3 guitar breakdown · 4+ Rhodes again (last one sparse).
    Passes in `sung` keep the keys soft under the singer (no bell, no guitar lead)."""
    sung = sung or set()
    rng = random.Random(seed)
    f, tbar, pick_beats = _mapper(h)
    pick_beats = -pick_beats  # pickup length in target beats
    end = f(h["length"])
    pass_len = np.ceil((end + 1e-6) / tbar) * tbar + tbar  # finish the bar, then one bar to breathe
    intro = 2 * tbar
    v = h["voices"]

    def mapped(notes):
        res = []
        for s, d, p in notes:
            a, b = f(s), f(s + d)
            if b - a > 0.05:
                res.append((a, b - a, p))
        return res

    sop = mapped(v["soprano"])
    inner = _merge_repeats(mapped(v["alto"])) + _merge_repeats(mapped(v["tenor"]))
    bas = _merge_repeats(mapped(v["bass"]))

    shift = register_shift(h)

    def swing(b):  # lofi swing on off-beat eighths
        frac = b - np.floor(b)
        return b + 0.07 if abs(frac - 0.5) < 1e-6 else b

    ev = []

    def add(t, d, m, inst, vel, pan=0.0, gain=1.0, jitter=0.012):
        ev.append({"b": swing(t) + rng.uniform(-jitter, jitter), "db": d, "midi": m, "inst": inst,
                   "vel": max(0.1, min(1.0, vel + rng.uniform(-0.06, 0.06))), "pan": pan, "gain": gain})

    # intro: the hymn's final chord, softly, so the key is set before the melody enters
    last_t = max(s for s, _, _ in sop)
    final_chord = [p for s, d, p in inner + bas if s <= last_t < s + d] or [sop[-1][2] - 12]
    for p in final_chord:
        add(0, intro - 0.25, p + shift, "rhodes", 0.35, pan=-0.2, gain=0.7)

    for k in range(passes):
        base = intro + k * pass_len
        last = k == passes - 1
        breakdown = passes >= 3 and k == passes // 2 and not last and k not in sung
        for s, d, p in sop:
            if k in sung:
                add(base + s, d, p + shift, "rhodes", 0.45, pan=0.1, gain=0.45)
            elif breakdown:
                add(base + s, d, p + shift, "pluck", 0.8, pan=0.15, gain=1.1)
            else:
                add(base + s, d, p + shift, "rhodes", 0.8 if not last else 0.66, pan=0.1, gain=1.25)
                if k % 4 == 1:
                    add(base + s, d, p + shift + 12, "bell", 0.35, pan=0.35, gain=0.35)
        for s, d, p in inner:
            add(base + s, d, p + shift, "rhodes", 0.4 if not breakdown else 0.34, pan=-0.25, gain=0.5)
        for s, d, p in bas:
            bp = p + shift
            while bp > 52:
                bp -= 12
            while bp < 33:
                bp += 12
            add(base + s, d, bp, "bass", 0.7, gain=0.9, jitter=0.006)
    total = intro + passes * pass_len + tbar  # final ring-out bar
    return ev, total, pass_len


# ---------------------------------------------------------------- drum bed analysis

def beat_grid(drums: np.ndarray, bpm_hint: float) -> tuple[np.ndarray, np.ndarray]:
    """Percussive-only drums (strips any stray chords) and beat times in seconds."""
    import librosa

    y = drums.astype(np.float32)
    perc = librosa.effects.percussive(y, margin=2.0)
    tempo, beats = librosa.beat.beat_track(y=perc, sr=synth.SR, start_bpm=bpm_hint, units="time", tightness=400)
    beats = np.asarray(beats, dtype=float)
    t = float(np.atleast_1d(tempo)[0]) if np.size(tempo) else bpm_hint
    if len(beats) < 16 or not (50 <= t <= 140):
        period = 60.0 / bpm_hint
        beats = np.arange(0, len(y) / synth.SR, period)
    # half/double-time guard: keep the grid near the requested tempo
    period = np.median(np.diff(beats))
    if period < 0.75 * 60.0 / bpm_hint:
        beats = beats[::2]
    elif period > 1.5 * 60.0 / bpm_hint:
        beats = np.sort(np.concatenate([beats, beats[:-1] + np.diff(beats) / 2]))
    # downbeat phase: kicks usually land on beats 1 and 3, so pick the phase with more low end
    low = librosa.feature.rms(y=librosa.effects.preemphasis(perc, coef=-0.97), frame_length=2048, hop_length=512)[0]
    frames = librosa.time_to_frames(beats, sr=synth.SR, hop_length=512)
    frames = np.clip(frames, 0, len(low) - 1)
    even, odd = low[frames[0::2]].mean(), low[frames[1::2]].mean()
    if odd > even * 1.05:
        beats = beats[1:]
    return perc, beats


def beats_to_seconds(beats: np.ndarray):
    idx = np.arange(len(beats))
    period = float(np.median(np.diff(beats)))

    def conv(b):
        b = np.asarray(b, dtype=float)
        inside = np.interp(b, idx, beats)
        after = beats[-1] + (b - idx[-1]) * period
        before = beats[0] + b * period
        return np.where(b > idx[-1], after, np.where(b < 0, before, inside))

    return conv, period


def load_audio(path: Path) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(path), "-f", "f32le", "-ac", "1",
                          "-ar", str(synth.SR), "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.float32).astype(float)


def write_audio(L: np.ndarray, R: np.ndarray, out: Path) -> Path:
    st = np.stack([L, R], axis=1)
    st /= max(1e-9, np.max(np.abs(st))) / 0.89
    pcm = (st * 32767).astype("<i2").tobytes()
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "s16le", "-ar", str(synth.SR), "-ac", "2",
                    "-i", "-", "-b:a", "192k", str(out)], input=pcm, check=True)
    return out


def plan_vocals(h: dict, passes: int, mode: str) -> dict[int, list[tuple[str, str, int]]]:
    """Which passes get sung, by whom, and which verse. mode: none | solo | duet | choir | mix.
    'mix' (the default): verse 1 soft female, verse 2 warm male, a final choir verse on longer tracks.
    Pass 0 stays instrumental so the tune is heard first."""
    verses = len(h.get("sung") or [])
    if mode == "none" or verses == 0 or passes < 2:
        return {}
    plan: dict[int, list[tuple[str, str, int]]] = {}
    slots = [k for k in range(1, passes) if not (passes >= 4 and k == passes // 2)]  # keep the breakdown
    if mode == "choir":
        return {slots[0]: [("soprano", "female", 0), ("alto", "female", 0), ("tenor", "male", 0), ("bass", "male", 0)]}
    order = {"mix": [("female", 0), ("male", 1)], "duet": [("female", 0), ("male", 1)],
             "male": [("male", 0)]}.get(mode, [("female", 0)])
    for slot, (voice, v) in zip(slots, order):
        plan[slot] = [("soprano", voice, min(v, verses - 1))]
    if mode == "mix" and len(slots) >= 3 and verses >= 3:
        plan[slots[-1]] = [("soprano", "female", 2), ("alto", "female", 2), ("tenor", "male", 2), ("bass", "male", 2)]
    return plan


def _sung_notes(h: dict, part: str, verse: int, base: float, conv, transpose: int) -> list[dict]:
    """The notes of one SATB part for one pass, with the words from the soprano line, in seconds."""
    from . import vocals

    f, _, _ = _mapper(h)
    sop = h["voices"]["soprano"]
    words = vocals.words_on_notes(h["sung"][verse])
    ends = [bool(x and x.rstrip().endswith((",", ";", ".", "!", "?", ":"))) for x in h["sung"][verse]]
    onset = {round(o, 3): i for i, (o, _, _) in enumerate(sop)}
    notes = []
    last_word = ""
    for o, d, p in h["voices"][part]:
        if part == "soprano":
            i = next((j for j, (oo, _, _) in enumerate(sop) if abs(oo - o) < 1e-3), None)
        else:
            i = onset.get(round(o, 3))
        if i is not None and i < len(words):
            word, typ = words[i]
        else:  # inner voice moves while the melody holds: keep singing the current word
            word, typ = last_word, 3
        if not word:
            continue
        last_word = word
        a, b = f(o), f(o + d)
        t0, t1 = float(conv(base + a)), float(conv(base + b))
        notes.append({"t": t0, "dur": max(0.08, t1 - t0 - 0.03), "midi": p + transpose, "word": word, "type": typ,
                      "phrase_end": bool(i is not None and i < len(ends) and ends[i])})
    return notes


def render_track(h: dict, drums_path: Path, bpm_hint: float, out: Path, seed: int,
                 drum_level: float = 0.55, vocal_mode: str = "none") -> dict:
    """Builds the finished song from the drum bed. Returns facts for the Slack/YouTube copy."""
    drums = load_audio(drums_path)
    perc, beats = beat_grid(drums, bpm_hint)
    conv0, period = beats_to_seconds(beats)
    _, tbar0, _ = _mapper(h)
    # if the groove has a quiet lead-in, start the keys right away (whole bars before the first
    # detected beat, extrapolated at the same tempo) so the drums "enter" under the music
    lead = np.floor(beats[0] / (period * tbar0)) * tbar0

    def conv(b):
        return conv0(np.asarray(b, dtype=float) - lead)

    avail_beats = (len(drums) / synth.SR) / period
    # as many full passes as the drum bed allows (at least 2)
    _, _, pass_len = arrange(h, 1, seed)
    f, tbar, f0 = _mapper(h)
    fixed = 2 * tbar + tbar + 2
    passes = int(max(2, min(8, (avail_beats - fixed) // pass_len)))
    plan = plan_vocals(h, passes, vocal_mode)
    ev, total_beats, _ = arrange(h, passes, seed, sung=set(plan))
    events = []
    for e in ev:
        t0 = float(conv(e["b"]))
        t1 = float(conv(e["b"] + e["db"]))
        events.append({"t": max(0.0, t0), "dur": max(0.08, t1 - t0 - 0.02), "midi": e["midi"],
                       "inst": e["inst"], "vel": e["vel"], "pan": e["pan"], "gain": e["gain"]})
    length = float(conv(total_beats)) + 1.5
    L, R = synth.render(events, length, seed)
    L, R = synth.lofi_bus(L, R, seed)
    n = min(len(L), int(length * synth.SR))
    L, R = L[:n], R[:n]
    d = np.zeros(n)
    m = min(n, len(perc))
    d[:m] = perc[:m]
    # drums fade out under the final chord
    fade_start = float(conv(total_beats - tbar - 1))
    i0 = int(fade_start * synth.SR)
    if i0 < n:
        d[i0:] *= np.linspace(1, 0, n - i0) ** 2
    sung_by = []
    if plan:
        from . import vocals
        vL, vR = np.zeros(n), np.zeros(n)
        shift = register_shift(h)
        pans = {"soprano": 0.0, "alto": -0.35, "tenor": 0.35, "bass": 0.0}
        for k, parts in sorted(plan.items()):
            base = 2 * tbar + k * pass_len
            choir = len(parts) > 1
            for part, voice, verse in parts:
                tr = shift + (vocals.VOICES[voice]["octave"] if part == "soprano" else 0)
                if part in ("tenor", "bass"):
                    tr = shift  # written at sounding pitch; keep with the arrangement
                notes = _sung_notes(h, part, verse, base, conv, tr)
                y = vocals.to_mix_rate(vocals.sing(notes, voice, length), synth.SR)[:n]
                y = np.pad(y, (0, n - len(y)))
                g = (0.55 if part == "soprano" else 0.4) if choir else 1.0
                pan = pans[part] if choir else 0.0
                vL += y * g * np.sqrt((1 - pan) / 2)
                vR += y * g * np.sqrt((1 + pan) / 2)
            sung_by.append({"pass": k, "verse": parts[0][2] + 1,
                            "voice": "choir" if choir else parts[0][1]})
        vL, vR = synth.vocal_bus(vL, vR, seed)
        music_rms = np.sqrt(np.mean(L ** 2 + R ** 2)) + 1e-9
        active = (np.abs(vL) + np.abs(vR)) > 1e-4
        voc_rms = np.sqrt(np.mean(vL[active] ** 2 + vR[active] ** 2)) if np.any(active) else 1.0
        scale = 1.15 * music_rms / (voc_rms + 1e-9)
        L = L + vL * scale
        R = R + vR * scale
    music_peak = max(np.max(np.abs(L)), np.max(np.abs(R)), 1e-9)
    drum_peak = max(np.max(np.abs(d)), 1e-9)
    d *= drum_level * music_peak / drum_peak
    # gentle sidechain-ish pump: music dips a touch on each beat
    t = np.arange(n) / synth.SR
    phase = (t - beats[0]) / period  # beat-synced pump
    pump = 1 - 0.06 * np.exp(-((phase - np.floor(phase)) * period) / 0.12)
    L = L * pump + d
    R = R * pump + d
    # 1.5 s fade at the very end
    tail = int(1.5 * synth.SR)
    L[-tail:] *= np.linspace(1, 0, tail)
    R[-tail:] *= np.linspace(1, 0, tail)
    write_audio(L, R, out)
    return {"passes": passes, "bpm": round(60.0 / period, 1), "seconds": round(n / synth.SR, 1),
            "melody_start": round(float(conv(2 * tbar + f0)), 2), "sung": sung_by,
            "pass_starts": [round(float(conv(2 * tbar + k * pass_len + f0)), 2) for k in range(passes)]}
