"""YouTube upload via the official Data API (used when youtube.mode = api)."""
from __future__ import annotations

from pathlib import Path

from .config import dry_run, env


def _client():
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    from .ytauth import stored_refresh_token

    creds = Credentials(
        token=None,
        refresh_token=stored_refresh_token() or env("YT_REFRESH_TOKEN"),
        client_id=env("YT_CLIENT_ID"),
        client_secret=env("YT_CLIENT_SECRET"),
        token_uri="https://oauth2.googleapis.com/token",
        scopes=["https://www.googleapis.com/auth/youtube.upload",
                "https://www.googleapis.com/auth/youtube"],
    )
    return build("youtube", "v3", credentials=creds, cache_discovery=False)


def check_channel(cfg: dict, yt=None) -> str:
    """Refuse to upload if the signed-in channel isn't the one config names (youtube.channel_id)."""
    want = cfg["youtube"].get("channel_id")
    yt = yt or _client()
    got = yt.channels().list(part="id,snippet", mine=True).execute()["items"][0]
    if want and got["id"] != want:
        raise RuntimeError(f"signed in to '{got['snippet']['title']}', not the configured channel {want}; "
                           "run the YouTube sign-in workflow for the right channel")
    return got["snippet"]["title"]


def clean_tags(tags: list[str], limit: int = 480) -> list[str]:
    """YouTube counts quotes around multi-word tags and the commas between tags toward its 500 characters."""
    out, total = [], 0
    for t in tags[:30]:
        t = " ".join(t.replace("<", "").replace(">", "").replace(",", " ").replace('"', "").split())
        cost = len(t) + (2 if " " in t else 0) + 1
        if not t or t in out or total + cost > limit:
            continue
        out.append(t)
        total += cost
    return out


def upload(cfg: dict, video: Path, title: str, description: str, tags: list[str],
           thumb: Path | None = None, publish_at: str | None = None) -> str:
    if dry_run():
        return "DRYRUN_VIDEO_ID"
    from googleapiclient.errors import HttpError
    from googleapiclient.http import MediaFileUpload

    yt = _client()
    check_channel(cfg, yt)
    y = cfg["youtube"]
    body = {
        "snippet": {"title": title[:100], "description": description[:4900],
                    "tags": clean_tags(tags), "categoryId": y.get("category_id", "10"),
                    "defaultLanguage": "en", "defaultAudioLanguage": "en"},
        "status": {"privacyStatus": y.get("privacy", "public"),
                   "selfDeclaredMadeForKids": False,
                   "containsSyntheticMedia": True},   # YouTube's altered/synthetic content disclosure
    }

    if publish_at:  # YouTube keeps it private and releases it at this time
        body["status"].update(privacyStatus="private", publishAt=publish_at)

    def _insert(b):
        req = yt.videos().insert(part="snippet,status", body=b,
                                 media_body=MediaFileUpload(str(video), chunksize=8 * 1024 * 1024,
                                                            resumable=True, mimetype="video/mp4"))
        resp = None
        while resp is None:
            _, resp = req.next_chunk(num_retries=5)
        return resp["id"]

    try:
        vid = _insert(body)
    except HttpError as e:
        if e.resp.status == 400 and "containsSyntheticMedia" in str(e):
            body["status"].pop("containsSyntheticMedia")
            vid = _insert(body)
        elif e.resp.status == 400 and "invalidTags" in str(e):  # tags are optional; never lose a video over them
            print("[youtube] tags rejected; uploading without them")
            body["snippet"].pop("tags")
            vid = _insert(body)
        else:
            raise
    if thumb and thumb.exists():
        try:  # custom thumbnails need a phone-verified channel; not fatal if missing
            yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(str(thumb), mimetype="image/jpeg")).execute()
        except Exception as e:
            print(f"[youtube] thumbnail skipped: {e}")
    return vid


