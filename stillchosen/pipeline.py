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

from . import art, concept, concert, hymn, music, seo, slack, songs, state as st, video, youtube
from . import suno
from .storage import get_storage


def now(cfg: dict) -> dt.datetime:
    fake = os.environ.get("STILLCHOSEN_NOW")  # testing hook, ISO format
    tz = ZoneInfo(cfg["timezone"])
    return dt.datetime.fromisoformat(fake).replace(tzinfo=tz) if fake else dt.datetime.now(tz)


def _mmss(sec: float) -> str:
    return video.fmt_ts(sec)


# ---------------------------------------------------------------- daily

def daily(cfg: dict) -> None:
    n = now(cfg)
    forced = os.environ.get("STILLCHOSEN_FORCE") == "1"
    if not forced and n.hour < cfg["schedule"]["daily_hour"]:
        print(f"[daily] {n:%H:%M} local is before {cfg['schedule']['daily_hour']}:00 — nothing to do")
        return
    state = st.load()
    today = n.date().isoformat()
    dailies = [t for t in state["tracks"] if t["date"] == today and not t.get("preview")]
    if cfg["music"].get("provider") == "suno":
        print("[daily] songs come from Suno (suno.yml); only compilations and the Sunday kit run here")
    elif dailies and not forced:
        print(f"[daily] track for {today} already exists")
    else:
        # A forced re-make replaces today's earlier version(s) and needs a fresh asset tag.
        same_day = dailies
        for t in same_day:
            if t["status"] in ("pending", "approved"):
                t["status"] = "replaced"
        create_track(cfg, state, n.date(), len(same_day))
        st.save(state)
    if is_hymns(cfg) or is_songs(cfg):
        theme = {int(k): v for k, v in cfg["schedule"].get("compilations", {}).items()}.get(n.weekday())
        if theme:
            compilation(cfg, state, n.date(), theme)
            st.save(state)
        if n.weekday() == cfg["schedule"]["weekly_weekday"]:
            hymn_ep(cfg, state, n.date(), "suno" if cfg["music"].get("provider") == "suno" else None)
            st.save(state)
    elif n.weekday() == cfg["schedule"]["weekly_weekday"]:
        weekly(cfg, state, n.date())
        st.save(state)


def is_hymns(cfg: dict) -> bool:
    return cfg.get("format", "lofi") == "hymns"


def is_songs(cfg: dict) -> bool:
    return cfg.get("format", "lofi") == "songs"


def create_track(cfg: dict, state: dict, day: dt.date, attempt: int = 0,
                 hymn_id: str | None = None, preview: bool = False) -> dict | None:
    if is_songs(cfg):
        return create_song_track(cfg, state, day, attempt, preview=preview)
    if is_hymns(cfg):
        return create_hymn_track(cfg, state, day, attempt, hymn_id)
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
            slack.post("🔁 Writing a brand-new song…" if item.get("song")
                       else "🔁 Making a new version (same hymn, new groove and art)…" if item.get("hymn_id")
                       else "🔁 Making a new version…", item["slack_ts"])
            st.save(state)
            create_track(cfg, state, dt.date.fromisoformat(item["date"]), item.get("attempt", 0) + 1,
                         hymn_id=item.get("hymn_id"), preview=bool(item.get("preview")))
        elif d == "reroll":
            slack.post("🔁 Re-rolls only work on daily tracks. React ✅ or ❌ on the mix.", item["slack_ts"])
            continue
        elif item["kind"] == "track" and item.get("song"):
            publish_song_track(cfg, item)
        elif item["kind"] == "track" and item.get("hymn_id"):
            publish_hymn_track(cfg, item)
        elif item["kind"] == "track":
            publish_track(cfg, item)
        elif item.get("comp"):
            publish_compilation(cfg, item)
        else:
            publish_mix(cfg, item, state)
        st.save(state)


def _golive(t: dict) -> dt.datetime | None:
    """When a song is (or will be) public."""
    when = t.get("publish_at") or t.get("approved_at")
    return dt.datetime.fromisoformat(when.replace("Z", "+00:00")) if t.get("youtube_id") and when else None


def _next_post(cfg: dict, state: dict, n: dt.datetime) -> tuple[dict, dt.datetime] | None:
    """The next song to upload and the time YouTube should release it. The weekday song gets its own day;
    queued songs fill up to per_day around it."""
    b, tz = cfg["backlog"], ZoneInfo(cfg["timezone"])
    gap = dt.timedelta(hours=b["gap_hours"])
    taken = [g.astimezone(tz) for t in state["tracks"] if (g := _golive(t))]
    queue = sorted((t for t in state["tracks"] if t.get("status") == "queued"), key=lambda t: t["queue_order"])
    booked = sorted((t for t in state["tracks"] if t.get("status") == "scheduled"), key=lambda t: t["publish_on"])
    fixed = next((t for t in booked if t.get("hide_after")), None)
    if fixed:  # a better version of a video that's already public: post it right away
        return fixed, n
    for ahead in range(b.get("days_ahead", 2) + 1):
        day = n.date() + dt.timedelta(days=ahead)
        if day.isoformat() in b.get("skip_days", []) or (b.get("weekdays_only") and day.weekday() > 4):
            continue
        due = [t for t in booked if t["publish_on"] <= day.isoformat()]
        count = sum(1 for g in taken if g.date() == day)
        item = due[0] if due else queue[0] if queue and count < b["per_day"] else None
        if not item:
            continue
        for hm in b["times"]:
            at = dt.datetime.combine(day, dt.time.fromisoformat(hm), tz)
            if at > n + dt.timedelta(minutes=20) and all(abs(at - g) >= gap for g in taken):
                return item, at
        if due and ahead == 0 and all(abs(n - g) >= dt.timedelta(minutes=30) for g in taken):
            return item, n  # its day is nearly over: post it right away rather than a day late
    return None


