"""YouTube titles, descriptions and tags for Still Chosen Hymns, written for search.

What people actually type: "<hymn> lofi", "<hymn> instrumental", "lofi hymns", "christian lofi",
"hymns for sleep", "hymns for studying", "peaceful hymns", "prayer music". The hymn name goes first
(that's the search term), the use case second, and the first two description lines repeat both,
because that's what YouTube shows in search results.
"""
from __future__ import annotations

import datetime as dt
import re

from . import video

USES = {
    "evening": "Sleep & Evening Prayer",
    "peace": "Prayer, Rest & Peace",
    "prayer": "Prayer & Quiet Time",
    "trust": "Prayer, Study & Rest",
    "grace": "Prayer, Study & Sleep",
    "devotion": "Quiet Time & Devotion",
    "worship": "Worship, Prayer & Study",
    "joy": "Morning Devotion & Study",
    "cross": "Reflection & Prayer",
    "creation": "Morning Devotion & Study",
    "thanks": "Thanksgiving & Prayer",
    "heaven": "Rest & Reflection",
    "childlike": "Sleep & Rest",
    "christmas": "a Cozy Christmas",
    "advent": "Advent & Christmas Prayer",
}

BASE_TAGS = ["lofi hymns", "christian lofi", "hymn instrumental", "lofi worship", "hymns for sleep",
             "hymns for studying", "peaceful hymns", "prayer music", "bible study music",
             "christian study music", "relaxing hymns", "still chosen hymns"]
XMAS_TAGS = ["christmas lofi", "lofi christmas", "christmas hymns", "christmas carols instrumental"]


def _cap(s: str, n: int) -> str:
    return s if len(s) <= n else s[: n - 1].rstrip(" ,·&|-") + "…"


def track_title(h: dict) -> str:
    """e.g. 'Amazing Grace (Lofi Hymn) 🌙 Peaceful Christian Lofi for Prayer, Study & Sleep'"""
    name = h["title"]
    use = USES.get(h["theme"], "Prayer, Study & Sleep")
    if h["theme"] in ("christmas", "advent"):
        t = f"{name} (Lofi Christmas Hymn) 🎄 Peaceful Lofi for {use}"
    else:
        t = f"{name} (Lofi Hymn) 🌙 Peaceful Christian Lofi for {use}"
    if len(t) > 100:
        t = f"{name} (Lofi Hymn) 🌙 Christian Lofi for {use}"
    return _cap(t, 100)


def short_title(h: dict) -> str:
    return _cap(f"{h['title']}, but it's a cozy lofi hymn 🌙 #shorts #lofihymns #christianlofi", 100)


def _credit(h: dict) -> str:
    c = h.get("credit", "")
    return c.replace("  ", " ").strip()


def track_description(cfg: dict, h: dict, blurb: str, real_len: float, plays: int) -> str:
    use = USES.get(h["theme"], "prayer, study & sleep").lower()
    lines = [
        f"{h['title']} as a peaceful lofi hymn — soft Rhodes piano, warm bass and gentle beats for {use}.",
        "A new public-domain hymn reimagined on the porch every day. 🕯️",
        "",
        blurb.strip(),
        "",
    ]
    if plays > 1:
        lines.append("⏱️ Chapters")
        for i in range(plays):
            start = 0 if i == 0 else i * (real_len - 6.0)
            label = h["title"] if i == 0 else f"{h['title']} (play {i + 1})"
            lines.append(f"{video.fmt_ts(start)} {label}")
        lines.append("")
    if h.get("verse1"):
        lines += ["📖 Lyrics (verse 1, public domain)", h["verse1"], ""]
    lines += [f"🎵 About the hymn: {_credit(h)}",
              "",
              f"🎧 {cfg['brand']} — lofi hymns for prayer, study and sleep. Subscribe for a new one every day.",
              "",
              cfg["youtube"]["disclosure"],
              "",
              "#lofihymns #christianlofi #hymns"]
    return "\n".join(lines)[:4900]


