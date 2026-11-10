"""Small numpy synthesizer for the hymn arrangements: FM electric piano, bell, plucked guitar,
round bass, a fallback drum kit, and a lofi mix bus (tape wobble, warmth, soft reverb).

Everything renders offline at 44.1 kHz with vectorized numpy/scipy, so a 4-minute track
takes seconds on a GitHub runner.
"""
from __future__ import annotations

import numpy as np
from scipy import signal

SR = 44100


def mtof(m: float) -> float:
    return 440.0 * 2 ** ((m - 69) / 12)


def _env(n: int, attack: float, decay: float, release_at: int, release: float) -> np.ndarray:
    t = np.arange(n) / SR
    e = np.minimum(1.0, t / max(attack, 1e-4)) * np.exp(-t / decay)
    if release_at < n:
        r = np.arange(n - release_at) / SR
        e[release_at:] *= np.exp(-r / release)
    return e


def rhodes(freq: float, dur: float, vel: float) -> np.ndarray:
    """Two-operator FM electric piano (the classic DX-style 'tine' sound)."""
    tail = 0.45
    n = int((dur + tail) * SR)
    t = np.arange(n) / SR
    decay = 1.6 * (220 / freq) ** 0.35
    amp = _env(n, 0.004, decay, int(dur * SR), 0.12)
    idx = (0.6 + 1.9 * vel) * np.exp(-t / 0.35) + 0.25
    mod = np.sin(2 * np.pi * freq * t)
    body = np.sin(2 * np.pi * freq * t + idx * mod)
    tine = 0.18 * vel * np.sin(2 * np.pi * freq * 13.97 * t) * np.exp(-t / 0.03)
    return (body + tine) * amp * (0.35 + 0.65 * vel)


def bell(freq: float, dur: float, vel: float) -> np.ndarray:
    n = int((dur + 1.2) * SR)
    t = np.arange(n) / SR
    amp = _env(n, 0.002, 1.1, int((dur + 0.4) * SR), 0.4)
    idx = 1.6 * vel * np.exp(-t / 0.5)
    return np.sin(2 * np.pi * freq * t + idx * np.sin(2 * np.pi * freq * 3.5 * t)) * amp * vel


def pluck(freq: float, dur: float, vel: float, rng: np.random.Generator) -> np.ndarray:
    """Karplus-Strong nylon-ish guitar, run through scipy's IIR filter for speed."""
    n = int((dur + 0.8) * SR)
    delay = max(2, int(round(SR / freq)))
    burst = np.zeros(n)
    exc = rng.uniform(-1, 1, delay)
    exc = signal.lfilter([0.5, 0.5], [1], exc)  # soften the attack
    burst[:delay] = exc
    g = 0.996 ** (220 / freq) ** 0.2
    a = np.zeros(delay + 2)
    a[0] = 1
    a[delay] -= g / 2
    a[delay + 1] -= g / 2
    y = signal.lfilter([1], a, burst)
    y *= _env(n, 0.001, 9.0, int(dur * SR), 0.15)
    return y * vel * 0.9


def bass(freq: float, dur: float, vel: float) -> np.ndarray:
    n = int((dur + 0.25) * SR)
    t = np.arange(n) / SR
    amp = _env(n, 0.008, 2.2, int(dur * SR), 0.08)
    y = np.sin(2 * np.pi * freq * t) + 0.22 * np.sin(4 * np.pi * freq * t) + 0.06 * np.sin(6 * np.pi * freq * t)
    return y * amp * vel


VOICES = {"rhodes": rhodes, "bell": bell, "bass": bass}


def render(events: list[dict], length: float, seed: int = 0) -> tuple[np.ndarray, np.ndarray]:
    """events: {t (sec), dur (sec), midi, inst, vel, pan(-1..1)} -> stereo float arrays (L, R)."""
    rng = np.random.default_rng(seed)
    n = int(length * SR) + SR * 2
    L = np.zeros(n)
    R = np.zeros(n)
    for e in events:
        f = mtof(e["midi"])
        if e["inst"] == "pluck":
            y = pluck(f, e["dur"], e["vel"], rng)
        else:
            y = VOICES[e["inst"]](f, e["dur"], e["vel"])
        i = max(0, int(e["t"] * SR))
        if i >= n:
            continue
        y = y[: n - i]
        pan = e.get("pan", 0.0)
        L[i:i + len(y)] += y * np.sqrt((1 - pan) / 2) * e.get("gain", 1.0)
        R[i:i + len(y)] += y * np.sqrt((1 + pan) / 2) * e.get("gain", 1.0)
    return L, R


