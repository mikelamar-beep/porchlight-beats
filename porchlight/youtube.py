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


def upload(cfg: dict, video: Path, title: str, description: str, tags: list[str],
           thumb: Path | None = None) -> str:
    if dry_run():
        return "DRYRUN_VIDEO_ID"
    from googleapiclient.errors import HttpError
    from googleapiclient.http import MediaFileUpload

    yt = _client()
    y = cfg["youtube"]
    body = {
        "snippet": {"title": title[:100], "description": description[:4900],
                    "tags": tags[:30], "categoryId": y.get("category_id", "10")},
        "status": {"privacyStatus": y.get("privacy", "public"),
                   "selfDeclaredMadeForKids": False,
                   "containsSyntheticMedia": True},   # YouTube's altered/synthetic content disclosure
    }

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
        else:
            raise
    if thumb and thumb.exists():
        try:  # custom thumbnails need a phone-verified channel; not fatal if missing
            yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(str(thumb), mimetype="image/jpeg")).execute()
        except Exception as e:
            print(f"[youtube] thumbnail skipped: {e}")
    return vid
