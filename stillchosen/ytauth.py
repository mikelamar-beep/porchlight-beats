"""Re-authorize YouTube uploads without anyone handling tokens by hand.

1. Actions → YouTube sign-in → Run workflow (blank code): the log prints a Google sign-in link.
2. Open it, choose the channel's account, Allow. The browser lands on the channel's website
   (the channel's static site, registered on the client). Copy the `code=` value from its address bar.
3. Run the workflow again with that code. The new refresh token is encrypted with YT_CLIENT_SECRET and
   stored in state/youtube_token.enc, which the uploader prefers over the YT_REFRESH_TOKEN secret.
"""
from __future__ import annotations

import base64
import hashlib
import sys
import urllib.parse
from pathlib import Path

from .config import env
from .http import request

REDIRECT = "https://mikelamar-beep.github.io/porchlight-beats-site/"  # registered on the OAuth client; a static page, so the code is never used by anything else
SCOPES = ("https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube "
          "https://www.googleapis.com/auth/youtube.force-ssl")  # force-ssl: lyric captions
TOKEN_FILE = Path(__file__).resolve().parent.parent / "state" / "youtube_token.enc"


def _fernet():
    from cryptography.fernet import Fernet
    key = base64.urlsafe_b64encode(hashlib.sha256(("porchlight:" + env("YT_CLIENT_SECRET")).encode()).digest())
    return Fernet(key)


def stored_refresh_token() -> str | None:
    if not TOKEN_FILE.exists():
        return None
    try:
        return _fernet().decrypt(TOKEN_FILE.read_bytes()).decode()
    except Exception as e:
        print(f"[ytauth] stored token unreadable: {e}")
        return None


def auth_url() -> str:
    q = {"client_id": env("YT_CLIENT_ID"), "redirect_uri": REDIRECT, "response_type": "code",
         "scope": SCOPES, "access_type": "offline", "prompt": "consent"}
    return "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode(q)


def exchange(code: str) -> None:
    code = urllib.parse.unquote(code.strip())
    if "code=" in code:
        code = urllib.parse.parse_qs(urllib.parse.urlparse(code).query)["code"][0]
    r = request("POST", "https://oauth2.googleapis.com/token", attempts=1, data={
        "code": code, "client_id": env("YT_CLIENT_ID"), "client_secret": env("YT_CLIENT_SECRET"),
        "redirect_uri": REDIRECT, "grant_type": "authorization_code"})
    rt = r.json().get("refresh_token")
    if not rt:
        sys.exit("Google didn't return a refresh token; run step 1 again (the link forces a fresh consent).")
    TOKEN_FILE.write_bytes(_fernet().encrypt(rt.encode()))
    print("Saved a new YouTube refresh token (encrypted) to state/youtube_token.enc")