def short_description(cfg: dict, h: dict) -> str:
    return (f"{h['title']} reimagined as a cozy lofi hymn. Full version on the channel 🌙\n\n"
            f"{cfg['youtube']['disclosure']}\n\n#shorts #lofihymns #christianlofi #hymns")


def track_tags(h: dict, extra: list[str]) -> list[str]:
    name = h["title"].split(" (")[0].replace("!", "").replace(",", "")
    tags = [name, f"{name} lofi", f"{name} instrumental", f"{name} hymn", f"{name} piano"]
    tags += XMAS_TAGS if h["theme"] in ("christmas", "advent") else []
    tags += BASE_TAGS + [t.lower() for t in extra]
    out, total = [], 0
    for t in dict.fromkeys(tags):  # YouTube allows ~500 characters of tags
        if total + len(t) + 2 > 480:
            break
        out.append(t)
        total += len(t) + 2
    return out


# ---------------------------------------------------------------- compilations

COMPILATIONS = {
    "sleep": {"title": "Lofi Hymns for Sleep 🌙 {dur} of Peaceful Christian Lofi to Rest & Pray",
              "hook": "Peaceful lofi hymns to fall asleep to: soft Rhodes, warm bass and gentle beats.",
              "scene": "the porch late at night, a single lantern glowing, rocking chair with a folded quilt, "
                       "a sky full of stars and fireflies, deep blue and amber tones"},
    "study": {"title": "Lofi Hymns for Study & Bible Reading 📖 {dur} of Christian Lofi for Focus",
              "hook": "Calm lofi hymns for studying, Bible reading and focused work.",
              "scene": "an old leather hymnal and a mug of coffee on a small table on the porch at golden hour, "
                       "warm string lights, soft focus mountains"},
    "sunday": {"title": "Sunday Morning Lofi Hymns ☀️ {dur} of Peaceful Christian Lofi for Quiet Time",
               "hook": "Slow Sunday-morning lofi hymns for quiet time, prayer and a second cup of coffee.",
               "scene": "the porch at sunrise, soft pink and gold sky over misty mountains, a distant white "
                        "country church steeple, dew on the railing"},
}


def dur_label(seconds: float) -> str:
    h = seconds / 3600
    if h >= 1.9:
        return f"{int(round(h))} Hours"
    if h >= 0.95:
        return "1 Hour"
    return f"{int(round(seconds / 60))} Minutes"


def compilation_title(theme: str, seconds: float, day: dt.date) -> str:
    t = COMPILATIONS[theme]["title"].format(dur=dur_label(seconds))
    if day.month == 12 and theme != "study":
        t = t.replace("Lofi Hymns", "Christmas Lofi Hymns", 1)
    return _cap(t, 100)


def compilation_description(cfg: dict, theme: str, chapters: list[tuple[float, str]], n_hymns: int) -> str:
    lines = [COMPILATIONS[theme]["hook"],
             f"{n_hymns} public-domain hymns reimagined as lofi, back to back. 🕯️", "", "⏱️ Tracklist"]
    lines += [f"{video.fmt_ts(s)} {name}" for s, name in chapters]
    lines += ["", f"🎧 {cfg['brand']} — a new lofi hymn every day. Subscribe and stay a while.", "",
              cfg["youtube"]["disclosure"], "", "#lofihymns #christianlofi #hymns"]
    return "\n".join(lines)[:4900]


def compilation_tags(theme: str) -> list[str]:
    t = {"sleep": ["hymns for sleep", "sleep music christian", "1 hour hymns", "lofi sleep"],
         "study": ["hymns for studying", "bible study music", "christian study music", "lofi study"],
         "sunday": ["sunday morning hymns", "quiet time music", "morning devotion music", "lofi morning"]}[theme]
    return list(dict.fromkeys(t + BASE_TAGS + ["lofi hymns mix", "hymn compilation", "1 hour lofi hymns"]))


