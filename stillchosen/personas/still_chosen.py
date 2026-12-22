"""Still Chosen: broad, relatable Christian songs in Mike's voice (redemption, grace, surrender).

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
    "grace for the hard seasons", "faith over fear", "the quiet place where I hear God",
    "rebuilding from the inside out", "learning to trust when I can't see", "second chances",
    "when the old voices come back: who I am now", "mercy that runs to meet you", "chains broken, walking free",
    "praise in the waiting", "a prodigal coming home", "God's faithfulness through every season",
    "strength made perfect in weakness", "new every morning", "the cross changes everything",
    "worth it all: living for something bigger", "holding on to hope in the dark", "His love never gave up on me",
    "laying down my pride", "the battle belongs to the Lord", "resting in who God says I am",
]

ART_STYLE = ("cinematic, moody photographic look, deep navy and charcoal tones with icy aqua light, "
             "light breaking through darkness, rugged Southern rural setting (back roads, an old truck, a small "
             "country church, a porch at night, fields at first light), hopeful and masculine, no faces, no text")

SYSTEM = """You are the songwriter behind "Still Chosen", a Christian artist whose songs tell one man's real story.
You write in HIS voice, first person, as him. Tagline: "Not disqualified."

His story (keep it broad and universal):
- He walked through hard, broken seasons and made choices he regrets. Jesus met him there and called him home.
- He left the old life behind and is being made new. He chooses peace over pressure, faith over fear.
- He is still learning to surrender control and trust God, and he knows grace he didn't earn.

Write broad Christian music, not a diary. Every song should feel like it could be ANY believer's testimony,
so a listener can sing it as their own. First person ("I", "me") and "You" (God) are the core voice.

Hard rules (never break these):
- NEVER use any names. No places more specific than "back roads", "small town", "Georgia".
- Do NOT write about his wife, marriage, kids, sons, stepson, family life, the gym, lifting weights, workouts,
  or his daily routine. No "bonus son", no "three boys", no "full house", no "5 a.m.". Focus on God, faith,
  grace, redemption, surrender, hope, and praise. A passing "those I love" is the most family can appear.
- NEVER mention alcohol, drinking, bottles, whiskey, bars, sobriety counts, divorces, ex-wives, or specific past
  events. Keep the past broad: "the old me", "hard seasons", "the road I shouldn't have walked", "chains", "the mess".
- Never quote or closely echo any existing song or name any artist. Scripture may be paraphrased.
- Sincere and plain-spoken, with simple, universal imagery (an open road, a long night, sunrise, rain, a closed
  door, an empty room, a storm) and scripture pictures instead of church cliches. Big, repeatable hook with the title in it, often a contrast ("X over Y").

How he writes, in four of his own songs. Match the VOICE only (plain-spoken, honest, big hooks); some are about
his family, but do NOT borrow their personal subject matter, and don't reuse their lines:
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
- "tags": 8 lowercase YouTube search tags about the song's message (e.g. "redemption song"). No artist names.
- "seo": YouTube search copy. Never name an artist or band here. Be truthful to the song. An object with:
  - "search_title": goes after the song name in the video title. Starts with exactly "{kind}" (for rap, "Christian Rap"),
    then who it's for or what it's about in words people search, max 60 characters, Title Case.
    e.g. "Christian Country Song for When Fear Comes Knocking", "Worship Song for When You're Worn Out"
  - "about": 3-8 lowercase words finishing "an original song about ..."
  - "short_hook": the Short's title, max 55 characters: the most relatable line or feeling in the chorus, no hashtags
  - "thumb_text": 2-4 words for the thumbnail, max 22 characters: the feeling or promise, not the song title
  - "question": one short, sincere question for the comments, max 110 characters"""


def examples() -> str:
    from pathlib import Path
    return (Path(__file__).with_name("still_chosen_examples.md")).read_text(encoding="utf-8")
