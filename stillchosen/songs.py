"""Still Chosen: brand-new, original Christian songs, written and produced end to end.

Claude writes the song (title, scripture anchor, lyrics, song structure, style); Eleven Music performs it
from a section-by-section composition plan (music_v2_5), so the vocals sing exactly the written lyrics
with a full, radio-style production. Nothing here quotes or imitates existing songs or artists.
"""
from __future__ import annotations

import datetime as dt
import json
import random

from .concept import _parse_json, _season
from .config import dry_run, env
from .http import request

# Rotating sounds. Each is a full description Eleven Music understands; no artist names (not allowed, and
# the songs should sound like themselves).
STYLES = {
    "modern_worship": {
        "label": "modern worship anthem",
        "styles": ["contemporary worship", "anthemic", "uplifting", "modern Christian", "big atmospheric guitars",
                   "warm pads", "driving toms", "radio-ready polished mix", "congregational singalong"],
        "negative": ["lo-fi", "distorted", "metal", "rap", "explicit", "out of tune"],
        "bpm": (68, 78),
    },
    "acoustic_worship": {
        "label": "acoustic worship",
        "styles": ["acoustic worship", "intimate", "fingerpicked acoustic guitar", "soft piano", "warm cello",
                   "gentle brushed percussion", "heartfelt", "polished studio recording"],
        "negative": ["electronic", "heavy drums", "distorted", "rap", "lo-fi"],
        "bpm": (66, 76),
    },
    "country_gospel": {
        "label": "country gospel",
        "styles": ["country gospel", "Southern", "Nashville production", "acoustic guitar", "pedal steel",
                   "fiddle", "warm piano", "front-porch heart", "polished mix"],
        "negative": ["electronic", "trap", "distorted", "lo-fi", "rap"],
        "bpm": (72, 96),
    },
    "ccm_pop": {
        "label": "Christian pop",
        "styles": ["contemporary Christian pop", "hopeful", "catchy hook", "bright piano", "clean electric guitar",
                   "punchy modern drums", "radio-ready polished mix", "uplifting"],
        "negative": ["explicit", "dark", "metal", "lo-fi", "distorted"],
        "bpm": (88, 112),
    },
    "gospel_choir": {
        "label": "gospel",
        "styles": ["contemporary gospel", "soulful", "Hammond organ", "piano", "gospel choir backing vocals",
                   "claps", "joyful", "live band feel", "polished mix"],
        "negative": ["electronic", "lo-fi", "distorted", "metal", "rap verses"],
        "bpm": (76, 100),
    },
    "piano_ballad": {
        "label": "piano worship ballad",
        "styles": ["worship ballad", "emotional", "grand piano", "swelling strings", "cinematic build",
                   "reverent", "intimate verses, soaring chorus", "polished studio recording"],
        "negative": ["electronic beats", "distorted", "rap", "lo-fi", "upbeat dance"],
        "bpm": (60, 72),
    },
}
VOICES = ["warm female lead vocals", "warm male lead vocals", "female lead vocals with male harmony",
          "male lead vocals with female harmony"]

THEMES = ["grace", "hope", "God's faithfulness", "peace in the storm", "surrender", "praise", "redemption",
          "the cross", "resurrection", "trust", "God's love", "prayer", "new mercies every morning", "home and heaven",
          "thankfulness", "God's presence", "courage", "rest for the weary", "light in the darkness", "forgiveness"]

SYSTEM = """You are an award-winning Christian songwriter writing ORIGINAL songs for "{brand}", a channel with a
warm, Southern, front-porch heart (North Georgia mountains, string lights, open Bibles, small-town churches).
Write singable, sincere, Bible-grounded lyrics with fresh imagery: never quote or closely echo any existing song,
never name real artists, and avoid worn-out clichés. Scripture may be paraphrased or quoted from the KJV or WEB.
Always answer by calling the write_song tool."""

