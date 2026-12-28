"""Make one song with ACE Music v1 Flash (https://acemusic.ai) on the CPU. usage: make.py FLASH_DIR SERVER MODEL SEED OUT"""
import sys, time  # noqa: E401
from pathlib import Path
flash, server, model, seed, out = sys.argv[1:]
sys.path.insert(0, flash)
import numpy as np, soundfile as sf  # noqa: E401,E402
from acemusic.backend.audiocpp import Server  # noqa: E402
here = Path(__file__).parent
s = Server({"family": "ace_music", "mode": "streaming", "path": str(Path(model).resolve()), "backend": "cpu"}, str(Path(server).resolve()))
t = time.time()
s.start()
print(f"loaded in {time.time() - t:.0f}s", flush=True)
req = {"text": " ".join((here / "caption.txt").read_text().split()),
       "options": {"seed": int(seed), "lyrics": (here / "lyrics.txt").read_text().strip(), "natural_duration": True}}
parts, n = [], 0
try:
    for a in s.audio(req, True):
        a = np.asarray(a)
        parts.append(a)
        n += len(a)
        print(f"{time.time() - t:.0f}s elapsed: {n / 48000:.0f}s of music", flush=True)
finally:
    if parts:
        sf.write(out, np.concatenate(parts), 48000)
    s.close()