def drip(cfg: dict) -> None:
    """Upload upcoming songs early (up to backlog.days_ahead) and let YouTube release each at its time, so a
    late or missed GitHub run doesn't cost a day. Safe to run as often as you like."""
    state, tz = st.load(), ZoneInfo(cfg["timezone"])
    remake(cfg, state, os.environ.get("STILLCHOSEN_REMAKE", "").split())
    hide_replaced(cfg, state)
    suno.weekly_playlist(cfg, state, now(cfg).date())
    suno.all_songs_playlist(cfg, state)
    try:
        weekly_mix(cfg, state, now(cfg))
    except youtube.LimitReached:
        print("[week] YouTube's daily upload limit is reached; trying again on a later run")
    except Exception as e:  # the songs matter more than the mix; a later run tries again
        print(f"[week] the playlist video failed: {e!r}")
    force = os.environ.get("STILLCHOSEN_FORCE") == "1"
    for _ in range(1 if force else cfg["backlog"].get("max_uploads", 3)):
        n = now(cfg)
        recent = sum(1 for t in state["tracks"] if t.get("youtube_id") and t.get("approved_at") and dt.timedelta(0)
                     <= n - dt.datetime.fromisoformat(t["approved_at"].replace("Z", "+00:00")) < dt.timedelta(hours=24))
        if recent >= cfg["backlog"].get("songs_per_24h", 4) and not force:
            print(f"[drip] {recent} songs uploaded in the last 24 hours; staying under YouTube's daily limit")
            return
        found = _next_post(cfg, state, n)
        if force:  # one song, public now
            ready = [t for t in state["tracks"] if t.get("status") == "scheduled"
                     and t["publish_on"] <= n.date().isoformat()] or sorted(
                (t for t in state["tracks"] if t.get("status") == "queued"), key=lambda t: t["queue_order"])
            found = (ready[0], n) if ready else None
        if not found:
            print("[drip] nothing to upload")
            return
        item, at = found
        waiting = item["status"]
        if item["slack_ts"] and slack.decision(cfg, item["slack_ts"]) == "skip":
            item["status"] = "skipped"
            st.save(state)
            continue
        item.pop("publish_at", None)
        if at > n:
            item["publish_at"] = at.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        print(f"[drip] uploading {item['id']} {item['title']} for {at.astimezone(tz):%a %b %d %H:%M}")
        item["wait_for_limit"], limited = True, False
        try:
            publish_song_track(cfg, item, state)
        except youtube.LimitReached:
            limited = True
            print("[drip] YouTube's daily upload limit is reached; trying again on a later run")
        finally:
            item.pop("wait_for_limit", None)
            if limited:  # not the song's fault: keep its place in line
                item.pop("publish_at", None)
            elif item.get("youtube_id"):  # it's up, even if the Short or a Slack message failed afterwards
                item["status"] = "approved"
                item.setdefault("approved_at", dt.datetime.utcnow().isoformat() + "Z")
            else:  # not up: go to the back of the line, and stop after three tries
                item.pop("publish_at", None)
                item["queue_tries"] = item.get("queue_tries", 0) + 1
                item["status"] = waiting if item["queue_tries"] < 3 else "failed"
                if waiting == "queued":
                    item["queue_order"] = max(t.get("queue_order", 0) for t in state["tracks"]) + 1
            st.save(state)
        hide_replaced(cfg, state)
        suno.weekly_playlist(cfg, state, n.date())
        suno.all_songs_playlist(cfg, state)
        if not item.get("youtube_id"):
            return  # YouTube is refusing uploads for now (often the daily limit); the next run tries again


def hide_replaced(cfg: dict, state: dict) -> None:
    """Hide the old public version of a remade song once the new one is up. A later run retries if YouTube refuses."""
    for item in state["tracks"]:
        if item.get("hide_after") and _golive(item) and _golive(item) <= now(cfg):
            try:
                youtube.set_visibility(cfg, item["hide_after"], "private")
                item.pop("hide_after")
                st.save(state)
            except Exception as e:  # noqa: BLE001
                print(f"[remake] {item['title']}: the old version is not hidden yet: {str(e)[:200]}")


