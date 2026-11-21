"""HTTP helper with retries/backoff so a flaky API call doesn't kill the day."""
from __future__ import annotations

import time

import requests

RETRY_STATUS = {408, 409, 425, 429, 500, 502, 503, 504, 529}


class APIError(RuntimeError):
    def __init__(self, msg: str, status: int | None = None, body: str = ""):
        super().__init__(msg)
        self.status = status
        self.body = body


def request(method: str, url: str, *, attempts: int = 4, timeout: int = 120, **kw) -> requests.Response:
    last: Exception | None = None
    for i in range(attempts):
        try:
            r = requests.request(method, url, timeout=timeout, **kw)
            if r.status_code in RETRY_STATUS:
                last = APIError(f"{method} {url} -> {r.status_code}", r.status_code, r.text[:500])
            elif r.status_code >= 400:
                raise APIError(f"{method} {url} -> {r.status_code}: {r.text[:500]}", r.status_code, r.text[:2000])
            else:
                return r
        except requests.RequestException as e:  # network blips
            last = e
        time.sleep(min(60, 5 * (2 ** i)))
    raise last if last else APIError(f"{method} {url} failed")