# ================================================================ Still Chosen (original songs)

SONG_KIND = {
    "modern_worship": ("New Worship Song", "#worship"),
    "acoustic_worship": ("Acoustic Worship Song", "#acousticworship"),
    "country_gospel": ("Country Gospel Song", "#countrygospel"),
    "ccm_pop": ("New Christian Song", "#christianmusic"),
    "gospel_choir": ("Gospel Song", "#gospel"),
    "piano_ballad": ("Worship Ballad", "#worship"),
}

SONG_TAGS = ["new christian music", "christian songs", "worship songs", "new worship songs",
             "christian music with lyrics", "worship songs with lyrics", "praise and worship", "gospel music",
             f"christian music {dt.date.today().year}", "still chosen"]


# Still Chosen artist channel. Search data (vidIQ, Dec 2026): "christian country music" and "christian
# country songs" are searched and lightly contested, so the genre phrase leads the part after the song name.
# Big-name artists appear once, as a plain "For fans of" sentence in the description. They stay out of titles
# and tags: YouTube treats names of artists who aren't in the video as misleading metadata.
SC_KIND = {
    "Christian Country Song": {
        "fans": "Anne Wilson, Zach Williams and Brandon Lake", "hashtags": "#christiancountry #christianmusic #countrygospel",
        "tags": ["christian country songs", "christian country music", "country gospel songs", "country gospel music"]},
    "Worship Song": {
        "fans": "Elevation Worship, Maverick City Music, Bethel Music, Brandon Lake and Phil Wickham",
        "hashtags": "#worship #christianmusic #worshipsongs",
        "tags": ["worship songs", "worship songs with lyrics", "new worship songs", "praise and worship"]},
    "Christian Rap Song": {
        "fans": "NF, Lecrae and TobyMac", "hashtags": "#christianrap #christianmusic #christianhiphop",
        "tags": ["christian rap", "christian hip hop", "christian rap songs", "testimony rap"]},
    "Christian Rock Song": {
        "fans": "Skillet, Thousand Foot Krutch and Switchfoot", "hashtags": "#christianrock #christianmusic #rock",
        "tags": ["christian rock", "christian rock songs", "christian rock with lyrics", "new christian rock"]},
    "Christian Metal Song": {
        "fans": "Skillet, Demon Hunter and Stryper", "hashtags": "#christianmetal #christianrock #christianmusic",
        "tags": ["christian metal", "christian metal songs", "christian heavy metal", "christian rock"]},
}
SC_TAGS = ["christian music", "christian songs", "new christian music", "still chosen"]
ARTISTS = ["anne wilson", "zach williams", "brandon lake", "elevation", "maverick city", "lecrae", "tobymac", "nf",
           "bethel", "hillsong", "phil wickham", "crowder", "lauren daigle", "for king", "casting crowns", "forrest frank",
           "skillet", "thousand foot krutch", "switchfoot", "demon hunter", "stryper"]
HEAR_NEXT = ("Teach My Heart to Trust", "https://youtu.be/r-gNPZbOxbg")  # the channel's most-watched song


def _names_artist(text: str) -> bool:
    return any(re.search(rf"\b{re.escape(a)}\b", text.lower()) for a in ARTISTS)


def _sc(song: dict) -> tuple[str, dict]:
    kind = song.get("kind") if song.get("kind") in SC_KIND else "Worship Song"
    return kind, SC_KIND[kind]


def song_seo(song: dict) -> dict:
    """The song's search copy (written by the songwriter), with safe fallbacks for anything missing or off-spec."""
    raw = {k: " ".join(str(v).split()) for k, v in (song.get("seo") or {}).items() if v}
    kind, _ = _sc(song)
    theme = song.get("theme", "faith").split(":")[0]
    out = {"search_title": f"{kind} About Faith and Grace", "about": theme,
           "short_hook": song["title"], "thumb_text": song["title"],
           "question": "Which line spoke to you? Tell me in the comments."}
    bad = seo_problems(song)
    out.update({k: raw[k] for k in SEO_LIMITS if raw.get(k) and k not in bad})
    if "search_title" not in out or out["search_title"].endswith("About Faith and Grace"):
        t = f"{kind} About {_headline(out['about'])}"  # still says what the song is about
        if raw.get("about") and "about" not in bad and len(t) <= SEO_LIMITS["search_title"]:
            out["search_title"] = t
    return out


