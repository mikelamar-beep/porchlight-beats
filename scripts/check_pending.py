"""Cheap pre-check for the poll workflow (Python standard library only, no installs).

Exits fast and tells GitHub Actions whether any pending Slack post has a decision reaction,
so the heavier job (ffmpeg, uploads) only spins up when there's something to do.
"""
import json
import os
import sys
import urllib.parse
import urllib.request

DECISIONS = {"white_check_mark", "heavy_check_mark", "ballot_box_with_check", "+1",
             "x", "no_entry_sign", "-1", "repeat", "arrows_counterclockwise", "recycle"}


def out(needed: bool) -> None:
    print(f"needed={'true' if needed else 'false'}")
    gh = os.environ.get("GITHUB_OUTPUT")
    if gh:
        with open(gh, "a") as f:
            f.write(f"needed={'true' if needed else 'false'}\n")


def main() -> None:
    path = os.path.join(os.path.dirname(__file__), "..", "state", "tracks.json")
    if not os.path.exists(path):
        return out(False)
    state = json.load(open(path))
    pending = [i for i in state.get("tracks", []) + state.get("mixes", [])
               if i.get("status") == "pending" and i.get("slack_ts")]
    if not pending:
        return out(False)
    token, channel = os.environ["SLACK_BOT_TOKEN"], os.environ["SLACK_CHANNEL_ID"]
    for item in pending:
        q = urllib.parse.urlencode({"channel": channel, "timestamp": item["slack_ts"]})
        req = urllib.request.Request(f"https://slack.com/api/reactions.get?{q}",
                                     headers={"Authorization": f"Bearer {token}"})
        try:
            data = json.load(urllib.request.urlopen(req, timeout=30))
        except Exception as e:
            print(f"slack check failed ({e}); running full job to be safe")
            return out(True)
        names = {r["name"].split("::")[0] for r in data.get("message", {}).get("reactions", [])}
        if names & DECISIONS:
            return out(True)
    out(False)


if __name__ == "__main__":
    main()
    sys.exit(0)