SONG_TOOL = {
    "name": "write_song",
    "description": "Deliver the finished song.",
    "input_schema": {
        "type": "object",
        "properties": {
            "title": {"type": "string"},
            "scripture": {"type": "string"},
            "sections": {"type": "array", "items": {"type": "object", "properties": {
                "name": {"type": "string"},
                "lines": {"type": "array", "items": {"type": "string"}},
                "feel": {"type": "string"}}, "required": ["name", "lines"]}},
            "art_scene": {"type": "string"},
            "description": {"type": "string"},
            "tags": {"type": "array", "items": {"type": "string"}},
            "seo": {"type": "object", "properties": {k: {"type": "string"} for k in
                    ("search_title", "about", "short_hook", "thumb_text", "question")}},
        },
        "required": ["title", "scripture", "sections", "art_scene", "description", "tags"],
    },
}

USER = """Write today's song.
Date: {date} ({season}). Theme to explore: {theme}. Sound: {style_label}. Vocals: {voice}. Tempo: about {bpm} BPM.
Recent titles to avoid repeating or resembling: {recent}

Call the write_song tool with:
- "title": short, memorable, original (2-5 words)
- "scripture": the verse reference it is built on, e.g. "Lamentations 3:22-23"
- "sections": an ordered list of song sections. Use this shape (you may add a Pre-Chorus or Tag):
  Intro (no lyrics) -> Verse 1 (4-6 lines) -> Chorus (4 lines, the hook, title in it) -> Verse 2 (4-6 lines)
  -> Chorus -> Bridge (2-4 lines, builds) -> Chorus (final, biggest) -> Outro (0-2 lines, gentle).
  Each item: {{"name": "Verse 1", "lines": ["...", "..."], "feel": "3-6 words of arrangement direction"}}.
  Lines: 4-9 words, natural stresses, mostly rhyming in pairs; repeated choruses must use identical lines.
- "art_scene": one sentence: a porch/mountain/church-light scene that fits the song (no people's faces, no text)
- "description": 2-3 warm sentences for YouTube about the song's message, mentioning the scripture once. No hashtags.
- "tags": 8 lowercase YouTube search tags about the song's theme (e.g. "songs about grace")"""


class _Persona:
    """The default Still Chosen songwriter (rotating styles and voices)."""
    NAME = "porchlight_worship"
    SINGER = None


def persona(cfg: dict):
    """The songwriter persona from config `persona:` (default: Still Chosen)."""
    name = cfg.get("persona", "porchlight_worship")
    if name == "still_chosen":
        from .personas import still_chosen as P
        return P
    P = _Persona()
    P.STYLES, P.VOICES, P.THEMES, P.SYSTEM, P.USER = STYLES, VOICES, THEMES, SYSTEM, USER
    P.examples = lambda: ""
    return P


def pick_style(day: dt.date, state: dict, rng: random.Random, P=None) -> tuple[str, str]:
    P = P or persona({})
    styles = P.STYLES
    recent = [t.get("song_style") for t in state["tracks"][-(min(3, len(styles) - 1)):]]
    keys = [k for k in styles if k not in recent] or list(styles)
    if P.NAME == "porchlight_worship" and day.weekday() == 6:  # Sundays lean anthem
        keys = [k for k in ("modern_worship", "gospel_choir", "piano_ballad") if k not in recent] or keys
    weights = [styles[k].get("weight", 1) for k in keys]
    style = rng.choices(keys, weights=weights)[0]
    recent_v = [t.get("song_voice") for t in state["tracks"][-1:]]
    voice = rng.choice([v for v in P.VOICES if v not in recent_v] or P.VOICES)
    return style, voice


def _section_seconds(name: str, n_lines: int, bpm: int) -> float:
    """How long a section needs at this tempo: about two bars (8 beats) per lyric line."""
    beat = 60.0 / bpm
    low = name.lower()
    if low.startswith("intro"):
        return max(6.0, 8 * beat)
    if low.startswith("outro"):
        return max(8.0, 8 * beat * max(1, n_lines) + 4 * beat)
    if low.startswith("instrumental") or n_lines == 0:
        return 16 * beat
    return 8 * beat * n_lines