def remake(cfg: dict, state: dict, ids: list[str]) -> None:
    """Make these songs' videos again: hide the uploaded versions and put the songs back in line for the same day.
    YouTube can't swap the file of an uploaded video, so the new version gets a new link."""
    for item in [t for t in state["tracks"] if t["id"] in ids and t.get("maker") == "suno" and t.get("youtube_id")]:
        old = [v for v in (item["youtube_id"], item.get("short_id")) if v]
        live = _golive(item)
        if live and live <= now(cfg):
            item["hide_after"] = old  # already public: it stays up until the new version is
        else:
            youtube.set_visibility(cfg, old, "private")
        slack.cancel_announcements(old)
        lists = [state.get("all_songs", {}), *state.get("playlists", {}).values()]
        for entry in (e for e in lists if item["youtube_id"] in e.get("added", [])):
            try:
                youtube.remove_from_playlist(cfg, entry["id"], item["youtube_id"])
            except Exception as e:  # a private video in a playlist is hidden from viewers anyway
                print(f"[remake] {item['title']} is still in a playlist: {str(e)[:200]}")
            entry["added"].remove(item["youtube_id"])
        item.setdefault("replaced", []).extend(old)
        for k in ("youtube_id", "short_id", "publish_at", "approved_at", "queue_tries"):
            item.pop(k, None)
        item["status"] = "scheduled"
        st.save(state)
        print(f"[remake] {item['title']}: {'old version stays up until the new one is' if item.get('hide_after') else 'old version hidden, new one is next'}")


def weekly_mix(cfg: dict, state: dict, n: dt.datetime) -> None:
    """Saturday's post: the week's songs back to back in one lyric video. Built from Friday evening on, and
    released Saturday at the first posting time."""
    saturday = n.date() + dt.timedelta(days=5 - n.weekday())
    if not (n.weekday() == 5 or (n.weekday() == 4 and n.hour >= 17)):
        return
    monday, mid = saturday - dt.timedelta(days=5), f"week-{saturday.isoformat()}"
    old = next((m for m in state["mixes"] if m["id"] == mid), None)
    if old and (old.get("youtube_id") or old["tries"] >= 3):
        return
    week = sorted((t for t in state["tracks"] if t.get("maker") == "suno" and _golive(t) and _golive(t) <= n
                   and monday.isoformat() <= t["publish_on"] < saturday.isoformat()), key=lambda t: t["publish_on"])
    if len(week) < 2:
        return
    label = suno.week_label(monday)
    if not old:
        old = {"id": mid, "kind": "mix", "week": mid, "tag": mid, "status": "building", "tries": 0, "songs": True,
               "track_ids": [t["id"] for t in week],
               "slack_ts": "", "maker": "suno"}
        state["mixes"].append(old)
    old["tries"] += 1
    st.save(state)
    tz = ZoneInfo(cfg["timezone"])
    at = dt.datetime.combine(saturday, dt.time.fromisoformat(cfg["backlog"]["times"][0]), tz)
    old.pop("publish_at", None)
    if at > n + dt.timedelta(minutes=20):
        old["publish_at"] = at.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    old["wait_for_limit"] = True
    try:
        with tempfile.TemporaryDirectory() as td:
            tmp, parts, chapters, total = Path(td), [], [], 0.0
            for t in week:
                d = get_storage().get(t["tag"], tmp / t["id"])
                parts.append(_lyric_video(cfg, t, d))
                chapters.append((total, t["title"]))
                total += video.duration(parts[-1])
            mp4 = video.join(parts, tmp / "week.mp4")
            thumb = video.hook_thumbnail(tmp / week[-1]["id"] / "art.png", tmp / "thumb.jpg", "NEW WORSHIP PLAYLIST")
            title = f"New Worship Songs Playlist with Lyrics | Week of {label} | {cfg['brand']}"
            old.update(title=title, seconds=round(total, 1), chapters=chapters)
            _deliver(cfg, old, mp4, thumb, title, seo.week_description(
                cfg, chapters, label, f"https://www.youtube.com/playlist?list={state['all_songs']['id']}"
                if state.get("all_songs", {}).get("id") else None), seo.week_tags())
    except youtube.LimitReached:
        old["tries"] -= 1
        raise
    finally:
        old.pop("wait_for_limit", None)
        if old.get("youtube_id"):
            old["status"] = "approved"
        st.save(state)


def _lyric_video(cfg: dict, item: dict, tmp: Path) -> Path:
    song = item["song"]
    live = song.get("persona") == "still_chosen" and concert.ready(cfg)
    footage = concert.background(song["chunks"], 0.0, video.duration(tmp / "audio.mp3") + 0.2, (1920, 1080),
                                 tmp / "live.mp4", item["id"], audio=tmp / "audio.mp3") if live else None
    return video.render_lyric_video(tmp / "art.png", tmp / "audio.mp3", tmp / "video.mp4", song["chunks"],
                                    song["title"], cfg["brand"], footage=footage)


def _footer(cfg: dict) -> str:
    y = cfg["youtube"]
    return (f"\n\n🎧 {cfg['artist']} — a new cozy lofi beat on the porch every day. Subscribe and stay a while."
            "\n\nMusic and artwork created with AI tools and hand-picked by Still Chosen.\n\n#lofi #chillhop #studymusic")


SLACK_MAX_BYTES = 900 * 1024 * 1024