def lofi_bus(L: np.ndarray, R: np.ndarray, seed: int = 0, cutoff: float = 6000.0) -> tuple[np.ndarray, np.ndarray]:
    """Warm, slightly wobbly 'cassette' color plus a soft room reverb. No crackle or hiss."""
    rng = np.random.default_rng(seed)
    n = len(L)
    t = np.arange(n) / SR
    wobble = 0.0014 * np.sin(2 * np.pi * 0.33 * t) + 0.0004 * np.sin(2 * np.pi * 5.1 * t + 1.3)
    src = t - (0.003 + wobble)
    L = np.interp(src, t, L)
    R = np.interp(src, t, R)
    b, a = signal.butter(2, cutoff / (SR / 2), "low")
    hb, ha = signal.butter(1, 70 / (SR / 2), "high")
    out = []
    for ch in (L, R):
        ch = signal.lfilter(hb, ha, signal.lfilter(b, a, ch))
        ch = np.tanh(ch * 1.4) / 1.4
        out.append(ch)
    L, R = out
    # soft room: decaying filtered noise impulse, different per channel for width
    ir_n = int(1.8 * SR)
    ir_t = np.arange(ir_n) / SR
    revs = []
    for ch in (L, R):
        ir = rng.standard_normal(ir_n) * np.exp(-ir_t / 0.45)
        ir = signal.lfilter(*signal.butter(1, 3500 / (SR / 2), "low"), ir)
        ir /= np.sqrt(np.sum(ir ** 2))
        revs.append(signal.fftconvolve(ch, ir)[:n])
    return L + 0.28 * revs[0], R + 0.28 * revs[1]


# ---------------------------------------------------------------- fallback drums

def drum_kit(bpm: float, seconds: float, seed: int = 0, swing: float = 0.58) -> np.ndarray:
    """Simple boom-bap loop. Used in dry runs and if the drum generation ever fails."""
    rng = np.random.default_rng(seed)
    n = int(seconds * SR)
    out = np.zeros(n)
    beat = 60.0 / bpm

    def kick():
        m = int(0.35 * SR)
        t = np.arange(m) / SR
        f = 48 + 70 * np.exp(-t / 0.04)
        return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.18)

    def snare():
        m = int(0.25 * SR)
        t = np.arange(m) / SR
        noise = signal.lfilter(*signal.butter(2, [1200 / (SR / 2), 7000 / (SR / 2)], "band"),
                               rng.standard_normal(m))
        return (0.7 * noise + 0.3 * np.sin(2 * np.pi * 190 * t)) * np.exp(-t / 0.07)

    def hat():
        m = int(0.06 * SR)
        noise = signal.lfilter(*signal.butter(2, 7000 / (SR / 2), "high"), rng.standard_normal(m))
        return noise * np.exp(-np.arange(m) / SR / 0.015) * 0.35

    K, S, H = kick(), snare(), hat()

    def place(x, sec, g):
        i = int(sec * SR)
        if i < n:
            seg = x[: n - i]
            out[i:i + len(seg)] += seg * g

    bars = int(seconds / (4 * beat)) + 1
    for b in range(bars):
        t0 = b * 4 * beat
        place(K, t0, 1.0)
        place(K, t0 + 2.5 * beat if b % 2 else t0 + 2.25 * beat, 0.8)
        place(S, t0 + beat, 0.55)
        place(S, t0 + 3 * beat, 0.55)
        for h in range(8):
            off = (h // 2) * beat + (swing * beat if h % 2 else 0)
            place(H, t0 + off, 0.8 if h % 2 == 0 else 0.5)
    return out * 0.6


def vocal_bus(L: np.ndarray, R: np.ndarray, seed: int = 1) -> tuple[np.ndarray, np.ndarray]:
    """Clean-ish lofi vocal: low cut, soft presence, gentle compression, a touch of room and a slap echo."""
    rng = np.random.default_rng(seed)
    hb, ha = signal.butter(2, 110 / (SR / 2), "high")
    lb, la = signal.butter(2, 9000 / (SR / 2), "low")
    outs = []
    for ch in (L, R):
        ch = signal.lfilter(lb, la, signal.lfilter(hb, ha, ch))
        peak = np.max(np.abs(ch)) + 1e-9
        ch = np.tanh(ch / peak * 1.6) * peak / 1.6
        outs.append(ch)
    L, R = outs
    n = len(L)
    ir_n = int(1.4 * SR)
    ir_t = np.arange(ir_n) / SR
    res = []
    for ch, d in ((L, 0.21), (R, 0.23)):
        ir = rng.standard_normal(ir_n) * np.exp(-ir_t / 0.38)
        ir = signal.lfilter(*signal.butter(1, 4000 / (SR / 2), "low"), ir)
        ir /= np.sqrt(np.sum(ir ** 2))
        wet = signal.fftconvolve(ch, ir)[:n] * 0.22
        k = int(d * SR)
        echo = np.zeros(n)
        echo[k:] = ch[:-k] * 0.12
        res.append(ch + wet + echo)
    return res[0], res[1]
