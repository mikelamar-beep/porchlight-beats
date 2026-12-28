"""Make one song with ACE Music v1 Flash (https://acemusic.ai) on the CPU. usage: make.py SERVER MODEL SEED OUT"""
import base64, http.client, io, json, subprocess, sys, tempfile, time  # noqa: E401
from pathlib import Path

import numpy as np
import soundfile as sf

server, model, seed, out = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), int(sys.argv[3]), sys.argv[4]
here, tmp, port = Path(__file__).parent, Path(tempfile.mkdtemp()), 18080
entry = {"family": "ace_music", "mode": "streaming", "path": str(model), "id": "output", "task": "gen",
         "session_options": {"mem_saver": "true"},
         "model_spec_override": str(server.parent / "model_specs" / "ace_music.json")}
(tmp / "server.json").write_text(json.dumps({"host": "127.0.0.1", "port": port, "backend": "cpu", "threads": 4,
                                             "lazy_load": False, "models": [entry]}))
t = time.time()
child = subprocess.Popen([str(server), "--config", str(tmp / "server.json"), "--no-ui"], cwd=tmp)


def call(method, route, body=None, timeout=18000):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    c.request(method, route, json.dumps(body).encode() if body else None, {"Content-Type": "application/json"})
    r = c.getresponse()
    if r.status != 200:
        raise RuntimeError(f"HTTP {r.status}: {r.read(2000)!r}")
    return r


parts, n, rate = [], 0, 48000
try:
    while True:
        if child.poll() is not None:
            raise RuntimeError("the music engine stopped while loading")
        try:
            call("GET", "/v1/models", timeout=5).read()
            break
        except (ConnectionRefusedError, TimeoutError):
            time.sleep(1)
        if time.time() - t > 900:
            raise RuntimeError("the music engine did not load")
    print(f"loaded in {time.time() - t:.0f}s", flush=True)
    r = call("POST", "/v1/tasks/stream", {"model": "output", "stream_format": "sse", "request": {
        "text": " ".join((here / "caption.txt").read_text().split()),
        "options": {"seed": seed, "lyrics": (here / "lyrics.txt").read_text().strip(), "natural_duration": True}}})
    while line := r.readline():
        if not line.startswith(b"data: "):
            continue
        if b'"task.stream.done"' in line[:100]:
            break
        m = json.loads(line[6:])
        if m.get("type") != "task.stream.event":
            raise RuntimeError(str(m)[:500])
        if audio := m["event"].get("audio"):
            a, rate = sf.read(io.BytesIO(base64.b64decode(audio)), dtype="float32", always_2d=True)
            parts.append(a)
            n += len(a)
            print(f"{time.time() - t:.0f}s elapsed: {n / rate:.0f}s of music", flush=True)
finally:
    if parts:
        sf.write(out, np.concatenate(parts), rate)
    child.kill()
if not parts:
    raise SystemExit("no audio came back")
