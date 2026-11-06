"""The three jobs: daily (make + preview), poll (act on reactions), weekly (mix + Spotify kit)."""
from __future__ import annotations

import datetime as dt
import json
import os
import random
import tempfile
import zipfile
from pathlib import Path
from zoneinfo import ZoneInfo

from . import art, concept, music, slack, state as st, video, youtube
from .storage import get_storage


def now(cfg: dict) -> dt.datetime:
    fake = os.environ.get("PORCHLIGHT_NOW")  # testing hook, ISO format
    tz = ZoneInfo(cfg["timezone"])
    return dt.datetime.fromisoformat(fake).replace(tzinfo=tz) if fake else dt.datetime.now(tz)


def _mmss(sec: float) -> str:
    return video.fmt_ts(sec)


# ---------------------------------------------------------------- daily

def daily(cfg: dict) -> None:
    n = now(cfg)
    forced = os.environ.get("PORCHLIGHT_FORCE") == "1"
    if not forced and n.hour < cfg["schedule"]["daily_hour"]:
        print(f"[daily] {n:%H:%M} local is before {cfg['schedule']['daily_hour']}:00 — nothing to do")
        return
    state = st.load()
    today = n.date().isoformat()
    if any(t["date"] == today for t in state["tracks"]) and not forced:
        print(f"[daily] track for {today} already exists")
    else:
        # A forced re-make replaces today's earlier version(s) and needs a fresh asset tag.
        same_day = [t for t in state["tracks"] if t["date"] == today]
        for t in same_day:
            if t["status"] in ("pending", "approved"):
                t["status"] = "replaced"
        create_track(cfg, state, n.date(), len(same_day))
        st.save(state)
    if n.weekday() == cfg["schedule"]["weekly_weekday"]:
        weekly(cfg, state, n.date())
        st.save(state)


def create_track(cfg: dict, state: dict, day: dt.date, attempt: int = 0) -> dict | None:
    month = day.strftime("%Y-%m")
    lo, hi = cfg["schedule"]["track_seconds"]
    seconds = random.randint(lo, hi)
    budget = cfg["music"]["monthly_minutes_budget"]
    used = st.minutes_used(state, month)
    if used + seconds / 60 > budget:
        slack.post(f"⚠️ Monthly music budget reached ({used:.0f}/{budget} min). "
                   f"No new track for {day:%b %d}. It resets next month — or raise "
                   "`monthly_minutes_budget` in config.yaml if you upgrade your ElevenLabs plan.")
        return None

    vocal = day.weekday() in cfg["schedule"]["vocal_weekdays"]
    recent = [t["title"] for t in state["tracks"]]
    c = concept.make_concept(cfg, day, vocal, recent)
    tid = day.isoformat() + (f"-r{attempt}" if attempt else "")
    tag = f"track-{tid}"

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        audio = music.generate(cfg, c, seconds, vocal, tmp / "audio.mp3")
        st.add_usage(state, month, seconds)  # count it as soon as ElevenLabs bills it
        image = art.generate(cfg, c, tmp / "art.png")
        (tmp / "concept.json").write_text(json.dumps(c, indent=2, ensure_ascii=False))
        get_storage().put(tag, [audio, image, tmp / "concept.json"], title=f"{c['title']} ({tid})")
        real_len = video.duration(audio)

        used = st.minutes_used(state, month)
        kind = "soft vocals" if vocal else "instrumental"
        note = "\n_(Claude was unavailable — used a backup title/brief)_" if c.get("fallback") else ""
        ts = slack.post(
            f"🌙 *{c['title']}*  ·  {day:%a %b %d}  ·  {kind}  ·  {_mmss(real_len)}\n"
            f"▶️ Listen + see the art in the thread.\n"
            f"React ✅ to publish   🔁 for a new version   ❌ to skip today\n"
            f"_Music budget: {used:.0f}/{budget} min this month_{note}")
        slack.upload(image, ts, title=f"{c['title']} — art")
        slack.upload(audio, ts, title=f"{c['title']}.mp3")
        if vocal and c.get("lyrics"):
            slack.post(f"📝 Lyrics:\n```{c['lyrics']}```", ts)

    track = {"id": tid, "kind": "track", "date": day.isoformat(), "status": "pending",
             "title": c["title"], "concept": c, "seconds": round(real_len, 1), "vocal": vocal,
             "tag": tag, "slack_ts": ts, "attempt": attempt,
             "created_at": dt.datetime.utcnow().isoformat() + "Z"}
    state["tracks"].append(track)
    return track


# ---------------------------------------------------------------- poll