def add_captions(vid: str, srt: str) -> bool:
    """Upload the sung lyrics as English captions (searchable, and used for auto-translate). Needs the
    youtube.force-ssl permission from the YouTube sign-in workflow; without it this is skipped."""
    if dry_run() or not srt:
        return False
    import io

    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaIoBaseUpload

    from .ytauth import stored_refresh_token
    try:
        creds = Credentials(token=None, refresh_token=stored_refresh_token() or env("YT_REFRESH_TOKEN"),
                            client_id=env("YT_CLIENT_ID"), client_secret=env("YT_CLIENT_SECRET"),
                            token_uri="https://oauth2.googleapis.com/token")  # no scopes: whatever was granted
        yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
        have = yt.captions().list(part="snippet", videoId=vid).execute().get("items", [])
        if any(c["snippet"]["trackKind"] != "asr" and c["snippet"]["language"].startswith("en") for c in have):
            return True
        yt.captions().insert(part="snippet", body={"snippet": {
            "videoId": vid, "language": "en", "name": "Lyrics", "isDraft": False}},
            media_body=MediaIoBaseUpload(io.BytesIO(srt.encode()), mimetype="application/octet-stream")).execute()
        print(f"[youtube] lyric captions added to {vid}")
        return True
    except Exception as e:  # noqa: BLE001 - captions are a bonus; never lose a video over them
        print(f"[youtube] captions skipped for {vid}: {str(e)[:200]}")
        return False


class LimitReached(RuntimeError):
    """YouTube won't take more uploads from this channel (or this app) today."""


def over_limit(e: Exception) -> bool:
    return any(k in str(e) for k in ("uploadLimitExceeded", "quotaExceeded", "exceeded the number of videos"))


def create_playlist(cfg: dict, title: str, description: str) -> str:
    if dry_run():
        return "DRYRUN_PLAYLIST_ID"
    yt = _client()
    check_channel(cfg, yt)
    return yt.playlists().insert(part="snippet,status", body={
        "snippet": {"title": title[:150], "description": description[:4900]},
        "status": {"privacyStatus": cfg["youtube"].get("privacy", "public")}}).execute()["id"]


def playlist_videos(pid: str) -> list[str]:
    """The videos YouTube says are in a playlist."""
    if dry_run():
        return []
    yt, out, token = _client(), [], None
    while True:
        r = yt.playlistItems().list(part="contentDetails", playlistId=pid, maxResults=50, pageToken=token).execute()
        out += [i["contentDetails"]["videoId"] for i in r["items"]]
        token = r.get("nextPageToken")
        if not token:
            return out


def add_to_playlist(cfg: dict, playlist: str, vid: str) -> None:
    if dry_run():
        return
    _client().playlistItems().insert(part="snippet", body={"snippet": {
        "playlistId": playlist, "resourceId": {"kind": "youtube#video", "videoId": vid}}}).execute()


def remove_from_playlist(cfg: dict, playlist: str, vid: str) -> None:
    if dry_run():
        return
    yt = _client()
    check_channel(cfg, yt)
    for i in yt.playlistItems().list(part="id", playlistId=playlist, videoId=vid, maxResults=50).execute()["items"]:
        yt.playlistItems().delete(id=i["id"]).execute()


def set_visibility(cfg: dict, vids: list[str], privacy: str) -> None:
    """Make uploaded videos private, unlisted or public."""
    if privacy not in ("private", "unlisted", "public"):
        raise ValueError(privacy)
    if dry_run():
        return
    yt = _client()
    check_channel(cfg, yt)
    for vid in vids:
        items = yt.videos().list(part="status", id=vid).execute()["items"]
        if not items:
            raise RuntimeError(f"no such video on this channel: {vid}")
        old = items[0]["status"]
        status = {k: old[k] for k in ("license", "embeddable", "publicStatsViewable") if k in old}
        yt.videos().update(part="status", body={"id": vid, "status": {
            **status, "privacyStatus": privacy, "selfDeclaredMadeForKids": False,
            "containsSyntheticMedia": True}}).execute()
        now = yt.videos().list(part="status", id=vid).execute()["items"][0]["status"]
        print(f"[youtube] {vid}: {old['privacyStatus']} -> {now['privacyStatus']}, "
              f"timed release: {now.get('publishAt', 'none')}")