def _deliver(cfg: dict, item: dict, mp4: Path, thumb: Path, title: str, desc: str, tags: list[str],
             short: dict | None = None) -> None:
    ts = item["slack_ts"]
    if cfg["youtube"].get("mode") == "api":
        try:
            vid = youtube.upload(cfg, mp4, title, desc, tags, thumb, publish_at=item.get("publish_at"))
        except Exception as e:  # never lose an approved video: fall back to the manual hand-off
            if youtube.over_limit(e) and item.get("wait_for_limit"):
                raise youtube.LimitReached(str(e)) from e
            print(f"[youtube] upload failed: {e!r}")
            slack.post(f"⚠️ YouTube upload failed ({str(e)[:180]}). Here's the manual version instead.", ts)
            _deliver({**cfg, "youtube": {**cfg["youtube"], "mode": "manual"}}, item, mp4, thumb, title, desc,
                     tags, short)
            return
        item["youtube_id"] = vid
        msg = f"✅ Live on YouTube: https://youtu.be/{vid}"
        if item.get("publish_at"):
            at = dt.datetime.fromisoformat(item["publish_at"].replace("Z", "+00:00")).astimezone(ZoneInfo(cfg["timezone"]))
            msg = (f"🗓️ Uploaded. YouTube makes it public {at:%A, %b %d at %I:%M %p}: https://youtu.be/{vid}\n"
                   f"To stop it, delete it at https://studio.youtube.com/video/{vid}/edit")
        if short:
            sid = youtube.upload(cfg, short["mp4"], short["title"], short["desc"], short["tags"],
                                 publish_at=item.get("publish_at"))
            item["short_id"] = sid
            msg += f"\n📱 Short: https://youtube.com/shorts/{sid}"
        if item.get("maker") == "suno":  # no approvals: just say it's posted, once it's public
            text = f"✅ Posted: *{item['title']}*\nhttps://youtu.be/{vid}"
            text += f"\nShort: https://youtube.com/shorts/{item['short_id']}" if short else ""
            slack.announce(text, at.timestamp() + 300 if item.get("publish_at") else None)
        else:
            slack.post(msg, ts)
    else:
        if mp4.stat().st_size > SLACK_MAX_BYTES:  # too big for Slack: park it in the GitHub release
            get_storage().add(item["tag"], [mp4])
            where = f"Too big for Slack, so download it here: {get_storage().url(item['tag'])}"
        else:
            slack.upload(mp4, ts, title=f"{title[:60]}.mp4")
            where = "Save the MP4 above to your phone (tap it → ⋯ → Download / Save video)."
        slack.upload(thumb, ts, title="thumbnail.jpg")
        slack.post(f"✅ Approved. {where} Upload it in the YouTube app, then paste:\n"
                   f"*Title*\n```{title}```\n*Description*\n```{desc}```\n"
                   f"*Tags*\n```{', '.join(tags)}```\n"
                   "Turn on *Altered or synthetic content → Yes* in the upload settings.", ts)
        if short:
            slack.upload(short["mp4"], ts, title="short.mp4")
            slack.post("📱 *YouTube Short* (vertical, 45 s): upload the clip above with the YouTube app's "
                       "*Create → Upload a video* (it becomes a Short automatically), then paste:\n"
                       f"*Title*\n```{short['title']}```\n*Description*\n```{short['desc']}```", ts)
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
        if ready[0].get("song"):
            (kit_dir / "RELEASE-INFO.txt").write_text(
                f"Release title: {ep_name}\nArtist: {cfg['artist']}\n"
                f"Type: {'EP' if len(ready) <= 6 else 'Album'}\nGenre: Christian & Gospel\n\n"
                "Tracklist (upload in this order)\n" + "\n".join(lines) + "\n\n"
                "Songwriter: your legal name (the songs are original). Not covers.\n"
                "DistroKid AI disclosure: answer YES (music and vocals made with Eleven Music by ElevenLabs,\n"
                "commercial plan; lyrics written with AI assistance). No explicit content.\n"
                "Release date = 1 week out. Skip the YouTube Content ID add-on (it can claim your own videos).\n\n"
                "Lyrics (paste into DistroKid's lyrics field if you like)\n\n" + "\n\n".join(credits) + "\n",
                encoding="utf-8")
        else:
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


# ================================================================ Still Chosen Hymns