def build_plan(song: dict, style_key: str, voice: str, bpm: int, max_seconds: float = 230.0,
               styles: dict | None = None) -> list[dict]:
    """Composition plan in Eleven Music's 'chunks' format, with each section's start time recorded
    (used for the lyric video and to cut the Short at the chorus)."""
    st = (styles or STYLES)[style_key]
    chunks, t = [], 0.0
    sections = song["sections"]
    total = sum(_section_seconds(s["name"], len(s.get("lines", [])), bpm) for s in sections)
    scale = min(1.0, max_seconds / total)
    if total < 150 and max_seconds >= 150:  # short, fast songs: give the lines a little more room
        scale = min(1.4, 150 / total)
    for i, s in enumerate(sections):
        lines = [str(x).strip()[:180] for x in s.get("lines", []) if str(x).strip()]
        secs = max(4.0, _section_seconds(s["name"], len(lines), bpm) * scale)
        secs = min(secs, 110.0)
        body = "\n".join(lines) if lines else "{instrumental}"
        styles = ([f"{bpm} BPM", voice] + st["styles"]) if i == 0 else [voice.split(" with ")[0].split(",")[0]]
        if s.get("feel"):
            styles.append(str(s["feel"])[:60])
        chunks.append({
            "text": f"[{s['name']}]\n{body}",
            "duration_ms": int(secs * 1000),
            "positive_styles": styles[:50],
            "negative_styles": (st["negative"] + (["vocals"] if not lines else []))[:50],
            "context_adherence": "high",
            "_start": round(t, 2), "_name": s["name"], "_lines": lines,
        })
        t += secs
    return chunks


def plan_for_api(chunks: list[dict]) -> dict:
    return {"chunks": [{k: v for k, v in c.items() if not k.startswith("_")} for c in chunks]}


def lyrics_text(song: dict) -> str:
    out = []
    for s in song["sections"]:
        if s.get("lines"):
            out.append(f"[{s['name']}]\n" + "\n".join(s["lines"]))
    return "\n\n".join(out)


def _fallback(day: dt.date) -> dict:
    return {
        "title": "Morning Mercy",
        "scripture": "Lamentations 3:22-23",
        "sections": [
            {"name": "Intro", "lines": [], "feel": "soft piano, morning birds"},
            {"name": "Verse 1", "lines": ["Coffee steam and a quiet sky", "Yesterday still on my mind",
                                          "But the porch light gives way to sun", "And Your kindness meets me one by one"],
             "feel": "gentle, sparse"},
            {"name": "Chorus", "lines": ["Morning mercy, new again", "Faithful Father, constant friend",
                                         "Every sunrise sings it true", "Morning mercy comes from You"],
             "feel": "full band, lifted"},
            {"name": "Verse 2", "lines": ["Every failure, every fear", "Folded up and left right here",
                                          "You don't keep a list of wrong", "You just hand me back my song"],
             "feel": "building"},
            {"name": "Chorus", "lines": ["Morning mercy, new again", "Faithful Father, constant friend",
                                         "Every sunrise sings it true", "Morning mercy comes from You"],
             "feel": "full band"},
            {"name": "Bridge", "lines": ["Great is Your faithfulness", "Great is Your faithfulness to me"],
             "feel": "swelling, building to the top"},
            {"name": "Chorus", "lines": ["Morning mercy, new again", "Faithful Father, constant friend",
                                         "Every sunrise sings it true", "Morning mercy comes from You"],
             "feel": "biggest, choir lift"},
            {"name": "Outro", "lines": ["Morning mercy comes from You"], "feel": "soft, fading"},
        ],
        "art_scene": f"{_season(day).capitalize()} sunrise over misty North Georgia mountains, a coffee mug and an "
                     "open Bible on the porch railing, warm gold light.",
        "description": "A song about mercy that shows up new every morning, built on Lamentations 3:22-23. "
                       "For the porch, the commute, or whenever yesterday still feels heavy.",
        "tags": ["songs about mercy", "morning worship", "new christian music", "worship songs",
                 "christian songs", "faith songs", "hope songs", "lamentations 3"],
    }