def poll(cfg: dict) -> None:
    state = st.load()
    for item in st.pending_items(state):
        d = slack.decision(cfg, item["slack_ts"])
        if not d:
            continue
        print(f"[poll] {item['kind']} {item['id']}: {d}")
        if d == "skip":
            item["status"] = "skipped"
            slack.post("❌ Skipped — nothing will be posted.", item["slack_ts"])
        elif d == "reroll" and item["kind"] == "track":
            item["status"] = "replaced"
            slack.post("🔁 Making a new version…", item["slack_ts"])
            st.save(state)
            create_track(cfg, state, dt.date.fromisoformat(item["date"]), item.get("attempt", 0) + 1)
        elif d == "reroll":
            slack.post("🔁 Re-rolls only work on daily tracks. React ✅ or ❌ on the mix.", item["slack_ts"])
            continue
        elif item["kind"] == "track":
            publish_track(cfg, item)
        else:
            publish_mix(cfg, item, state)
        st.save(state)


def _footer(cfg: dict) -> str:
    y = cfg["youtube"]
    return (f"\n\n🎧 {cfg['artist']} — a new cozy lofi beat on the porch every day. Subscribe and stay a while."
            f"\n\n{y['disclosure']}\n\n#lofi #chillhop #studymusic")


def _deliver(cfg: dict, item: dict, mp4: Path, thumb: Path, title: str, desc: str, tags: list[str]) -> None:
    ts = item["slack_ts"]
    if cfg["youtube"].get("mode") == "api":
        vid = youtube.upload(cfg, mp4, title, desc, tags, thumb)
        item["youtube_id"] = vid
        slack.post(f"✅ Live on YouTube: https://youtu.be/{vid}", ts)
    else:
        slack.upload(mp4, ts, title=f"{title}.mp4")
        slack.upload(thumb, ts, title="thumbnail.jpg")
        slack.post("✅ Approved. Save the MP4 above to your phone (tap it → ⋯ → Download / Save video), "
                   "upload it in the YouTube app, then paste:\n"
                   f"*Title*\n```{title}```\n*Description*\n```{desc}```\n"
                   f"*Tags*\n```{', '.join(tags)}```\n"
                   "Turn on *Altered or synthetic content → Yes* in the upload settings.", ts)
    item["status"] = "approved"
    item["approved_at"] = dt.datetime.utcnow().isoformat() + "Z"


def publish_track(cfg: dict, item: dict) -> None:
    slack.post("⏳ Approved — rendering the video…", item["slack_ts"])
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        get_storage().get(item["tag"], tmp)
        c = item["concept"]
        mp4 = video.render_video(tmp / "art.png", tmp / "audio.mp3", tmp / "video.mp4",
                                 item["title"], cfg["artist"],
                                 plays=cfg["schedule"].get("video_plays", 1))
        thumb = video.thumbnail(tmp / "art.png", tmp / "thumb.jpg", item["title"])
        title = f"{item['title']} 🌙 {cfg['artist']} · lofi beats to relax & study to"
        desc = c["description"] + _footer(cfg)
        tags = list(dict.fromkeys(cfg["youtube"]["tags"] + c.get("tags", [])))
        _deliver(cfg, item, mp4, thumb, title, desc, tags)


def publish_mix(cfg: dict, item: dict, state: dict) -> None:
    slack.post("⏳ Approved — rendering the mix video…", item["slack_ts"])
    tracks = {t["id"]: t for t in state["tracks"]}
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        get_storage().get(item["tag"], tmp)
        mp4 = video.render_video(tmp / "art.png", tmp / "mix.mp3", tmp / "mix.mp4",
                                 f"Porch Sessions · Vol. {item['n']}", cfg["artist"])
        thumb = video.thumbnail(tmp / "art.png", tmp / "thumb.jpg", f"Porch Sessions Vol. {item['n']}")
        chapters = "\n".join(f"{video.fmt_ts(s)} {tracks[tid]['title']}"
                             for s, tid in zip(item["starts"], item["track_ids"]))
        desc = (f"A week of cozy porch-light beats in one sitting — "
                f"{len(item['track_ids'])} tracks to relax, study or wind down to.\n\n"
                f"Tracklist\n{chapters}" + _footer(cfg))
        _deliver(cfg, item, mp4, thumb, item["title"], desc,
                 cfg["youtube"]["tags"] + ["lofi mix", "1 hour lofi", "lofi playlist"])


# ---------------------------------------------------------------- weekly