def create_hymn_track(cfg: dict, state: dict, day: dt.date, attempt: int = 0,
                      hymn_id: str | None = None) -> dict | None:
    month = day.strftime("%Y-%m")
    lo, hi = cfg["schedule"]["track_seconds"]
    rng = random.Random(f"{day.isoformat()}-{attempt}")
    seconds = rng.randint(lo, hi)
    budget = cfg["music"]["monthly_minutes_budget"]
    used = st.minutes_used(state, month)
    if used + seconds / 60 > budget:
        slack.post(f"⚠️ Monthly music budget reached ({used:.0f}/{budget} min). "
                   f"No new hymn for {day:%b %d}. It resets next month — or raise "
                   "`monthly_minutes_budget` in config.yaml if you upgrade your ElevenLabs plan.")
        return None

    h = hymn.by_id(hymn_id) if hymn_id else hymn.pick(state, day, rng)
    c = concept.make_hymn_concept(cfg, h, day)
    c["title"] = h["title"]
    bpm = rng.randint(*cfg["schedule"].get("bpm", [72, 80]))
    tid = day.isoformat() + (f"-r{attempt}" if attempt else "")
    tag = f"track-{tid}"

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        drums = music.generate_drums(cfg, bpm, c["drum_flavor"], seconds, tmp / "drums.mp3")
        st.add_usage(state, month, seconds)  # count it as soon as ElevenLabs bills it
        info = hymn.render_track(h, drums, bpm, tmp / "audio.mp3", seed=day.toordinal() * 10 + attempt)
        image = art.generate(cfg, c, tmp / "art.png")
        c["render"] = info
        (tmp / "concept.json").write_text(json.dumps(c, indent=2, ensure_ascii=False))
        get_storage().put(tag, [tmp / "audio.mp3", image, tmp / "concept.json"], title=f"{h['title']} ({tid})")
        real_len = video.duration(tmp / "audio.mp3")

        used = st.minutes_used(state, month)
        note = "\n_(Claude was unavailable — used a backup description)_" if c.get("fallback") else ""
        ts = slack.post(
            f"🕯️ *{h['title']}* · lofi hymn  ·  {day:%a %b %d}  ·  {_mmss(real_len)}  ·  {info['bpm']:.0f} BPM\n"
            f"_{h.get('credit', '')[:160]}_\n"
            f"▶️ Listen + see the art in the thread.\n"
            f"React ✅ to publish   🔁 new groove + art, same hymn   ❌ to skip today\n"
            f"_Music budget: {used:.0f}/{budget} min this month_{note}")
        slack.upload(image, ts, title=f"{h['title']} — art")
        slack.upload(tmp / "audio.mp3", ts, title=f"{h['title']} (lofi hymn).mp3")

    track = {"id": tid, "kind": "track", "series": "hymns", "date": day.isoformat(), "status": "pending",
             "title": h["title"], "hymn_id": h["id"], "concept": c, "seconds": round(real_len, 1),
             "vocal": False, "melody_start": info["melody_start"], "tag": tag, "slack_ts": ts,
             "attempt": attempt, "created_at": dt.datetime.utcnow().isoformat() + "Z"}
    state["tracks"].append(track)
    return track


def publish_hymn_track(cfg: dict, item: dict) -> None:
    slack.post("⏳ Approved — rendering the video and the Short…", item["slack_ts"])
    h = hymn.by_id(item["hymn_id"])
    c = item["concept"]
    plays = cfg["schedule"].get("video_plays", 1)
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        get_storage().get(item["tag"], tmp)
        mp4 = video.render_video(tmp / "art.png", tmp / "audio.mp3", tmp / "video.mp4",
                                 f"{h['title']} · lofi hymn", cfg["brand"], plays=plays)
        thumb = video.thumbnail(tmp / "art.png", tmp / "thumb.jpg", h["title"], subtitle="LOFI HYMN")
        short_mp4 = video.render_short(tmp / "art.png", tmp / "audio.mp3", tmp / "short.mp4", h["title"],
                                       start=item.get("melody_start", 6.0) - 0.8,
                                       seconds=cfg["shorts"].get("seconds", 45))
        title = seo.track_title(h)
        desc = seo.track_description(cfg, h, c.get("description", ""), item["seconds"], plays)
        tags = seo.track_tags(h, c.get("tags", []))
        short = {"mp4": short_mp4, "title": seo.short_title(h), "desc": seo.short_description(cfg, h),
                 "tags": tags[:12]} if cfg["shorts"].get("enabled", True) else None
        _deliver(cfg, item, mp4, thumb, title, desc, tags, short)


def _hymn_library(state: dict) -> list[dict]:
    """Approved tracks of the channel's current format (hymns or original songs)."""
    if any(t.get("song") for t in state["tracks"]):
        return [t for t in state["tracks"] if t.get("song") and t["status"] == "approved"]
    return [t for t in state["tracks"] if t.get("hymn_id") and t["status"] == "approved"]


