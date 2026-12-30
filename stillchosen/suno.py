"""Weekday worship songs made in Suno: bring a finished, hand-picked song in, line up its lyrics, and book its day.

The song is made and downloaded outside this repo (Suno has no key here). suno.yml receives the words and a
temporary download link; this module stores the audio and art, times each lyric line and saves the track as
"scheduled". pipeline.drip() posts it on its day. Everything here runs free on GitHub.
"""
from __future__ import annotations

import datetime as dt
import difflib
import re
import subprocess
import tempfile
from pathlib import Path

from . import art, seo, slack, songs, video
from . import state as st
from .storage import get_storage


def _norm(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower().replace("'", "").replace("\u2019", ""))


def hear(audio: Path) -> list[tuple[str, float, float]]:
    """Every sung word with its start and end, heard by an open speech model on this machine."""
    import numpy as np
    from faster_whisper import WhisperModel
    model = WhisperModel("small.en", device="cpu", compute_type="int8")
    pcm = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(audio), "-ac", "1", "-ar", "16000", "-f", "f32le", "-"],
                         check=True, capture_output=True).stdout  # decoding here avoids a clash with newer PyAV
    segments, _ = model.transcribe(np.frombuffer(pcm, dtype=np.float32), word_timestamps=True, vad_filter=False,
                                   condition_on_previous_text=False)
    return [(w.word, w.start, w.end) for s in segments for w in s.words]


def line_times(sections: list[dict], heard: list[tuple[str, float, float]], total: float) -> list[list[float]] | None:
    """[start, end] for every lyric line, or None if too little was recognised to trust."""
    lines = [x for s in sections for x in s.get("lines", [])]
    want = [(w, i) for i, x in enumerate(lines) for w in _norm(x)]
    got = [(w, a, b) for word, a, b in heard for w in _norm(word)]
    match = difflib.SequenceMatcher(None, [w for w, _ in want], [w for w, _, _ in got], autojunk=False)
    times: list[list[float] | None] = [None] * len(lines)
    for block in match.get_matching_blocks():
        for k in range(block.size):
            i, (_, a, b) = want[block.a + k][1], got[block.b + k]
            times[i] = [a, b] if times[i] is None else [times[i][0], max(times[i][1], b)]
    known = [i for i, t in enumerate(times) if t]
    if len(known) < 0.6 * len(lines):
        return None
    for i, t in enumerate(times):  # share the gap between the lines on either side
        if t is None:
            before = max((k for k in known if k < i), default=None)
            after = min((k for k in known if k > i), default=None)
            a = times[before][1] if before is not None else max(0.0, times[after][0] - 5.0 * (after - i))
            b = times[after][0] if after is not None else min(total, a + 5.0 * (len(lines) - i))
            n = (after if after is not None else len(lines)) - i
            times[i] = [a, a + min(5.0, max(0.1, 0.8 * (b - a) / n))]
            known.append(i)
    return times


def build_chunks(sections: list[dict], times: list[list[float]] | None, total: float) -> list[dict]:
    """Back-to-back sections covering the whole song, with instrumental stretches of their own."""
    sung = [s for s in sections if s.get("lines")]
    if times is None:  # no usable timing: spread the words by length
        lines = [x for s in sung for x in s["lines"]]
        clock, span = total * 0.05, total * 0.9 / (sum(len(x) for x in lines) or 1)
        times = []
        for x in lines:
            times.append([clock, clock + len(x) * span])
            clock += len(x) * span
    out, i, clock = [], 0, 0.0
    for s in sung:
        t = times[i:i + len(s["lines"])]
        i += len(s["lines"])
        start = max(clock, t[0][0] - 0.3)
        if start - clock > 8 or not out:
            if start > 0:
                out.append({"start": clock, "name": "Instrumental" if out else "Intro", "lines": []})
        else:
            start = clock
        out.append({"start": start, "name": s["name"], "lines": s["lines"], "line_times": t})
        clock = min(total, t[-1][1] + 1.0)
    for a, b in zip(out, out[1:]):
        a["end"] = b["start"]
    out[-1]["end"] = total
    return [{**c, "start": round(c["start"], 3), "end": round(c["end"], 3)} for c in out]


def fade_out(audio: Path, at: float) -> None:
    out = audio.with_name("faded.mp3")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(audio), "-af",
                    f"volume='if(lt(t,{at}),1,if(lt(t,{at}+4),pow(10,-(t-{at})/4*0.85),"
                    f"0.141*max(0,1-(t-{at}-4)/4.8)))':eval=frame,atrim=0:{at + 9}",
                    "-b:a", "320k", str(out)], check=True)
    out.replace(audio)


def levels(audio: Path) -> list[float]:
    """Loudness (dB) of each second."""
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(audio), "-ac", "1", "-ar", "8000", "-f", "s16le", "-"],
                         check=True, capture_output=True).stdout
    x = np.frombuffer(raw, dtype=np.int16).astype(float) / 32768
    return [round(float(10 * np.log10((x[i:i + 8000] ** 2).mean() + 1e-9)), 1) for i in range(0, len(x) - 4000, 8000)]


