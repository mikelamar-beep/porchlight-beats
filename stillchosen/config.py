"""Loads config.yaml and environment settings."""
from __future__ import annotations

import os
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent


def load_config(path: Path | None = None) -> dict:
    path = path or Path(os.environ.get("STILLCHOSEN_CONFIG", ROOT / "config.yaml"))
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def dry_run() -> bool:
    """Dry run replaces every external API with a local fake (for testing)."""
    return os.environ.get("STILLCHOSEN_DRY_RUN", "") not in ("", "0", "false", "False")


def env(name: str, required: bool = True) -> str:
    val = os.environ.get(name, "")
    if required and not val and not dry_run():
        raise RuntimeError(f"Missing required secret/env var: {name}")
    return val


def run_url() -> str:
    server = os.environ.get("GITHUB_SERVER_URL", "https://github.com")
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    run_id = os.environ.get("GITHUB_RUN_ID", "")
    return f"{server}/{repo}/actions/runs/{run_id}" if repo and run_id else "(local run)"