def compilation(cfg: dict, state: dict, day: dt.date, theme: str) -> None:
    cid = f"comp-{day.isoformat()}-{theme}"
    if any(m["id"] == cid for m in state["mixes"]):
        print(f"[compilation] {cid} already exists")
        return
    cc = cfg["compilations"]
    lib = sorted(_hymn_library(state), key=lambda t: t["date"], reverse=True)
    if cfg["music"].get("provider") == "suno":  # new style only: never mix in the older songs
        lib = [t for t in lib if t.get("maker") == "suno"]
        if len(lib) < cc["min_suno_tracks"]:
            print(f"[compilation] only {len(lib)} new-style songs so far; none made")
            return
    if len(lib) < cc["min_tracks"]:
        slack.post(f"📼 {theme.title()} compilation skipped: only {len(lib)} approved hymn(s) so far "
                   f"(need {cc['min_tracks']}). It starts once the library grows.")
        state["mixes"].append({"id": cid, "kind": "mix", "comp": theme, "week": cid, "status": "skipped-few"})
        return
    rng = random.Random(cid)
    newest, rest = lib[0], lib[1:]
    rng.shuffle(rest)
    order, total = [], 0.0
    target = cc["minutes"] * 60
    while total < target and len(order) < 60:  # loop the library until the target length is reached
        for t in ([newest] + rest) if not order else (rng.sample(lib, len(lib))):
            if order and order[-1]["id"] == t["id"]:
                continue
            order.append(t)
            total += t["seconds"] - cc["crossfade_seconds"]
            if total >= target:
                break
    storage = get_storage()
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        files = {}
        for t in {t["id"]: t for t in order}.values():
            files[t["id"]] = storage.get(t["tag"], tmp / t["id"]) / "audio.mp3"
        starts = video.make_mix([files[t["id"]] for t in order], tmp / "mix.mp3", cc["crossfade_seconds"])
        comps = seo.SONG_COMPILATIONS if is_songs(cfg) else seo.COMPILATIONS
        mix_art = art.generate(cfg, {"art_scene": comps[theme]["scene"]}, tmp / "art.png")
        storage.put(cid, [tmp / "mix.mp3", mix_art], title=f"{theme.title()} compilation {day}")
        length = video.duration(tmp / "mix.mp3")
        title = (seo.song_compilation_title(theme, length) if is_songs(cfg)
                 else seo.compilation_title(theme, length, day))
        chapters = [(s, t["title"]) for s, t in zip(starts, order)]
        ts = slack.post(f"📼 *{title}*\n{len(order)} tracks ({len({t['id'] for t in order})} different)  ·  "
                        f"{_mmss(length)}\nReact ✅ to publish it, ❌ to skip.")
        slack.upload(mix_art, ts, title="compilation art")
    state["mixes"].append({"id": cid, "kind": "mix", "comp": theme, "week": cid, "status": "pending",
                           "title": title, "tag": cid, "slack_ts": ts, "chapters": chapters,
                           "n_hymns": len({t["id"] for t in order}), "seconds": round(length, 1),
                           "songs": is_songs(cfg),
                           "track_ids": [t["id"] for t in order]})


def publish_compilation(cfg: dict, item: dict) -> None:
    slack.post("⏳ Approved — rendering the compilation video (long ones take a few minutes)…", item["slack_ts"])
    theme = item["comp"]
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        get_storage().get(item["tag"], tmp)
        if item.get("songs"):
            label = seo.SONG_COMPILATIONS[theme]["label"]
        else:
            label = {"sleep": "Lofi Hymns for Sleep", "study": "Lofi Hymns for Study",
                     "sunday": "Sunday Morning Lofi Hymns"}[theme]
        mp4 = video.render_video(tmp / "art.png", tmp / "mix.mp3", tmp / "mix.mp4", label, cfg["brand"],
                                 size=(1920, 1080), crf=22)
        thumb = video.thumbnail(tmp / "art.png", tmp / "thumb.jpg", label,
                                subtitle=seo.dur_label(item["seconds"]).upper())
        if item.get("songs"):
            desc = seo.song_compilation_description(cfg, theme, item["chapters"], item["n_hymns"])
            tags = seo.song_compilation_tags(theme)
        else:
            desc = seo.compilation_description(cfg, theme, item["chapters"], item["n_hymns"])
            tags = seo.compilation_tags(theme)
        _deliver(cfg, item, mp4, thumb, item["title"], desc, tags)


