"""Daily creative brief: title, music prompt, art scene, YouTube copy, optional lyrics.

Uses Claude. If Claude is unavailable, falls back to a built-in template so the day still ships.
"""
from __future__ import annotations

import datetime as dt
import json
import random
import re

from .config import dry_run, env
from .http import request

SEASONS = {
    12: "winter", 1: "winter", 2: "late winter",
    3: "early spring", 4: "spring", 5: "late spring",
    6: "early summer", 7: "summer", 8: "late summer",
    9: "early fall", 10: "fall", 11: "late fall",
}

SYSTEM = """You are the creative director of "{artist}", a cozy lofi hip hop channel.
Brand world: a Southern front porch at dusk in the North Georgia mountains — string lights,
rocking chair, fireflies, sweet tea, distant crickets, soft rain some nights.
Each day you write one original track brief. Keep it calm, warm, nostalgic, never cheesy.
Never reference real artists, songs, brands, or copyrighted characters.
Reply with ONLY a JSON object, no commentary."""

USER = """Date: {date} ({weekday}). Season: {season}.
Recent titles (do not repeat or closely imitate): {recent}
Vocal track today: {vocal}

Return JSON with exactly these keys:
- "title": 1-4 word evocative track title (no quotes, no emojis)
- "music_prompt": 1-3 sentences describing this specific track's instruments, tempo (70-85 BPM), mood and texture, building on the channel's lofi sound. {vocal_hint}
- "art_scene": one sentence describing today's variation of the porch-at-dusk scene (weather, season details, objects, light), no people's faces, no text
- "description": 2-3 warm sentences for the YouTube description inviting viewers to relax/study/unwind
- "tags": 5 extra short YouTube tags specific to today's mood
{lyrics_key}"""

LYRICS_KEY = '- "lyrics": short, soft lyrics: [Verse] 4 lines, [Chorus] 4 lines, [Verse] 4 lines, [Chorus] repeat. Gentle, porch/evening imagery, original. As one string with section tags.'


def _season(d: dt.date) -> str:
    return SEASONS[d.month]


def _fallback(d: dt.date, vocal: bool, recent: list[str]) -> dict:
    words_a = ["Porch", "Firefly", "Sweet Tea", "Ridge", "Cricket", "Lantern", "Pine", "Creek", "Amber", "Dusk"]
    words_b = ["Hours", "Glow", "Lullaby", "Drift", "Evening", "Light", "Breeze", "Memories", "Hum", "Sway"]
    rng = random.Random(d.toordinal())
    title = f"{rng.choice(words_a)} {rng.choice(words_b)}"
    while title in recent:
        title = f"{rng.choice(words_a)} {rng.choice(words_b)}"
    c = {
        "title": title,
        "music_prompt": f"Mellow {_season(d)} evening lofi beat with soft Rhodes, gentle vinyl crackle and lazy swung drums.",
        "art_scene": f"{_season(d).capitalize()} evening on the porch, warm string lights glowing, fireflies over the yard.",
        "description": "Pull up a rocking chair and let the evening slow down. Soft beats for studying, working, or just unwinding.",
        "tags": ["evening lofi", "cozy beats", "porch vibes", "calm music", "chill study"],
    }
    if vocal:
        c["lyrics"] = ("[Verse]\nString lights hum against the night\nTea gone warm but it's alright\n"
                       "Crickets keeping time for me\nSlow and easy, finally free\n"
                       "[Chorus]\nStay a while on the porch with me\nLet the evening be what it'll be\n"
                       "Fireflies drift where the pines sway\nWe'll let the world just fade away\n"
                       "[Verse]\nMountains fold into the blue\nNothing here I've got to do\n"
                       "Rocking chair and a quiet tune\nUnderneath a sleepy moon\n"
                       "[Chorus]\nStay a while on the porch with me\nLet the evening be what it'll be")
    return c


def _parse_json(text: str) -> dict:
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError("no JSON in model reply")
    return json.loads(m.group(0))


