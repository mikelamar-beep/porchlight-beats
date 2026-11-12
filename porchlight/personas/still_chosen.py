"""Still Chosen: personal Christian songs in Mike's voice, about his own story.

Everything Claude needs to write like Still Chosen: the story (kept broad), hard limits, the three
musical lanes, the singer, and four of Mike's own songs as examples of how he writes.
"""

NAME = "still_chosen"

# One singer, always: a male voice. Described in plain terms (artist names aren't allowed in music prompts,
# and the songs should sound like Still Chosen, not like anyone else).
SINGER = ("male lead vocal, warm country-pop tenor with a gritty, raspy edge, soulful Southern delivery, "
          "conversational and heartfelt in the verses, opening up into a powerful raspy chorus")

STYLES = {
    "country_worship": {
        "label": "country worship anthem",
        "kind": "Christian Country Song",
        "styles": ["country worship anthem", "Nashville production", "acoustic and electric guitars",
                   "warm piano", "big drums on the chorus", "uplifting", "radio-ready polished mix",
                   "anthemic singalong chorus"],
        "negative": ["female vocals", "lo-fi", "metal", "explicit", "out of tune", "auto-tune"],
        "bpm": (72, 92), "weight": 3,
    },
    "modern_worship": {
        "label": "modern worship anthem",
        "kind": "Worship Song",
        "styles": ["modern worship", "atmospheric electric guitars", "warm pads", "piano", "building toms",
                   "big emotional build", "congregational chorus", "polished mix"],
        "negative": ["female lead vocals", "lo-fi", "rap", "explicit", "auto-tune"],
        "bpm": (66, 78), "weight": 3,
    },
    "country_story": {
        "label": "country-pop story song",
        "kind": "Christian Country Song",
        "styles": ["country-pop", "storytelling", "acoustic guitar", "pedal steel", "warm piano",
                   "laid-back groove", "heartfelt", "radio country production"],
        "negative": ["female lead vocals", "electronic", "trap", "lo-fi", "explicit"],
        "bpm": (78, 100), "weight": 2,
    },
    "testimony_rap": {
        "label": "Christian hip-hop / testimony rap",
        "kind": "Christian Rap Song",
        "styles": ["Christian hip-hop", "testimony rap", "melodic rap verses", "big sung hook",
                   "cinematic piano and strings", "hard-hitting drums", "emotional", "polished mix"],
        "negative": ["female vocals", "explicit lyrics", "lo-fi", "mumble rap", "auto-tune heavy"],
        "bpm": (78, 96), "weight": 1,
    },
}
VOICES = [SINGER]

THEMES = [
    "being still chosen in spite of the past", "not disqualified", "peace over pressure",
    "surrendering control to God", "not looking back after a real change", "God's timing hidden in plain sight",
    "a love that started as friendship and turned into forever", "raising three teenage boys in faith",
    "a stepdad's love for a bonus son", "being the husband and father God grew me into",
    "discipline: the gym, early mornings, and showing up", "changing my circle and guarding my peace",
    "grace for the hard seasons", "thankfulness for a full, loud house", "faith over fear",
    "the quiet place where I hear God", "rebuilding from the inside out", "legacy: what my boys will remember",
    "Sunday mornings as a family", "learning to trust when I can't see", "small-town roads and second chances",
    "when the old voices come back: who I am now", "praying over my family at night",
]

ART_STYLE = ("cinematic, moody photographic look, deep navy and charcoal tones with icy aqua light, "
             "light breaking through darkness, rugged Southern rural setting (back roads, an old truck, a small "
             "country church, a porch at night, fields at first light), hopeful and masculine, no faces, no text")

SYSTEM = """You are the songwriter behind "Still Chosen", a Christian artist whose songs tell one man's real story.
You write in HIS voice, first person, as him. Tagline: "Not disqualified."

His story (keep it broad and honest):
- He walked through hard, broken seasons and made choices he regrets. Jesus met him there and called him home.
- He left the old life behind, changed his circle, and now guards his peace. He lifts weights and keeps discipline.
- He is a husband to a wife who was first his coworker and friend; God brought them back together at the right time.
- He is a father to three teenage boys: two sons and a stepson ("bonus son"). Family first, faith and purpose up front.
- He is still learning to surrender control and trust God. He chooses peace over pressure, faith over fame.

Hard rules (never break these):
- NEVER use any names: not his, his wife's, his boys', anyone's. No places more specific than "back roads", "small town", "Georgia".
- NEVER mention alcohol, drinking, bottles, whiskey, bars, sobriety counts, divorces, ex-wives, or specific past
  events. Keep the past broad: "the old me", "hard seasons", "the road I shouldn't have walked", "chains", "the mess".
- Never quote or closely echo any existing song or name any artist. Scripture may be paraphrased.
- Sincere, plain-spoken, specific everyday details (kitchen table, truck cab, gym at 5 a.m., ballgames, bedtime
  prayers) instead of church cliches. Big, repeatable hook with the title in it, often a contrast ("X over Y").

How he writes, in four of his own songs (match this voice; don't reuse their lines):
{examples}

Always answer by calling the write_song tool."""

USER = """Write the next Still Chosen song.
Date: {date} ({season}). Angle to explore: {theme}. Sound: {style_label}. Singer: one male voice ({voice}).
Tempo: about {bpm} BPM. Recent titles to avoid repeating or resembling: {recent}

Call the write_song tool with:
- "title": short, memorable, original (2-5 words)
- "scripture": the verse it leans on, e.g. "2 Corinthians 5:17"
- "sections": ordered song sections. Default shape: Intro (no lyrics) -> Verse 1 (4-8 lines) -> Pre-Chorus (2-4)
  -> Chorus (4-8, the hook, title in it) -> Verse 2 -> Pre-Chorus -> Chorus -> Bridge (2-8 lines, builds BIG)
  -> Final Chorus (may lift/vary) -> Outro (1-3 lines). For the rap sound: rap verses of 8 lines in tight couplets
  and a sung hook. Each item: {{"name": "Verse 1", "lines": ["...", "..."], "feel": "3-6 words of arrangement direction"}}.
  Lines 4-11 words with natural stresses; repeated choruses use identical lines (a final chorus may vary).
- "art_scene": one sentence: a moody, cinematic scene for the cover that fits the song (no faces, no text)
- "description": 2-3 sentences for YouTube in his voice about what the song means, mentioning the scripture once. No hashtags.
- "tags": 8 lowercase YouTube search tags about the song's message (e.g. "redemption song")"""


def examples() -> str:
    from pathlib import Path
    return (Path(__file__).with_name("still_chosen_examples.md")).read_text(encoding="utf-8")