SEO_LIMITS = {"search_title": 64, "about": 90, "short_hook": 60, "thumb_text": 24, "question": 120}


def _headline(text: str) -> str:
    small = {"a", "an", "and", "at", "by", "for", "in", "of", "on", "the", "to", "with"}
    return " ".join(w if i and w in small else w[:1].upper() + w[1:] for i, w in enumerate(text.split()))


def seo_problems(song: dict) -> dict[str, str]:
    """{field: why it can't be used}. The genre words may sit anywhere in the search title, so
    "New Year Worship Song 2027" and "Prodigal Son Worship Song" are fine."""
    raw = {k: " ".join(str(v).split()) for k, v in (song.get("seo") or {}).items() if v}
    genre, out = _sc(song)[0].lower().removesuffix(" song"), {}
    for k, n in SEO_LIMITS.items():
        v = raw.get(k, "")
        if not v:
            continue
        if len(v) > n:
            out[k] = f"longer than {n} characters"
        elif _names_artist(v):
            out[k] = "names an artist"
        elif re.search(r"[<>#]", v):
            out[k] = "contains <, > or #"
        elif k == "search_title" and genre not in v.lower():
            out[k] = f"doesn't say \"{genre}\""
    return out


def song_title(song: dict, brand: str) -> str:
    kind = song.get("kind") or SONG_KIND.get(song.get("style"), ("New Christian Song", ""))[0]
    if song.get("persona") == "still_chosen":  # "Song | Genre + who it's for (Lyrics)"
        base = f"{song['title']} | {song_seo(song)['search_title']}"
        for t in (f"{base} (Lyrics)" if not base.endswith(")") else base, base, f"{song['title']} | {kind}"):
            if len(t) <= 90:
                return t
    for t in (f"{song['title']} (Lyric Video) | {kind} – {brand}", f"{song['title']} (Lyric Video) | {kind}",
              f"{song['title']} | {kind}"):
        if len(t) <= 100:
            return t
    return _cap(song["title"], 100)


def song_short_title(song: dict) -> str:
    tag = SONG_KIND.get(song.get("style"), ("", "#christianmusic"))[1]
    if song.get("persona") == "still_chosen":
        _, k = _sc(song)
        hook, tag1 = song_seo(song)["short_hook"], k["hashtags"].split()[0]
        named = f"{hook} 🙏 {song['title']} {tag1} #shorts"  # the song's name lets people search for the full version
        if len(named) <= 100 and hook.lower() != song["title"].lower():
            return named
        return _cap(f"{hook} 🙏 {tag1} #shorts", 100)
    return _cap(f"{song['title']} 🙏 new worship song #shorts {tag} #christianmusic", 100)


def _fans(k: dict, brand: str) -> str:
    return f"🎧 For fans of {k['fans']}. Music by {brand}, not affiliated with these artists."


def song_chapters(sections: list[dict]) -> list[tuple[float, str]]:
    """YouTube chapters: first at 0:00, each at least 10 s long."""
    chapters: list[tuple[float, str]] = []
    for c in sections:
        if not chapters:
            chapters.append((0.0, c["name"]))
        elif c["start"] - chapters[-1][0] < 10:
            chapters[-1] = (chapters[-1][0], f"{chapters[-1][1]} & {c['name']}")
        else:
            chapters.append((c["start"], c["name"]))
    return chapters