def swell_after(audio: Path, last: list | tuple, words: list, total: float) -> float | None:
    """Where to start easing out, if the music gets clearly louder once the singing is over; None if it ends well."""
    lv = levels(audio)
    done = max(last[1], max((w[2] for w in words if w[2] <= total), default=0))
    sung = lv[int(last[0]):int(last[1]) + 1]
    tail = lv[int(done) + 2:]
    print(f"[suno] singing ends at {done:.0f}s of {total:.0f}s; last line {sung}; after it {tail}")
    if not sung or len(tail) < 3 or max(tail) < sum(sung) / len(sung) + 4:
        return None
    print(f"[suno] the music swells after the last line: easing it out from {done + 1:.0f}s")
    return round(done + 1, 1)


def add(cfg: dict, song: dict, audio_url: str, day: str, fetch=None, listen=hear) -> dict:
    """Store the picked song and book it for `day` (YYYY-MM-DD)."""
    if dt.date.fromisoformat(day).weekday() > 4 and cfg["backlog"].get("weekdays_only"):
        raise RuntimeError(f"{day} is a weekend: songs post Monday to Friday")
    songs._validate(song)
    state = st.load()
    done = next((t for t in state["tracks"] if t.get("suno_id") == song["suno_id"]), None)
    place = None
    if done and song.pop("redo", False) and done["status"] == "scheduled":  # same song, better ending or timings
        day = done["publish_on"]
        place = state["tracks"].index(done)  # keep its spot, so playlists and kits stay in order
        state["tracks"].remove(done)
    elif done:
        print(f"[suno] {song['title']} is already in ({done['status']})")
        return done
    if any(t["id"] == f"{day}-w" or (t.get("maker") == "suno" and t.get("publish_on") == day) for t in state["tracks"]):
        raise RuntimeError(f"{day} already has a song")
    P = songs.persona(cfg)
    for k, why in seo.seo_problems(song).items():
        print(f"[suno] WARNING seo.{k} won't be used ({why}): {song['seo'][k]!r}")
    style = song.setdefault("style", "arena_build")
    song.setdefault("style_label", P.STYLES[style]["label"])
    song.setdefault("kind", P.STYLES[style].get("kind"))
    song.setdefault("voice", "male worship leader")
    song.update({"persona": P.NAME, "art_style": P.ART_STYLE, "maker": "suno"})
    song["tags"] = [str(t).lower()[:30] for t in song.get("tags", [])][:10]
    tid = f"{day}-w"
    tag = done["tag"] if place is not None else f"track-{tid}"
    if place is None and any(t.get("tag") == tag for t in state["tracks"]):
        tag += "2"  # a song that was moved to another day keeps its files under its first date
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        (fetch or _fetch)(audio_url, tmp / "audio.mp3")
        total = video.duration(tmp / "audio.mp3")
        if not 90 <= total <= 480:
            raise RuntimeError(f"the audio is {total:.0f} seconds long, which doesn't look like a full song")
        fade = song.pop("fade_from", None)
        given = song.pop("line_times", None)
        if given and len(given) != sum(len(s["lines"]) for s in song["sections"]):
            raise RuntimeError("line_times needs one [start, end] for every lyric line")
        try:
            words = None if given and fade else [] if given else listen(tmp / "audio.mp3")
            times = given or line_times(song["sections"], words, total)
            if times and (words or given) and fade is None:
                known = {w for s in song["sections"] for x in s["lines"] for w in _norm(x)}  # ignore misheard noise
                fade = swell_after(tmp / "audio.mp3", times[-1], [w for w in words if set(_norm(w[0])) & known], total)
        except Exception as e:  # captions are then spread evenly; never lose the song over them
            print(f"[suno] lyric timing failed: {e!r}")
            times = None
        print(f"[suno] lyric lines timed from the audio: {bool(times)}")
        if fade:  # Suno sometimes swells or restarts after the last line: ease it out over nine seconds
            fade_out(tmp / "audio.mp3", fade)
            total = min(total, fade + 9)
        song["chunks"] = build_chunks(song["sections"], times, total)
        image = art.generate(cfg, {"art_scene": song["art_scene"], "title": song["title"]}, tmp / "art.png")
        (tmp / "concept.json").write_text(songs.json_safe(song), encoding="utf-8")
        files = [tmp / "audio.mp3", image, tmp / "concept.json"]
        if place is None:
            get_storage().put(tag, files, title=f"{song['title']} ({tid})")
        else:
            get_storage().add(tag, files)  # overwrites the first copy
    track = {"id": tid, "kind": "track", "series": "songs", "date": day, "publish_on": day, "status": "scheduled",
             "title": song["title"], "song": song, "song_style": style, "song_voice": song["voice"],
             "song_theme": song.get("theme", "worship"), "seconds": round(total, 1), "vocal": True,
             "tag": tag, "slack_ts": "", "attempt": 0, "maker": "suno", "suno_id": song["suno_id"],
             "lyrics_timed": bool(times), "created_at": dt.datetime.utcnow().isoformat() + "Z"}
    state["tracks"].insert(len(state["tracks"]) if place is None else place, track)
    st.save(state)
    return track


