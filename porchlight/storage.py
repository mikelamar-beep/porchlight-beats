"""Stores audio/art/video between runs.

On GitHub, each track becomes a GitHub Release (free, permanent, no repo bloat).
In dry run, files go to ./.local_storage/.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from .config import ROOT, dry_run


class LocalStorage:
    def __init__(self) -> None:
        self.base = ROOT / ".local_storage"

    def put(self, tag: str, files: list[Path], title: str = "", notes: str = "") -> None:
        dest = self.base / tag
        dest.mkdir(parents=True, exist_ok=True)
        for f in files:
            shutil.copy2(f, dest / Path(f).name)

    def add(self, tag: str, files: list[Path]) -> None:
        self.put(tag, files)

    def get(self, tag: str, dest: Path) -> Path:
        dest.mkdir(parents=True, exist_ok=True)
        for f in (self.base / tag).iterdir():
            shutil.copy2(f, dest / f.name)
        return dest

    def url(self, tag: str) -> str:
        return str(self.base / tag)


class GitHubReleaseStorage:
    def __init__(self) -> None:
        self.repo = os.environ["GITHUB_REPOSITORY"]

    def _gh(self, *args: str) -> str:
        res = subprocess.run(["gh", *args, "--repo", self.repo], capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f"gh {' '.join(args)} failed: {res.stderr.strip()}")
        return res.stdout

    def put(self, tag: str, files: list[Path], title: str = "", notes: str = "") -> None:
        self._gh("release", "create", tag, *[str(f) for f in files],
                 "--title", title or tag, "--notes", notes or "Porchlight Beats asset storage",
                 "--latest=false")

    def add(self, tag: str, files: list[Path]) -> None:
        self._gh("release", "upload", tag, *[str(f) for f in files], "--clobber")

    def get(self, tag: str, dest: Path) -> Path:
        dest.mkdir(parents=True, exist_ok=True)
        self._gh("release", "download", tag, "-D", str(dest), "--clobber")
        return dest

    def url(self, tag: str) -> str:
        return f"https://github.com/{self.repo}/releases/tag/{tag}"


def get_storage():
    if dry_run() or not os.environ.get("GITHUB_REPOSITORY"):
        return LocalStorage()
    return GitHubReleaseStorage()