def write_song(cfg: dict, day: dt.date, state: dict, rng: random.Random) -> dict:
    P = persona(cfg)
    style, voice = pick_style(day, state, rng, P)
    lo, hi = P.STYLES[style]["bpm"]
    bpm = rng.randint(lo, hi)
    used = [t.get("song_theme") for t in state["tracks"][-12:]]
    theme = rng.choice([x for x in P.THEMES if x not in used] or P.THEMES)
    recent = [t["title"] for t in state["tracks"][-40:] if t.get("song_style")]
    song = None
    if not dry_run():
        prompt = P.USER.format(date=day.isoformat(), season=_season(day), theme=theme,
                             style_label=P.STYLES[style]["label"],
                             kind=P.STYLES[style].get("kind", ""), voice=voice, bpm=bpm,
                             recent=", ".join(recent) or "none yet")
        for attempt in range(2):
            try:
                r = request("POST", "https://api.anthropic.com/v1/messages",
                            headers={"x-api-key": env("ANTHROPIC_API_KEY"), "anthropic-version": "2023-06-01",
                                     "content-type": "application/json"},
                            json={"model": cfg["concept"].get("song_model", cfg["concept"]["model"]),
                                  "max_tokens": 4000,
                                  "system": P.SYSTEM.format(brand=cfg["brand"], examples=P.examples()),
                                  "tools": [SONG_TOOL], "tool_choice": {"type": "auto"},
                                  "messages": [{"role": "user", "content": prompt}]}, timeout=240)
                blocks = r.json().get("content", [])
                c = next((b["input"] for b in blocks if b.get("type") == "tool_use"), None)
                if c is None:
                    c = _parse_json("".join(b.get("text", "") for b in blocks))
                _validate(c)
                song = c
                break
            except Exception as e:
                print(f"[songs] songwriting attempt {attempt + 1} failed: {e}")
    if song is None:
        song = _fallback(day)
        song["fallback"] = True
    if song["title"].strip().lower() in {x.lower() for x in recent}:
        song["title"] += " (Porch Version)"
    song.update({"style": style, "style_label": P.STYLES[style]["label"], "voice": voice, "bpm": bpm,
                 "theme": theme, "kind": P.STYLES[style].get("kind"), "persona": P.NAME})
    if getattr(P, "ART_STYLE", None):
        song["art_style"] = P.ART_STYLE
    song["tags"] = [str(t).lower()[:30] for t in song.get("tags", [])][:10]
    return song


def _validate(c: dict) -> None:
    for k in ("title", "scripture", "sections", "art_scene", "description"):
        if not c.get(k):
            raise ValueError(f"missing {k}")
    names = [s.get("name", "").lower() for s in c["sections"]]
    if not any("chorus" in n for n in names) or not any("verse" in n for n in names):
        raise ValueError("needs verses and a chorus")
    if len(c["sections"]) > 14:
        raise ValueError("too many sections")
    for s in c["sections"]:
        if not isinstance(s.get("lines", []), list):
            raise ValueError("lines must be a list")


def chorus_start(chunks: list[dict]) -> tuple[float, float]:
    """(start, length) of the first chorus, for the Short."""
    for c in chunks:
        if "chorus" in c["_name"].lower():
            return c["_start"], c["duration_ms"] / 1000
    return chunks[min(1, len(chunks) - 1)]["_start"], 30.0


def json_safe(song: dict) -> str:
    return json.dumps(song, indent=2, ensure_ascii=False)
