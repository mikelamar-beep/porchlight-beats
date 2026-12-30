"""Bring videos that are already live up to the current SEO format (titles, descriptions, tags, thumbnails).

Copy for each song lives in data/seo_backfill.json. Before anything changes, every video's original title,
description and tags are saved once to research/seo_backup.json, and `restore` puts that text back.
Only the snippet is updated: privacy, the AI disclosure setting and stats are never touched.
"""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

from . import seo, songs, suno, video, youtube
from . import state as st
from .storage import get_storage

ROOT = Path(__file__).resolve().parent.parent
BACKUP = ROOT / "research" / "seo_backup.json"
KEEP = ("categoryId", "defaultLanguage", "defaultAudioLanguage")


def plan(cfg: dict, current: dict[str, dict]) -> dict[str, dict]:
    """{video id: {title, description, tags, thumb?}} for every live video we have copy for."""
    data = json.loads((Path(__file__).parent / "data" / "seo_backfill.json").read_text(encoding="utf-8"))
    out, state = {}, st.load()
    pid = state.get("all_songs", {}).get("id")
    link = f"https://www.youtube.com/playlist?list={pid}" if pid else None
    for t in state["tracks"]:
        copy = data["songs"].get(t["title"])
        if not copy or t.get("song", {}).get("persona") != "still_chosen":
            continue
        song = {**t["song"], "seo": copy}
        tags = seo.song_tags(song)
        if t.get("youtube_id") in current:
            out[t["youtube_id"]] = {
                "title": seo.song_title(song, cfg["brand"]), "tags": tags,
                "description": seo.song_description(cfg, song, songs.lyrics_text(song), seo.song_chapters(song["chunks"]),
                                                    playlist=link),
                "thumb": {"tag": t["tag"], "text": seo.song_seo(song)["thumb_text"]}}
        if t.get("short_id") in current:
            out[t["short_id"]] = {"title": seo.song_short_title(song), "tags": tags[:12],
                                  "description": seo.song_short_description(cfg, song)}
    for vid, v in data["videos"].items():
        if vid not in current:
            continue
        desc = current[vid]["description"]
        for old, new in v["edit"]:
            if new and new in desc:  # already applied
                continue
            if old not in desc:
                if new:
                    raise RuntimeError(f"{vid}: description no longer contains {old[:50]!r}")
                continue
            desc = desc.replace(old, new, 1)
        out[vid] = {"title": v.get("title", current[vid]["title"]), "description": desc, "tags": v["tags"]}
    for vid, v in out.items():
        assert 0 < len(v["title"]) <= 100 and len(v["description"].encode()) <= 5000, (vid, v["title"])
        assert sum(len(x) + 2 for x in v["tags"]) <= 500, vid
    return out


def plan_new(cfg: dict, current: dict[str, dict], state: dict) -> dict[str, dict]:
    """The same for the new-style (Suno) songs, public or waiting for release; their copy lives with the song."""
    out, pid = {}, state.get("all_songs", {}).get("id")
    link = f"https://www.youtube.com/playlist?list={pid}" if pid else None
    for t in state["tracks"]:
        if t.get("maker") != "suno":
            continue
        song, tags = t["song"], youtube.clean_tags(seo.song_tags(t["song"]))
        if t.get("youtube_id") in current:
            out[t["youtube_id"]] = {
                "title": seo.song_title(song, cfg["brand"]), "tags": tags,
                "description": seo.song_description(cfg, song, songs.lyrics_text(song), seo.song_chapters(song["chunks"]),
                                                    suno.hear_next(state, t), link),
                "thumb": {"tag": t["tag"], "text": seo.song_seo(song)["thumb_text"]},
                "srt": video.lyrics_srt(song["chunks"])}
        if t.get("short_id") in current:
            out[t["short_id"]] = {"title": seo.song_short_title(song), "tags": tags[:12],
                                  "description": seo.song_short_description(cfg, song)}
    return out


