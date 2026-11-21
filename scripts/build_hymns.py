"""Builds stillchosen/data/hymns.json from the Open Hymnal Project (public-domain SATB scores).

  git clone --depth 1 https://github.com/mzealey/openhymnal /tmp/openhymnal
  python scripts/build_hymns.py /tmp/openhymnal/Complete

Only runs when you want to add hymns; the daily pipeline just reads the JSON.
Every hymn here is checked: all dated words/music/setting must be 1930 or earlier
(U.S. public domain), unless the arranger explicitly released the setting to the public domain.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import music21 as m

# dir, file hint (tune), search-friendly title, theme, season
CURATED = [
    ("Amazing_Grace", None, "Amazing Grace", "grace", None),
    ("It_Is_Well_With_My_Soul", None, "It Is Well With My Soul", "peace", None),
    ("Be_Thou_My_Vision", None, "Be Thou My Vision", "devotion", None),
    ("Come_Thou_Fount", None, "Come Thou Fount of Every Blessing", "devotion", None),
    ("Holy_Holy_Holy", None, "Holy, Holy, Holy", "worship", None),
    ("Blessed_Assurance", None, "Blessed Assurance", "joy", None),
    ("Rock_of_Ages", None, "Rock of Ages", "grace", None),
    ("What_A_Friend_We_Have_In_Jesus", None, "What a Friend We Have in Jesus", "prayer", None),
    ("Nearer_My_God_To_Thee", None, "Nearer, My God, to Thee", "peace", None),
    ("Abide_With_Me", None, "Abide With Me", "evening", None),
    ("How_Firm_A_Foundation", None, "How Firm a Foundation", "trust", None),
    ("Jesus_Loves_Me", None, "Jesus Loves Me", "childlike", None),
    ("Crown_Him_With_Many_Crowns", None, "Crown Him With Many Crowns", "worship", None),
    ("Joyful_Joyful_We_Adore_Thee", None, "Joyful, Joyful, We Adore Thee", "joy", None),
    ("The_Old_Rugged_Cross", None, "The Old Rugged Cross", "cross", None),
    ("When_I_Survey_The_Wondrous_Cross", "Hamburg", "When I Survey the Wondrous Cross", "cross", None),
    ("Be_Still_My_Soul", None, "Be Still, My Soul", "peace", None),
    ("I_Need_Thee_Every_Hour", None, "I Need Thee Every Hour", "prayer", None),
    ("A_Mighty_Fortress_Is_Our_God", "Isorhythmic", "A Mighty Fortress Is Our God", "trust", None),
    ("All_Hail_The_Power_Of_Jesus_Name", None, "All Hail the Power of Jesus' Name", "worship", None),
    ("All_Creatures_Of_Our_God_And_King", None, "All Creatures of Our God and King", "creation", None),
    ("Beautiful_Savior", None, "Fairest Lord Jesus (Beautiful Savior)", "devotion", None),
    ("Immortal_Invisible_God_Only_Wise", None, "Immortal, Invisible, God Only Wise", "worship", None),
    ("Now_Thank_We_All_Our_God", None, "Now Thank We All Our God", "thanks", None),
    ("Praise_To_The_Lord_The_Almighty", None, "Praise to the Lord, the Almighty", "worship", None),
    ("Savior_Like_A_Shepherd_Lead_Us", None, "Savior, Like a Shepherd Lead Us", "trust", None),
    ("The_Love_Of_God", None, "The Love of God", "grace", None),
    ("To_God_Be_the_Glory", None, "To God Be the Glory", "joy", None),
    ("We_Gather_Together", None, "We Gather Together", "thanks", "thanksgiving"),
    ("When_the_Roll_is_Called_Up_Yonder", None, "When the Roll Is Called Up Yonder", "heaven", None),
    ("Whiter_Than_Snow", None, "Whiter Than Snow", "grace", None),
    ("Pass_Me_Not_O_Gentle_Savior", None, "Pass Me Not, O Gentle Savior", "prayer", None),
    ("Take_My_Life_And_Let_It_Be", None, "Take My Life and Let It Be", "devotion", None),
    ("The_Churchs_One_Foundation", None, "The Church's One Foundation", "trust", None),
    ("Guide_Me_O_Thou_Great_Jehovah", None, "Guide Me, O Thou Great Jehovah", "trust", None),
    ("My_Saviors_Love", None, "I Stand Amazed (My Savior's Love)", "grace", None),
    ("Holy_God_We_Praise_Thy_Name", None, "Holy God, We Praise Thy Name", "worship", None),
    ("O_For_A_Thousand_Tongues", None, "O for a Thousand Tongues to Sing", "joy", None),
    ("My_Faith_Looks_Up_To_Thee", None, "My Faith Looks Up to Thee", "trust", None),
    ("Faith_Of_Our_Fathers", None, "Faith of Our Fathers", "trust", None),
    ("Hallelujah_What_a_Savior", None, "Hallelujah! What a Savior", "cross", None),
    ("Our_God_Our_Help_In_Ages_Past", None, "O God, Our Help in Ages Past", "trust", None),
    ("For_The_Beauty_Of_The_Earth", None, "For the Beauty of the Earth", "thanks", None),
    ("More_Love_To_Thee", None, "More Love to Thee, O Christ", "devotion", None),
    ("Silent_Night", None, "Silent Night", "christmas", "christmas"),
    ("O_Come_All_Ye_Faithful", None, "O Come, All Ye Faithful", "christmas", "christmas"),
    ("O_Come_O_Come_Emmanuel", None, "O Come, O Come, Emmanuel", "advent", "christmas"),
    ("Joy_To_The_World", None, "Joy to the World", "christmas", "christmas"),
    ("Hark_The_Herald_Angels_Sing", None, "Hark! The Herald Angels Sing", "christmas", "christmas"),
    ("Away_In_A_Manger", None, "Away in a Manger", "christmas", "christmas"),
    ("O_Little_Town_Of_Bethlehem", None, "O Little Town of Bethlehem", "christmas", "christmas"),
    ("What_Child_Is_This", None, "What Child Is This", "christmas", "christmas"),
    ("The_First_Noel", None, "The First Noel", "christmas", "christmas"),
    ("Angels_We_Have_Heard_On_High", None, "Angels We Have Heard on High", "christmas", "christmas"),
    ("God_Rest_Ye_Merry_Gentlemen", None, "God Rest Ye Merry, Gentlemen", "christmas", "christmas"),
    ("Angels_From_The_Realms_Of_Glory", None, "Angels from the Realms of Glory", "christmas", "christmas"),
    ("Of_The_Fathers_Love_Begotten", None, "Of the Father's Love Begotten", "christmas", "christmas"),
]

PD_CUTOFF = 1930


def read(path: Path) -> list[str]:
    return path.read_text(encoding="latin-1").splitlines()


def credits(lines: list[str]) -> tuple[str, list[int], bool]:
    c = " ".join(l[2:].strip() for l in lines if l.startswith("C:"))
    dated = re.sub(r"Open Hymnal Project,\s*\d{4}\s*(Revision|Edition)", "", c)
    dated = re.sub(r"released to the public domain.*$", "", dated, flags=re.I)
    years = [int(y) for y in re.findall(r"\b(1[0-9]{3}|20[0-9]{2})\b", dated)]
    released = "released to the public domain" in c.lower()
    c = re.sub(r"\s*copyright:.*$", "", c).strip()
    return c, years, released


def split_voices(lines: list[str]) -> tuple[list[str], dict[str, list[str]], list[str], list[list[str]]]:
    header, voices, verse1, groups = [], {}, [], []
    cur, inbody, want_lyric = None, False, False
    for ln in lines:
        if ln.startswith("w:"):
            if cur == "S1V1" and groups:
                groups[-1].append(ln[2:].strip())
            if want_lyric:
                verse1.append(ln[2:].strip())
                want_lyric = False
            continue
        if ln.startswith("%") or ln.startswith("W:"):
            continue
        if not inbody:
            if re.match(r"^(X|T|M|L):", ln):
                header.append(ln.split("%")[0].strip())
            if ln.startswith("K:"):
                header.append(ln.split("%")[0].strip())
                inbody = True
            continue
        mm = re.match(r"^\[V:\s*(\S+?)\]\s*(.*)$", ln)
        if mm:
            cur = mm.group(1)
            voices.setdefault(cur, []).append(mm.group(2))
            want_lyric = cur == "S1V1"
            if cur == "S1V1":
                groups.append([])
            continue
        if ln.startswith("V:"):
            cur = ln[2:].split()[0]
            continue
        if re.match(r"^[A-Za-z]:", ln):
            if ln.startswith(("K:", "M:")) and cur:
                voices.setdefault(cur, []).append("[" + ln.split("%")[0].strip() + "]")
            continue
        if cur and ln.strip():
            voices[cur].append(ln)
    return header, voices, verse1, groups


def _tokens(wl: str) -> list[str]:
    wl = re.sub(r"^\s*\d+\.\s*~?", "", wl)
    wl = wl.replace("\\-", "\u2011")
    out = []
    for tok in wl.split():
        if tok == "|":
            continue
        # "A-maz-ing" written without spaces still means three syllables
        held = len(tok) - len(tok.rstrip("_"))  # "cious_" = syllable, then held over the next note
        tok = tok.rstrip("_")
        parts = re.findall(r"[^-]+-|[^-]+$|-", tok) if tok else []
        out.extend(p for p in parts if p)
        out.extend(["_"] * held)
    return out


def aligned_verses(groups: list[list[str]], n_notes: int) -> list[list[str | None]]:
    """Per verse, one entry per soprano note: the syllable sung there ('-' suffix = word continues),
    or None where the previous syllable is held (ABC '*' or '_')."""
    n_verses = max((len(g) for g in groups), default=0)
    verses = []
    for k in range(n_verses):
        toks = []
        for g in groups:
            if not g:
                return verses
            toks += _tokens(g[k] if k < len(g) else g[0])  # refrain lines are written once
        out = [None if t in ("*", "_") else t.replace("~", " ").replace("_", "").replace("\\", "") for t in toks]
        if len(out) != n_notes or not any(out):
            break
        verses.append(out)
    return verses


def lyric_text(wlines: list[str]) -> str:
    words, buf = [], ""
    for wl in wlines:
        wl = re.sub(r"^\s*\d+\.\s*~?", "", wl)
        for tok in wl.split():
            if tok in ("*", "_", "|"):
                continue
            tok = tok.replace("~", " ").replace("_", "")
            if tok.endswith("-"):
                buf += tok[:-1]
                continue
            buf += tok
            words.append(buf)
            buf = ""
    text = " ".join(words)
    text = re.sub(r"\s+([,.;:!?])", r"\1", text)
    text = re.sub(r"\\", "", text)
    lines = re.split(r"(?<=[,;:.!?])\s+(?=[A-Z'\"])", text)
    out, cur = [], ""
    for part in lines:  # pair short clauses so lines read like a hymnal
        cur = f"{cur} {part}".strip()
        if len(cur) > 28 or part.endswith((".", "!", "?", ";")):
            out.append(cur)
            cur = ""
    if cur:
        out.append(cur)
    return "\n".join(out)


def parse_voice(header: list[str], body_lines: list[str]):
    body = "\n".join(re.sub(r"![^!]*!", "", l).split("%")[0] for l in body_lines)
    body = re.sub(r'"[^"]*"', "", body)
    body = re.sub(r"\[Q:[^\]]*\]", "", body)
    return m.converter.parse("\n".join(header) + "\n" + body, format="abc")


def notes_of(s, top_only: bool = False) -> list[list[float]]:
    out = []
    flat = s.flatten().stripTies()
    for n in flat.notes:
        pitches = [p.midi for p in (n.pitches if n.isChord else [n.pitch])]
        if top_only:  # a divided melody line: the top note is the tune
            pitches = [max(pitches)]
        for p in pitches:
            out.append([round(float(n.offset), 4), round(float(n.quarterLength), 4), p])
    return out


def main(root: Path) -> None:
    hymns, skipped = [], []
    for d, hint, title, theme, season in CURATED:
        files = sorted((root / d).glob("*.abc"))
        if hint:
            files = [f for f in files if hint.lower() in f.name.lower()]
        if not files:
            skipped.append((d, "missing"))
            continue
        lines = read(files[0])
        credit, years, released = credits(lines)
        setting_years = years
        if released:  # modern arranger dedicated the setting to the public domain
            setting_years = [y for y in years if y <= PD_CUTOFF]
        if any(y > PD_CUTOFF for y in setting_years):
            skipped.append((d, f"dated after {PD_CUTOFF}: {[y for y in years if y > PD_CUTOFF]}"))
            continue
        header, voices, verse1, groups = split_voices(lines)
        meter = next((h[2:].strip() for h in header if h.startswith("M:")), "none")
        if meter not in ("4/4", "2/2", "2/4", "3/4", "6/8", "6/4", "C", "C|"):
            skipped.append((d, f"meter {meter}"))
            continue
        names = [v for v in ("S1V1", "S1V2", "S2V1", "S2V2") if v in voices]
        if len(names) != 4:
            skipped.append((d, f"voices {list(voices)}"))
            continue
        parsed = [parse_voice(header, voices[v]) for v in names]
        parts = [notes_of(p, top_only=(i == 0)) for i, p in enumerate(parsed)]
        total = max(max(o + q for o, q, _ in p) for p in parts)
        measures = parsed[0].recurse().getElementsByClass("Measure")
        bar = {"4/4": 4, "C": 4, "2/2": 4, "C|": 4, "2/4": 2, "3/4": 3, "6/8": 3, "6/4": 6}[meter]
        first = float(measures[0].duration.quarterLength) if len(measures) else bar
        pickup = first if 0 < first < bar else 0.0
        key = parsed[0].analyze("key")
        mel = [p for _, _, p in parts[0]]
        raw = list(parsed[0].flatten().notes)  # lyrics align to every written note, tied ones included
        starts = [not (n.tie is not None and n.tie.type in ("stop", "continue")) for n in raw]
        verses = aligned_verses(groups, len(raw)) if sum(starts) == len(parts[0]) else []
        verses = [[syl for syl, st in zip(v, starts) if st] for v in verses]
        # refrain pickups ("It is well…") are often written only under verse 1; later verses show '*' there
        for v in verses[1:]:
            filling = False
            for i, syl in enumerate(v):
                if syl is None and verses[0][i] is not None:
                    prev = next((x for x in reversed(v[:i]) if x), "")
                    if filling or prev.rstrip().endswith((".", "!", "?", ";")):
                        v[i] = verses[0][i]
                        filling = True
                        continue
                filling = False
        hymns.append({
            "id": d.lower(), "title": title, "theme": theme, "season": season,
            "tune": (re.search(r"Music(?: and Setting)?:\s*'([^']+)'", credit) or [None, ""])[1],
            "credit": credit, "meter": meter, "bar": bar, "pickup": pickup,
            "key": f"{key.tonic.name} {key.mode}", "length": total,
            "range": [min(mel), max(mel)],
            "voices": {"soprano": parts[0], "alto": parts[1], "tenor": parts[2], "bass": parts[3]},
            "verse1": lyric_text(verse1),
            "sung": verses,
        })
        print(f"ok   {title:42s} {meter:4s} pickup={pickup} beats={total} key={key} sung_verses={len(verses)}")
    for d, why in skipped:
        print(f"skip {d}: {why}")
    out = Path(__file__).resolve().parent.parent / "stillchosen" / "data" / "hymns.json"
    out.write_text(json.dumps({"source": "Open Hymnal Project (public domain), openhymnal.org",
                               "hymns": hymns}, separators=(",", ":"), ensure_ascii=False))
    print(f"\n{len(hymns)} hymns -> {out} ({out.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