def make_concept(cfg: dict, d: dt.date, vocal: bool, recent: list[str]) -> dict:
    if dry_run():
        return _fallback(d, vocal, recent)
    prompt = USER.format(
        date=d.isoformat(), weekday=d.strftime("%A"), season=_season(d),
        recent=", ".join(recent[-40:]) or "(none yet)",
        vocal="yes" if vocal else "no",
        vocal_hint="Include soft, airy, intimate vocals." if vocal else "Strictly instrumental.",
        lyrics_key=LYRICS_KEY if vocal else "",
    )
    try:
        r = request("POST", "https://api.anthropic.com/v1/messages",
                    headers={"x-api-key": env("ANTHROPIC_API_KEY"),
                             "anthropic-version": "2023-06-01",
                             "content-type": "application/json"},
                    json={"model": cfg["concept"]["model"], "max_tokens": 1200,
                          "system": SYSTEM.format(artist=cfg["artist"]),
                          "messages": [{"role": "user", "content": prompt}]})
        text = "".join(b.get("text", "") for b in r.json().get("content", []))
        c = _parse_json(text)
        for key in ("title", "music_prompt", "art_scene", "description"):
            if not isinstance(c.get(key), str) or not c[key].strip():
                raise ValueError(f"missing {key}")
        c["title"] = c["title"].strip().strip('"')[:60]
        c["tags"] = [str(t)[:30] for t in c.get("tags", [])][:8]
        if vocal and not c.get("lyrics"):
            c["lyrics"] = _fallback(d, True, recent)["lyrics"]
        if c["title"] in recent:
            c["title"] += f" ({d.strftime('%b %d')})"
        return c
    except Exception as e:  # never let the brief kill the day
        print(f"[concept] Claude failed, using fallback: {e}")
        c = _fallback(d, vocal, recent)
        c["fallback"] = True
        return c


# ---------------------------------------------------------------- Still Chosen Hymns

HYMN_SYSTEM = """You are the creative director of "{brand}", a cozy lofi channel that reimagines
public-domain Christian hymns. Brand world: a Southern front porch in the North Georgia mountains —
string lights, rocking chair, fireflies, an old hymnal, distant country church, quiet reverence.
Warm, sincere and peaceful; never preachy, never cheesy. Never name real artists or modern songs.
Reply with ONLY a JSON object, no commentary."""

HYMN_USER = """Today's hymn: "{title}" (theme: {theme}). Date: {date}, season: {season}.
About it: {credit}
First verse: {verse}

Return JSON with exactly these keys:
- "art_scene": one sentence describing today's porch scene that quietly echoes this hymn's imagery
  (light, weather, season, objects such as an open hymnal, a lantern, a distant steeple). No people's faces, no text.
- "description": 2-3 warm sentences for the YouTube description: what this hymn means to people and
  inviting viewers to pray, study, rest or unwind with it. Mention the hymn by name once. No hashtags.
- "tags": 6 short YouTube search tags specific to this hymn and its mood (lowercase)
- "drum_flavor": one short phrase varying today's drum groove, e.g. "brushed snare and soft rimshots"
  or "muted kick with gentle shaker, a little slower in feel" (drums only, no instruments)"""


def _hymn_fallback(h: dict, d: dt.date) -> dict:
    return {
        "art_scene": f"{_season(d).capitalize()} evening on the porch, an open hymnal on the rocking chair, "
                     "string lights glowing and a distant church steeple against the dusk sky.",
        "description": f"\"{h['title']}\" has carried believers through joy and sorrow for generations. "
                       "Here it is slowed down on the porch, for prayer, study, or simply resting a while.",
        "tags": ["old hymns", "peaceful music", "quiet time", "faith music", "calm hymns", "worship instrumental"],
        "drum_flavor": "soft brushed snare, warm muted kick, gentle shaker",
    }


def make_hymn_concept(cfg: dict, h: dict, d: dt.date) -> dict:
    if dry_run():
        return _hymn_fallback(h, d)
    prompt = HYMN_USER.format(title=h["title"], theme=h["theme"], date=d.isoformat(), season=_season(d),
                              credit=h.get("credit", ""), verse=(h.get("verse1") or "").replace("\n", " / ")[:600])
    try:
        r = request("POST", "https://api.anthropic.com/v1/messages",
                    headers={"x-api-key": env("ANTHROPIC_API_KEY"),
                             "anthropic-version": "2023-06-01",
                             "content-type": "application/json"},
                    json={"model": cfg["concept"]["model"], "max_tokens": 800,
                          "system": HYMN_SYSTEM.format(brand=cfg.get("brand", cfg["artist"])),
                          "messages": [{"role": "user", "content": prompt}]})
        text = "".join(b.get("text", "") for b in r.json().get("content", []))
        c = _parse_json(text)
        for key in ("art_scene", "description", "drum_flavor"):
            if not isinstance(c.get(key), str) or not c[key].strip():
                raise ValueError(f"missing {key}")
        c["tags"] = [str(t)[:30] for t in c.get("tags", [])][:8]
        return c
    except Exception as e:  # never let the brief kill the day
        print(f"[concept] Claude failed, using fallback: {e}")
        c = _hymn_fallback(h, d)
        c["fallback"] = True
        return c