def hymn_ep(cfg: dict, state: dict, day: dt.date, maker: str | None = None) -> None:
    """Sunday Spotify/DistroKid kit from this week's new songs. Suno songs and older ones are separate releases."""
    if any(e.get("created") == day.isoformat() and e.get("maker") == maker for e in state["eps"]):
        return
    w = cfg["weekly"]
    ready = [t for t in _hymn_library(state) if not t.get("ep_id") and t.get("maker") == maker
             and t.get("publish_on", "") <= day.isoformat()][:14]  # next week's songs are uploaded early: not yet
    if not ready:
        return
    if len(ready) < w["min_tracks"]:
        slack.post(f"💿 Spotify kit skipped: only {len(ready)} new approved hymn(s) this week "
                   f"(need {w['min_tracks']}). They'll roll into next week's release.")
        return
    n = state["counters"].get("hymn_ep", 0) + 1
    ep_name = w["ep_name_template"].format(n=n)
    storage = get_storage()
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        kit_dir = tmp / "kit"
        kit_dir.mkdir()
        cover = art.generate(cfg, {"art_scene": ready[0]["song"]["art_scene"] if maker == "suno" else
                                  "an old open Bible resting on a rocking chair on the porch at dusk, "
                                                "warm string lights, fireflies, misty mountains"}, tmp / "art.png")
        lines, credits, hymns = [], [], []
        for i, t in enumerate(ready, 1):
            d = storage.get(t["tag"], tmp / t["id"])
            safe = "".join(ch for ch in t["title"] if ch.isalnum() or ch in " -'").strip()
            video.to_master(d / "audio.mp3", kit_dir / f"{i:02d} - {safe}.flac")
            if t.get("song"):
                lines.append(f"{i:02d}. {t['title']}")
                if t["song"].get("hymn_credit"):
                    hymns.append(f"  {i:02d}. {t['title']}: {t['song']['hymn_credit']}")
                credits.append(f"[{t['title']}] ({t['song']['scripture']})\n{songs.lyrics_text(t['song'])}")
            else:
                h = hymn.by_id(t["hymn_id"])
                lines.append(f"{i:02d}. {t['title']} (Lofi Hymn)")
                credits.append(f"{t['title']}: {h.get('credit', '')}")
        video.square_cover(cover, kit_dir / "cover-3000x3000.jpg")
        if ready[0].get("song"):
            (kit_dir / "RELEASE-INFO.txt").write_text(
                f"Release title: {ep_name}\nArtist: {cfg['artist']}\n"
                f"Type: {'EP' if len(ready) <= 6 else 'Album'}\nGenre: Christian & Gospel\n\n"
                "Tracklist (upload in this order)\n" + "\n".join(lines) + "\n\n"
                "Songwriter: your legal name (the songs are original). Not covers.\n"
                + ("These are PUBLIC-DOMAIN hymns, not original songs and not licensed covers. Credit the writers below,\n"
                   "with your legal name as arranger, and pick DistroKid's public-domain option if it asks:\n"
                   + "\n".join(hymns) + "\n" if hymns else "") +
                f"DistroKid AI disclosure: answer YES (music and vocals made with {'Suno, Pro' if maker == 'suno' else 'Eleven Music by ElevenLabs, commercial'}\n"
                "plan; lyrics written with AI assistance). No explicit content.\n"
                "Stores: untick Tidal, which turns away fully AI-made songs. Leave Spotify and Apple Music on.\n"
                "Release date = 1 week out. Skip the YouTube Content ID add-on (it can claim your own videos).\n\n"
                "Lyrics (paste into DistroKid's lyrics field if you like)\n\n" + "\n\n".join(credits) + "\n",
                encoding="utf-8")
        else:
            (kit_dir / "RELEASE-INFO.txt").write_text(
            f"Release title: {ep_name}\nArtist: {cfg['artist']}\n"
            f"Type: {'EP' if len(ready) <= 6 else 'Album'}\n"
            "Genre: Christian & Gospel (secondary: Hip Hop/Rap) — or 'Lo-Fi' if offered\n\n"
            "Tracklist (upload in this order)\n" + "\n".join(lines) + "\n\n"
            "These are new arrangements of PUBLIC-DOMAIN hymns (melody and harmony published before 1931).\n"
            "When DistroKid asks about covers, choose its public-domain option (no cover license is needed),\n"
            "and credit the original composer below, with your legal name as arranger.\n\n"
            "Original credits\n" + "\n".join(credits) + "\n\n"
            "DistroKid AI disclosure — answer YES for AI-generated audio (the drum grooves are made with\n"
            "Eleven Music by ElevenLabs, commercial plan). Lyrics: none (instrumental).\n"
            "No explicit content, release date = 1 week out.\n"
            "Skip DistroKid's YouTube Content ID add-on (it can claim your own videos).\n", encoding="utf-8")
        kit = tmp / f"{ep_name.replace(',', '').replace(' ', '_')}_DistroKid_kit.zip"
        with zipfile.ZipFile(kit, "w", zipfile.ZIP_STORED) as z:
            for f in sorted(kit_dir.iterdir()):
                z.write(f, f.name)
        storage.put(f"hymn-ep-{n}", [kit], title=f"{ep_name} — DistroKid kit")
        ets = slack.post(
            f"💿 *Spotify release kit: {ep_name}* ({len(ready)} songs)\n"
            f"Download: {storage.url(f'hymn-ep-{n}')}\n"
            "On a computer: distrokid.com → Upload → drop in the FLACs and cover, copy details from "
            "RELEASE-INFO.txt (it explains the public-domain and AI questions). About 5 minutes.")
    state["eps"].append({"id": f"hymn-ep-{n}", "n": n, "name": ep_name, "track_ids": [t["id"] for t in ready], "maker": maker,
                         "slack_ts": ets, "created": day.isoformat()})
    for t in ready:
        t["ep_id"] = f"hymn-ep-{n}"
    state["counters"]["hymn_ep"] = n


# ================================================================ Still Chosen (original songs)