def song_description(cfg: dict, song: dict, lyrics: str, chapters: list[tuple[float, str]],
                     hear_next: tuple[str, str] | None = None, playlist: str | None = None) -> str:
    """hear_next: (title, link) of another song to play. playlist: link that keeps playing all the new songs."""
    after = hear_next or HEAR_NEXT
    brand = cfg["brand"]
    sc = song.get("persona") == "still_chosen"
    if sc:
        kind, k = _sc(song)
        x = song_seo(song)
        noun = {"Christian Country Song": "Christian country song", "Worship Song": "worship song",
                "Christian Rap Song": "Christian rap song", "Christian Rock Song": "Christian rock song",
                "Christian Metal Song": "Christian metal song"}[kind]
        what = "a big new arrangement of the classic hymn, a" if song.get("hymn_credit") else "an original"
        lines = [f"\"{song['title']}\" is {what} {noun} about {x['about']}, inspired by {song['scripture']}.",
                 _fans(k, brand), "", song.get("description", "").strip(), "",
                 f"💬 {x['question']}",
                 *([f"▶️ Keep worshiping, all the new songs in one playlist: {playlist}"] if playlist else []),
                 f"🎵 Hear next: {after[0]} {after[1]}",
                 "🔔 Subscribe for new songs: https://www.youtube.com/@StillChosenMedia", ""]
        hashtags = k["hashtags"]
    else:
        kind2 = SONG_KIND.get(song.get("style"), ("New Christian Song", "#christianmusic"))
        label = song.get("style_label", "worship song")
        label = label if label.endswith(("anthem", "ballad", "song")) else f"{label} song"
        lines = [f"\"{song['title']}\" — a new original {label} about "
                 f"{song.get('theme', 'faith')}, inspired by {song['scripture']}.",
                 f"Lyrics below 👇 · A new worship song every weekday from {brand}.", "",
                 song.get("description", "").strip(), "", "🔔 Subscribe for more songs like this.", ""]
        hashtags = f"#worship #christianmusic {kind2[1] if kind2[1] not in ('#worship', '#christianmusic') else '#newmusic'}"
    lines += ["📖 Lyrics", lyrics, ""]
    if len(chapters) >= 3:
        lines.append("⏱️ Song sections")
        lines += [f"{video.fmt_ts(s)} {name}" for s, name in chapters]
        lines.append("")
    tail = "\n".join([f"🎵 {brand} · {song['scripture']}", *_made(cfg, song), "", hashtags])
    return "\n".join(lines)[:4890 - len(tail)].rstrip() + "\n\n" + tail


def _made(cfg: dict, song: dict) -> list[str]:
    """How the song was made; public-domain hymns name their writers instead of claiming to be original."""
    if song.get("hymn_credit"):
        return [f"{song['hymn_credit']} (public domain). New arrangement by {cfg['brand']}, "
                "produced with AI-assisted music tools."]
    return [cfg["youtube"]["song_disclosure"]]


def song_short_description(cfg: dict, song: dict) -> str:
    if song.get("persona") == "still_chosen":
        kind, k = _sc(song)
        x = song_seo(song)
        return (f"\"{song['title']}\" by {cfg['brand']}: {'the classic hymn, new and bigger,' if song.get('hymn_credit') else 'an original song'} about {x['about']} ({song['scripture']}).\n"
                f"{_fans(k, cfg['brand'])}\n\n▶️ Full song with lyrics: \"{song['title']}\" on the {cfg['brand']} channel.\n💬 {x['question']}\n\n"
                f"{chr(10).join(_made(cfg, song))}\n\n{k['hashtags']}")
    return (f"\"{song['title']}\" — full lyric video on the channel 🙏 ({song['scripture']})\n\n"
            f"{cfg['youtube']['song_disclosure']}\n\n#shorts #worship #christianmusic")