def weekly(cfg: dict, state: dict, day: dt.date) -> None:
    week = f"{day.isocalendar().year}-W{day.isocalendar().week:02d}"
    if any(m["week"] == week for m in state["mixes"]):
        print(f"[weekly] mix for {week} already exists")
        return
    w = cfg["weekly"]
    ready = [t for t in state["tracks"] if t["status"] == "approved" and not t.get("mix_id")][:14]
    if len(ready) < w["min_tracks"]:
        slack.post(f"📼 Weekly mix skipped: only {len(ready)} approved track(s) "
                   f"(need {w['min_tracks']}). They'll roll into next week's mix.")
        state["mixes"].append({"id": f"mix-{week}", "kind": "mix", "week": week, "status": "skipped-few"})
        return

    n = state["counters"].get("weekly", 0) + 1
    tag = f"mix-{week}"
    storage = get_storage()
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        audios, masters = [], []
        for i, t in enumerate(ready, 1):
            d = storage.get(t["tag"], tmp / t["id"])
            audios.append(d / "audio.mp3")
        starts = video.make_mix(audios, tmp / "mix.mp3", w["crossfade_seconds"])
        mix_art = art.generate(cfg, {"art_scene": "a wider view of the whole porch late at night, "
                                                  "lamplight in the window, a sky full of stars and hundreds of fireflies"},
                               tmp / "art.png")
        storage.put(tag, [tmp / "mix.mp3", mix_art], title=f"Weekly mix Vol. {n}")
        total = video.duration(tmp / "mix.mp3")

        title = w["mix_title_template"].format(n=n)
        ts = slack.post(f"📼 *Weekly mix ready: Vol. {n}*  ·  {len(ready)} tracks  ·  {_mmss(total)}\n"
                        f"React ✅ to publish it to YouTube, ❌ to skip.")
        slack.upload(mix_art, ts, title="mix art")
        slack.upload(tmp / "mix.mp3", ts, title=f"Porch Sessions Vol {n}.mp3")
        state["mixes"].append({"id": tag, "kind": "mix", "week": week, "n": n, "status": "pending",
                               "track_ids": [t["id"] for t in ready], "starts": starts,
                               "title": title, "tag": tag, "slack_ts": ts})
        for t in ready:
            t["mix_id"] = tag

        # ---- Spotify / DistroKid release kit
        ep_name = w["ep_name_template"].format(n=n)
        kit_dir = tmp / "kit"
        kit_dir.mkdir()
        for i, (t, a) in enumerate(zip(ready, audios), 1):
            safe = "".join(ch for ch in t["title"] if ch.isalnum() or ch in " -'").strip()
            masters.append(video.to_master(a, kit_dir / f"{i:02d} - {safe}.flac"))
        video.square_cover(mix_art, kit_dir / "cover-3000x3000.jpg")
        lines = [f"{i:02d}. {t['title']}" + ("  (vocals — lyrics below)" if t["vocal"] else "  (instrumental)")
                 for i, t in enumerate(ready, 1)]
        lyrics = "\n\n".join(f"{t['title']}\n{t['concept']['lyrics']}" for t in ready
                             if t["vocal"] and t["concept"].get("lyrics"))
        (kit_dir / "RELEASE-INFO.txt").write_text(
            f"Release title: {ep_name}\nArtist: {cfg['artist']}\n"
            f"Type: {'EP' if len(ready) <= 6 else 'Album'}\n"
            f"Genre: Hip Hop/Rap (secondary: Electronic) — or 'Lo-Fi' if offered\n"
            f"Songwriter: your legal name (DistroKid requires a real name)\n\n"
            f"Tracklist (upload in this order)\n" + "\n".join(lines) + "\n\n"
            "DistroKid AI disclosure — answer YES for:\n"
            "  • AI-generated music/audio: Yes (Eleven Music by ElevenLabs, commercial plan)\n"
            f"  • AI-generated lyrics: {'Yes (on vocal tracks)' if lyrics else 'No (all instrumental)'}\n"
            "Store it as 'Not a cover', no explicit content, release date = 1 week out.\n"
            "Skip DistroKid's YouTube Content ID add-on (AI tracks often get rejected there and it can claim your own videos).\n"
            + (f"\nLyrics\n------\n{lyrics}\n" if lyrics else ""), encoding="utf-8")
        kit = tmp / f"{ep_name.replace(',', '').replace(' ', '_')}_DistroKid_kit.zip"
        with zipfile.ZipFile(kit, "w", zipfile.ZIP_STORED) as z:
            for f in sorted(kit_dir.iterdir()):
                z.write(f, f.name)
        storage.put(f"ep-{n}", [kit], title=f"{ep_name} — DistroKid kit")
        ets = slack.post(
            f"💿 *Spotify release kit: {ep_name}* ({len(ready)} tracks)\n"
            f"Download: {storage.url(f'ep-{n}')}\n"
            "On a computer: distrokid.com → Upload → drop in the FLACs and cover, copy details from "
            "RELEASE-INFO.txt, answer the AI questions *Yes*. About 5 minutes.")
        state["eps"].append({"id": f"ep-{n}", "n": n, "name": ep_name, "track_ids": [t["id"] for t in ready],
                             "slack_ts": ets, "created": day.isoformat()})
        for t in ready:
            t["ep_id"] = f"ep-{n}"
    state["counters"]["weekly"] = n