def create_song_track(cfg: dict, state: dict, day: dt.date, attempt: int = 0,
                      preview: bool = False) -> dict | None:
    """preview=True makes an extra song (from the Preview workflow): same Slack flow, ✅ publishes it as a
    bonus upload, and it never stands in for the day's scheduled song."""
    month = day.strftime("%Y-%m")
    n_prev = sum(1 for t in state["tracks"] if t["date"] == day.isoformat() and t.get("preview"))
    rng = random.Random(f"song-{day.isoformat()}-{attempt}" + (f"-p{n_prev}" if preview else ""))
    song = songs.write_song(cfg, day, state, rng)
    P = songs.persona(cfg)
    chunks = songs.build_plan(song, song["style"], song["voice"], song["bpm"],
                              max_seconds=cfg["schedule"].get("song_max_seconds", 230), styles=P.STYLES)
    seconds = sum(c["duration_ms"] for c in chunks) / 1000
    budget = cfg["music"]["monthly_minutes_budget"]
    used = st.minutes_used(state, month)
    if used + seconds / 60 > budget:
        slack.post(f"⚠️ Monthly music budget reached ({used:.0f}/{budget} min). "
                   f"No new song for {day:%b %d}. It resets next month — or raise "
                   "`monthly_minutes_budget` in config.yaml if you upgrade your ElevenLabs plan.")
        return None
    tid = f"{day.isoformat()}-p{n_prev + 1}" if preview else day.isoformat() + (f"-r{attempt}" if attempt else "")
    tag = f"track-{tid}"
    lyrics = songs.lyrics_text(song)
    fallback_prompt = (f"{P.STYLES[song['style']]['label']}, {', '.join(P.STYLES[song['style']]['styles'])}, "
                       f"{song['voice']}, about {song['bpm']} BPM, polished radio-ready mix. Lyrics:\n{lyrics}")
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        music.compose_song(cfg, chunks, tmp / "audio.mp3", fallback_prompt)
        st.add_usage(state, month, seconds)
        image = art.generate(cfg, {"art_scene": song["art_scene"], "title": song["title"]}, tmp / "art.png")
        song["chunks"] = [{"start": c["_start"], "end": c["_start"] + c["duration_ms"] / 1000,
                           "name": c["_name"], "lines": c["_lines"]} for c in chunks]
        (tmp / "concept.json").write_text(songs.json_safe(song))
        get_storage().put(tag, [tmp / "audio.mp3", image, tmp / "concept.json"], title=f"{song['title']} ({tid})")
        real_len = video.duration(tmp / "audio.mp3")
        used = st.minutes_used(state, month)
        note = "\n_(Claude was unavailable — used a backup song)_" if song.get("fallback") else ""
        head = "🎧 *Preview (bonus song)*: " if preview else "🎶 "
        skip = "❌ to discard it" if preview else "❌ to skip today"
        ts = slack.post(
            f"{head}*{song['title']}* · {song['style_label']} · {song['voice']}  ·  {day:%a %b %d}  ·  "
            f"{_mmss(real_len)}\n_{song['scripture']} · about {song['theme']}_\n"
            "▶️ Listen + lyrics + art in the thread.\n"
            f"React ✅ to publish   🔁 write a new song   {skip}\n"
            f"_Music budget: {used:.0f}/{budget} min this month_{note}")
        slack.upload(tmp / "audio.mp3", ts, title=f"{song['title']}.mp3")
        slack.upload(image, ts, title=f"{song['title']} — art")
        slack.post(f"*Lyrics*\n```{lyrics[:3500]}```", ts)
    track = {"id": tid, "kind": "track", "series": "songs", "date": day.isoformat(), "status": "pending",
             "title": song["title"], "song": song, "song_style": song["style"], "song_voice": song["voice"],
             "song_theme": song["theme"], "seconds": round(real_len, 1), "vocal": True, "tag": tag,
             "slack_ts": ts, "attempt": attempt, "created_at": dt.datetime.utcnow().isoformat() + "Z"}
    if preview:
        track["preview"] = True
    state["tracks"].append(track)
    return track


def publish_song_track(cfg: dict, item: dict, state: dict | None = None) -> None:
    if item.get("maker") != "suno":
        slack.post("⏳ Approved — rendering the lyric video and the Short…", item["slack_ts"])
    song = item["song"]
    sections = song["chunks"]
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        get_storage().get(item["tag"], tmp)
        live = song.get("persona") == "still_chosen" and concert.ready(cfg)
        mp4 = _lyric_video(cfg, item, tmp)
        thumb = (video.hook_thumbnail(tmp / "art.png", tmp / "thumb.jpg", seo.song_seo(song)["thumb_text"])
                 if song.get("persona") == "still_chosen" else
                 video.thumbnail(tmp / "art.png", tmp / "thumb.jpg", song["title"], subtitle="LYRIC VIDEO"))
        c0 = next((c for c in sections if "final chorus" in c["name"].lower()),  # slow builds: use the peak
                  next((c for c in sections if "chorus" in c["name"].lower()), sections[min(1, len(sections) - 1)]))
        short_len = min(cfg["shorts"].get("seconds", 45), max(20.0, c0["end"] - c0["start"] + 6))
        short_at = max(0.0, c0["start"] - 1.5)
        short_footage = concert.background(sections, short_at, short_len + 0.2, (1080, 1920), tmp / "live-short.mp4",
                                           item["id"] + "-short", audio=tmp / "audio.mp3") if live else None
        short_mp4 = video.render_lyric_video(tmp / "art.png", tmp / "audio.mp3", tmp / "short.mp4", sections,
                                             song["title"], cfg["brand"], size=(1080, 1920),
                                             start=short_at, seconds=short_len,
                                             vertical_title=seo.song_seo(song)["short_hook"], footage=short_footage)
        chapters = seo.song_chapters(sections)
        title = seo.song_title(song, cfg["brand"])
        more = {}
        if state and item.get("maker") == "suno":
            pid = state.get("all_songs", {}).get("id")
            more = {"hear_next": suno.hear_next(state, item),
                    "playlist": f"https://www.youtube.com/playlist?list={pid}" if pid else None}
        desc = seo.song_description(cfg, song, songs.lyrics_text(song), chapters, **more)
        tags = seo.song_tags(song)
        short = {"mp4": short_mp4, "title": seo.song_short_title(song),
                 "desc": seo.song_short_description(cfg, song), "tags": tags[:12]} \
            if cfg["shorts"].get("enabled", True) else None
        _deliver(cfg, item, mp4, thumb, title, desc, tags, short)
        if item.get("youtube_id") and item.get("maker") == "suno":
            youtube.add_captions(item["youtube_id"], video.lyrics_srt(sections))