def _fetch(yt, cfg: dict) -> dict[str, dict]:
    ch = yt.channels().list(part="contentDetails", id=cfg["youtube"]["channel_id"]).execute()["items"][0]
    pl, ids, token = ch["contentDetails"]["relatedPlaylists"]["uploads"], [], None
    while True:
        r = yt.playlistItems().list(part="contentDetails", playlistId=pl, maxResults=50, pageToken=token).execute()
        ids += [i["contentDetails"]["videoId"] for i in r["items"]]
        token = r.get("nextPageToken")
        if not token:
            break
    out = {}
    for k in range(0, len(ids), 50):
        for v in yt.videos().list(part="snippet", id=",".join(ids[k:k + 50])).execute()["items"]:
            if v["snippet"]["channelId"] == cfg["youtube"]["channel_id"]:
                out[v["id"]] = v["snippet"]
    return out


def _update(yt, vid: str, cur: dict, new: dict) -> None:
    sn = {k: cur[k] for k in KEEP if cur.get(k)}
    sn.setdefault("defaultLanguage", "en")
    sn.setdefault("defaultAudioLanguage", "en")
    sn.update({"title": new["title"], "description": new["description"], "tags": new["tags"]})
    yt.videos().update(part="snippet", body={"id": vid, "snippet": sn}).execute()


def _same(cur: dict, new: dict) -> bool:
    return (cur["title"] == new["title"] and cur.get("description", "").strip() == new["description"].strip()
            and sorted(cur.get("tags", [])) == sorted(new["tags"]))


def run(cfg: dict, mode: str) -> None:
    yt = youtube._client()
    print("channel:", youtube.check_channel(cfg, yt))
    current = _fetch(yt, cfg)
    if mode == "restore":
        todo = json.loads(BACKUP.read_text(encoding="utf-8"))
        todo = {k: v for k, v in todo.items() if k in current}
    elif mode in ("new", "new-preview"):
        state = st.load()
        if mode == "new":
            suno.all_songs_playlist(cfg, state)
        todo = plan_new(cfg, current, state)
    else:
        todo = plan(cfg, current)
    print(f"{len(current)} live videos, {len(todo)} with new copy; not covered:",
          [v["title"] for k, v in current.items() if k not in todo])
    if mode in ("test", "apply", "new"):
        saved = json.loads(BACKUP.read_text(encoding="utf-8")) if BACKUP.exists() else {}
        for vid in todo:
            saved.setdefault(vid, {"title": current[vid]["title"], "description": current[vid].get("description", ""),
                                   "tags": current[vid].get("tags", [])})
        BACKUP.write_text(json.dumps(saved, indent=1, ensure_ascii=False), encoding="utf-8")
    if mode == "test":
        vid = next(k for k, v in todo.items() if v.get("thumb"))
        todo = {vid: todo[vid]}
    failed, thumbs = [], 0
    for vid, new in todo.items():
        print(f"{vid}  {current[vid]['title']}\n          -> {new['title']}")
        if mode.endswith("preview"):
            continue
        try:
            if not _same(current[vid], new):
                _update(yt, vid, current[vid], new)
        except Exception as e:  # noqa: BLE001 - finish the rest, then report
            failed.append(vid)
            print("   FAILED:", str(e)[:300])
            continue
        if new.get("srt"):
            youtube.add_captions(vid, new["srt"])
        if new.get("thumb"):
            try:
                from googleapiclient.http import MediaFileUpload
                with tempfile.TemporaryDirectory() as td:
                    d = get_storage().get(new["thumb"]["tag"], Path(td))
                    jpg = video.hook_thumbnail(d / "art.png", d / "hook.jpg", new["thumb"]["text"])
                    yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(str(jpg), mimetype="image/jpeg")).execute()
                    thumbs += 1
            except Exception as e:  # noqa: BLE001
                print("   thumbnail not changed:", str(e)[:300])
    if not mode.endswith("preview"):
        live = _fetch(yt, cfg)
        ok = sum(_same(live[v], n) for v, n in todo.items())
        print(f"VERIFIED {ok}/{len(todo)} live; thumbnails set {thumbs}; failed {failed}")
        for v, n in todo.items():
            if not _same(live[v], n):
                print("   MISMATCH", v, live[v]["title"])
        if failed:
            raise SystemExit(1)
