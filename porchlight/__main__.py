"""CLI: python -m porchlight {daily|poll|weekly|selftest}"""
from __future__ import annotations

import sys
import traceback

from . import pipeline, slack
from . import state as st
from .config import env, load_config, run_url


def selftest(cfg: dict) -> None:
    """Checks every key with a cheap call and reports in Slack. Run once after setup."""
    from .http import request
    results = []

    def check(name, fn):
        try:
            fn()
            results.append(f"✅ {name}")
        except Exception as e:
            results.append(f"❌ {name}: {str(e)[:200]}")

    check("Slack", lambda: slack.post("👋 Porchlight Beats setup check running…"))
    check("Claude (Anthropic)", lambda: request(
        "POST", "https://api.anthropic.com/v1/messages", attempts=1,
        headers={"x-api-key": env("ANTHROPIC_API_KEY"), "anthropic-version": "2023-06-01",
                 "content-type": "application/json"},
        json={"model": cfg["concept"]["model"], "max_tokens": 5,
              "messages": [{"role": "user", "content": "Say ok"}]}))
    check("OpenAI images", lambda: request(
        "GET", f"https://api.openai.com/v1/models/{cfg['art']['model']}", attempts=1,
        headers={"Authorization": f"Bearer {env('OPENAI_API_KEY')}"}))
    check("ElevenLabs", lambda: request(
        "GET", "https://api.elevenlabs.io/v1/user/subscription", attempts=1,
        headers={"xi-api-key": env("ELEVENLABS_API_KEY")}))
    if cfg["youtube"].get("mode") == "api":
        def yt():
            from .youtube import _client
            _client().channels().list(part="snippet", mine=True).execute()
        check("YouTube API", yt)
    else:
        results.append("ℹ️ YouTube: manual mode (finished MP4s arrive in Slack)")
    msg = "*Setup check*\n" + "\n".join(results)
    print(msg)
    try:
        slack.post(msg)
    except Exception:
        pass
    if any(r.startswith("❌") for r in results):
        sys.exit(1)


def main() -> None:
    cmd = sys.argv[1] if len(sys.argv) > 1 else "daily"
    cfg = load_config()
    try:
        if cmd == "daily":
            pipeline.daily(cfg)
        elif cmd == "poll":
            pipeline.poll(cfg)
        elif cmd == "weekly":
            state = st.load()
            pipeline.weekly(cfg, state, pipeline.now(cfg).date())
            st.save(state)
        elif cmd == "selftest":
            selftest(cfg)
        else:
            raise SystemExit(f"unknown command {cmd}")
    except SystemExit:
        raise
    except Exception as e:
        traceback.print_exc()
        try:
            slack.post(f"⚠️ Porchlight Beats `{cmd}` hit an error: {str(e)[:300]}\n"
                       f"It will retry on the next run. Logs: {run_url()}")
        except Exception:
            pass
        sys.exit(1)


if __name__ == "__main__":
    main()