def song_tags(song: dict) -> list[str]:
    t = song["title"].lower().replace(",", "")
    if song.get("persona") == "still_chosen":
        _, k = _sc(song)
        tags = [t, f"{t} still chosen", f"{t} lyrics"] + k["tags"] + [song["scripture"].lower()] + SC_TAGS + \
               [x for x in song.get("tags", []) if not _names_artist(x)]
    else:
        kind = SONG_KIND.get(song.get("style"), ("new christian song", ""))[0].lower()
        tags = [t, f"{t} lyrics", f"{t} song", kind, f"songs about {song.get('theme', 'faith')}",
                song["scripture"].lower()] + SONG_TAGS + list(song.get("tags", []))
    out, total = [], 0
    for x in dict.fromkeys(tags):
        if total + len(x) + 2 > 480:
            break
        out.append(x)
        total += len(x) + 2
    return out


SONG_COMPILATIONS = {
    "sleep": {"title": "Peaceful Worship Songs for Prayer 🕯️ {dur} of Calm Christian Music",
              "hook": "Calm, prayerful worship songs for quiet time, prayer and winding down.",
              "label": "Peaceful Worship Songs",
              "scene": "the porch late at night, a single lantern glowing on an open Bible, rocking chair with a quilt, "
                       "stars and fireflies over dark mountains, deep blue and amber tones"},
    "study": {"title": "Morning Worship ☀️ {dur} of Uplifting New Christian Songs",
              "hook": "Uplifting new Christian songs to start the day with coffee, prayer and praise.",
              "label": "Morning Worship",
              "scene": "sunrise over misty North Georgia mountains from the porch, coffee mug on the railing, "
                       "golden light, dew on the grass"},
    "sunday": {"title": "Sunday Worship Songs 🙏 {dur} of New Christian Worship Music",
               "hook": "A Sunday playlist of brand-new worship songs, back to back.",
               "label": "Sunday Worship Songs",
               "scene": "a small white country church with its doors open on a Sunday morning, seen from a porch "
                        "across the valley, soft sun and autumn trees"},
}


def song_compilation_title(theme: str, seconds: float) -> str:
    return _cap(SONG_COMPILATIONS[theme]["title"].format(dur=dur_label(seconds)), 100)


def song_compilation_description(cfg: dict, theme: str, chapters: list[tuple[float, str]], n: int) -> str:
    lines = [SONG_COMPILATIONS[theme]["hook"], f"{n} original songs from {cfg['brand']}. 🙏", "", "⏱️ Tracklist"]
    lines += [f"{video.fmt_ts(s)} {name}" for s, name in chapters]
    lines += ["", f"🔔 Subscribe for a new worship song every day.", "", cfg["youtube"]["song_disclosure"], "",
              "#worship #christianmusic #worshipsongs"]
    return "\n".join(lines)[:4900]


def week_description(cfg: dict, chapters: list[tuple[float, str]], label: str, playlist: str | None = None) -> str:
    lines = [f"All {len(chapters)} new worship songs from this week in one playlist, with lyrics ({label}).",
             "Put it on for prayer, the drive, or Sunday morning. 🙏",
             _fans(SC_KIND["Worship Song"], cfg["brand"]), "",
             *([f"▶️ All the new songs: {playlist}", ""] if playlist else []), "⏱️ Songs"]
    lines += [f"{video.fmt_ts(s)} {name}" for s, name in chapters]
    lines += ["", "🔔 Subscribe for a new worship song Monday through Friday.", "", cfg["youtube"]["song_disclosure"],
              "", "#worship #christianmusic #worshipsongs"]
    return "\n".join(lines)[:4900]


def week_tags() -> list[str]:
    return list(dict.fromkeys(["worship playlist", "new worship songs", "worship songs with lyrics",
                               "sunday worship songs"] + SONG_TAGS))


def song_compilation_tags(theme: str) -> list[str]:
    extra = {"sleep": ["peaceful worship songs", "prayer music", "calm christian music"],
             "study": ["morning worship songs", "uplifting christian songs", "morning devotion music"],
             "sunday": ["sunday worship songs", "worship playlist", "church songs"]}[theme]
    return list(dict.fromkeys(extra + SONG_TAGS + ["worship songs playlist", "1 hour worship songs"]))