def _fetch(url: str, out: Path) -> None:
    import requests
    if not url.startswith("https://"):
        raise RuntimeError("the download link must start with https://")
    r = requests.get(url, timeout=180)
    r.raise_for_status()
    out.write_bytes(r.content)


def week_label(monday: dt.date) -> str:
    friday = monday + dt.timedelta(days=4)
    end = f"{friday.day}" if friday.month == monday.month else f"{friday:%b} {friday.day}"
    return f"{monday:%b} {monday.day}-{end}, {friday.year}"


def all_songs_playlist(cfg: dict, state: dict) -> str | None:
    """One lasting playlist of every new-style song, linked from each description so listening carries on.
    Returns the link; None if YouTube can't make it right now."""
    from . import youtube
    ready = [t for t in state["tracks"] if t.get("maker") == "suno" and t.get("youtube_id")]
    entry = state.setdefault("all_songs", {})
    try:
        if not entry.get("id"):
            entry["id"] = youtube.create_playlist(
                cfg, f"Worship Songs with Lyrics | New Worship Music by {cfg['brand']}",
                f"Every new worship song from {cfg['brand']}, with lyrics. Songs that start as a whisper and end with "
                "the whole room singing. New songs Monday through Friday.")
            entry["added"] = []
            st.save(state)
        missing = [t for t in sorted(ready, key=lambda t: t["publish_on"]) if t["youtube_id"] not in entry["added"]]
        there = youtube.playlist_videos(entry["id"]) if missing else []  # YouTube can add a song and still report an error
        for t in missing:
            try:
                if t["youtube_id"] not in there:
                    youtube.add_to_playlist(cfg, entry["id"], t["youtube_id"])
                entry["added"].append(t["youtube_id"])
                st.save(state)
            except Exception as e:  # noqa: BLE001 - one refusal doesn't stop the rest; a later run tries it again
                print(f"[playlist] {t['title']} not added yet: {str(e)[:200]}")
        if missing:
            print(f"[playlist] all-songs playlist: {len(entry['added'])}/{len(ready)} songs")
    except Exception as e:  # noqa: BLE001 - a later run finishes it
        print(f"[playlist] all-songs playlist not finished: {str(e)[:200]}")
    return f"https://www.youtube.com/playlist?list={entry['id']}" if entry.get("id") else None


def hear_next(state: dict, item: dict) -> tuple[str, str] | None:
    """The new-style song before this one (already public when this one is); for the very first, the one after."""
    rows = sorted((t for t in state["tracks"] if t.get("maker") == "suno" and t.get("youtube_id")
                   and t["id"] != item["id"]), key=lambda t: t["publish_on"])
    before = [t for t in rows if t["publish_on"] < item["publish_on"]]
    pick = before[-1] if before else rows[0] if rows else None
    return (pick["title"], f"https://youtu.be/{pick['youtube_id']}") if pick else None


def weekly_playlist(cfg: dict, state: dict, today: dt.date) -> None:
    """On Saturday, put the week's songs (Monday to Friday) in one YouTube playlist."""
    from . import youtube
    weeks: dict[dt.date, list[dict]] = {}
    for t in state["tracks"]:
        if t.get("maker") == "suno":
            d = dt.date.fromisoformat(t["publish_on"])
            weeks.setdefault(d - dt.timedelta(days=d.weekday()), []).append(t)
    lists = state.setdefault("playlists", {})
    for monday, tracks in sorted(weeks.items()):
        ready = sorted((t for t in tracks if t.get("youtube_id")), key=lambda t: t["publish_on"])
        entry = lists.get(monday.isoformat(), {})
        if today < monday + dt.timedelta(days=5) or len(ready) < 2 or entry.get("done"):
            continue
        title = f"New Worship Songs | Week of {week_label(monday)} | {cfg['brand']}"
        lists[monday.isoformat()] = entry
        if not entry.get("id"):
            entry["id"] = youtube.create_playlist(cfg, title, "This week's original worship songs from "
                                                  f"{cfg['brand']}.\n\n" + "\n".join(t["title"] for t in ready))
            entry["added"] = []
            st.save(state)
        for t in ready:
            if t["youtube_id"] not in entry["added"]:
                youtube.add_to_playlist(cfg, entry["id"], t["youtube_id"])
                entry["added"].append(t["youtube_id"])
                st.save(state)
        entry["done"] = True
        st.save(state)
        slack.announce(f"📃 This week's playlist is live ({len(ready)} songs): "
                   f"https://www.youtube.com/playlist?list={entry['id']}")
