"""Cover art via the OpenAI Images API."""
from __future__ import annotations

import base64
import subprocess
from pathlib import Path

from .config import dry_run, env
from .http import APIError, request

URL = "https://api.openai.com/v1/images/generations"


def build_prompt(cfg: dict, concept: dict) -> str:
    if concept.get("raw_prompt"):
        return concept["raw_prompt"]
    base = " ".join(cfg["art"]["base_style"].split())
    return f"{base}. Today's scene: {concept['art_scene']}"


def generate(cfg: dict, concept: dict, out: Path) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    if dry_run():
        return _fake(out)
    a = cfg["art"]
    headers = {"Authorization": f"Bearer {env('OPENAI_API_KEY')}"}
    last: Exception | None = None
    for model in [a["model"], a.get("fallback_model")]:
        if not model:
            continue
        try:
            r = request("POST", URL, headers=headers, timeout=300, json={
                "model": model, "prompt": build_prompt(cfg, concept),
                "size": concept.get("size", a.get("size", "1536x1024")), "quality": concept.get("quality", a.get("quality", "medium")), "n": 1})
            item = r.json()["data"][0]
            if item.get("b64_json"):
                out.write_bytes(base64.b64decode(item["b64_json"]))
            else:
                out.write_bytes(request("GET", item["url"]).content)
            return out
        except APIError as e:
            print(f"[art] {model} failed: {e}")
            last = e
    raise last or RuntimeError("image generation failed")


def _fake(out: Path) -> Path:
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi",
                    "-i", "gradients=s=1536x1024:c0=0x2b1d4e:c1=0xf2994a:x0=0:y0=0:x1=0:y1=1024:d=1",
                    "-frames:v", "1", str(out)], check=True)
    return out
