"""CLI: python -m stillchosen {daily|poll|drip|weekly|selftest|preview [hymn_id] [seconds]}"""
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

    check("Slack", lambda: slack.post("👋 Still Chosen setup check running…"))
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


def preview(cfg: dict, hymn_id: str | None, seconds: int) -> None:
    """Make one hymn arrangement and post the MP3 to Slack. Nothing is published or added to the queue."""
    import datetime as dt
    import random
    import tempfile
    from pathlib import Path

    from . import concept, hymn, music
    state = st.load()
    day = pipeline.now(cfg).date()
    if pipeline.is_songs(cfg):  # original-song format: a bonus song that goes through the normal ✅ flow
        track = pipeline.create_song_track(cfg, state, day, preview=True)
        st.save(state)
        print(track and (track["id"], track["title"]))
        return
    h = hymn.by_id(hymn_id) if hymn_id else hymn.pick(state, day, random.Random())
    c = concept.make_hymn_concept(cfg, h, day)
    bpm = random.randint(*cfg["schedule"].get("bpm", [72, 80]))
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        drums = music.generate_drums(cfg, bpm, c["drum_flavor"], seconds, tmp / "drums.mp3")
        st.add_usage(state, day.strftime("%Y-%m"), seconds)
        st.save(state)
        info = hymn.render_track(h, drums, bpm, tmp / f"{h['id']}.mp3", seed=random.randint(0, 10**6))
        ts = slack.post(f"🎧 *Preview:* {h['title']} as a lofi hymn · {info['bpm']:.0f} BPM · "
                        f"{info['seconds']:.0f}s (not queued, nothing gets published)\n"
                        f"_Drums: {c['drum_flavor']}_")
        slack.upload(tmp / f"{h['id']}.mp3", ts, title=f"{h['title']} (preview).mp3")
        slack.upload(drums, ts, title="drum groove only.mp3")
    print(info)


VOICE_PROMPTS = {
    "female": "A cappella solo female vocalist with a soft, warm, breathy voice, singing a slow, gentle, "
              "wordless hymn-like melody on 'ooh', intimate close-mic dry studio recording. Voice only: "
              "no instruments, no backing vocals, no harmonies, no reverb, no effects.",
    "male": "A cappella solo male vocalist with a warm, gentle baritone voice, singing a slow, wordless "
            "hymn-like melody on 'ooh', intimate close-mic dry studio recording. Voice only: no instruments, "
            "no backing vocals, no harmonies, no reverb, no effects.",
}


def make_voices(cfg: dict, force: bool = False) -> list:
    """Creates the channel's two singer 'timbre prompts' with Eleven Music (once), keeping the
    10 most clearly sung seconds of each. Every hymn vocal is sung in these voices."""
    import subprocess

    import librosa
    import numpy as np

    from . import music, vocals
    from .config import dry_run
    from .music import request
    made = []
    vocals.VOICE_DIR.mkdir(parents=True, exist_ok=True)
    for name, prompt in VOICE_PROMPTS.items():
        mp3 = vocals.VOICE_DIR / vocals.VOICES[name]["file"]
        if mp3.exists() and not force:
            continue
        raw = mp3.with_name(f"{name}-raw.mp3")
        if dry_run():
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                            f"sine=f={220 if name == 'female' else 130}:d=24", str(raw)], check=True)
            r = None
        else:
            r = request("POST", music.URL, params={"output_format": "mp3_44100_192"},
                    headers={"xi-api-key": env("ELEVENLABS_API_KEY"), "Content-Type": "application/json"},
                    json={"prompt": prompt, "music_length_ms": 24000, "model_id": cfg["music"]["model_id"]},
                    timeout=600, attempts=3)
        if r is not None:
            raw.write_bytes(r.content)
        state = st.load()
        st.add_usage(state, pipeline.now(cfg).strftime("%Y-%m"), 24)
        st.save(state)
        y, sr = librosa.load(str(raw), sr=16000, mono=True)
        f0, voiced, _ = librosa.pyin(y, fmin=70, fmax=1000, sr=sr, frame_length=1024, hop_length=320)
        win = int(10 * sr / 320)
        score = np.convolve(voiced.astype(float), np.ones(win), "valid")
        start = float(np.argmax(score) * 320 / sr) if len(score) else 0.0
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{start:.2f}", "-t", "10", "-i", str(raw),
                        "-af", "afade=t=in:d=0.05,afade=t=out:st=9.8:d=0.2", "-b:a", "192k", str(mp3)], check=True)
        raw.unlink()
        for old in (mp3.with_suffix(".wav"), mp3.with_suffix(".json")):
            old.unlink(missing_ok=True)
        made.append(mp3)
    return made


def vocal_test(cfg: dict) -> None:
    """Three short sung demos posted to Slack: female solo, male solo, 4-part choir."""
    import time
    import random
    import tempfile
    from pathlib import Path

    from . import hymn, music, vocals
    made = make_voices(cfg)
    ts = slack.post("🎤 *Sung hymn test* — three short demos are on the way (each takes a while to sing on "
                    "GitHub's computers). Pass 1 is instrumental, then the verse is sung.")
    for f in made:
        slack.upload(f, ts, title=f"voice: {f.stem}.mp3")
    demos = [("amazing_grace", "female", 120), ("it_is_well_with_my_soul", "male", 150), ("silent_night", "choir", 110)]
    for hid, mode, secs in demos:
        h = hymn.by_id(hid)
        t0 = time.time()
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            bpm = random.randint(72, 78)
            drums = music.generate_drums(cfg, bpm, "soft brushed snare, warm muted kick, gentle shaker", secs,
                                         tmp / "drums.mp3")
            state = st.load()
            st.add_usage(state, pipeline.now(cfg).strftime("%Y-%m"), secs)
            st.save(state)
            out = tmp / f"{hid}-{mode}.mp3"
            info = hymn.render_track(h, drums, bpm, out, seed=7, vocal_mode=mode)
            mins = (time.time() - t0) / 60
            who = {"female": "soft female voice", "male": "warm male voice", "choir": "4-part choir"}[mode]
            slack.upload(out, ts, title=f"{h['title']} — sung ({who}).mp3")
            slack.post(f"↑ *{h['title']}*, verse 1 sung by the {who}, starts at "
                       f"{info['pass_starts'][info['sung'][0]['pass']]:.0f}s · rendered in {mins:.0f} min", ts)
        print(hid, mode, info, f"{mins:.1f} min")


def approve(cfg: dict, item_id: str) -> None:
    """Approve and publish a queued item without a Slack reaction (e.g. when you approve in chat)."""
    state = st.load()
    item = next(i for i in state["tracks"] + state["mixes"] if i["id"] == item_id)
    item["status"] = "approved"
    item["decided_at"] = pipeline.now(cfg).isoformat()
    st.save(state)
    slack.post("✅ Approved (outside Slack).", item["slack_ts"])
    if item["kind"] == "track" and item.get("song"):
        pipeline.publish_song_track(cfg, item)
    elif item["kind"] == "track" and item.get("hymn_id"):
        pipeline.publish_hymn_track(cfg, item)
    elif item["kind"] == "track":
        pipeline.publish_track(cfg, item)
    elif item.get("comp"):
        pipeline.publish_compilation(cfg, item)
    else:
        pipeline.publish_mix(cfg, item, state)
    st.save(state)
    print(item_id, item.get("youtube_id"), item.get("short_id"))


LOGO_STYLE = ("Professional channel logo for a Christian worship music brand, centered icon on a solid "
              "background, bold simple shapes that read clearly at 98x98 pixels, flat vector style with soft "
              "warm glow, high contrast, no text, no letters, no words, no watermark. Concept: ")
LOGOS = [
    ("lantern-cross", "a glowing old-fashioned porch lantern whose warm light forms a subtle cross, deep navy "
                      "background, amber and gold light"),
    ("porch-badge", "a round badge showing a front porch with a rocking chair under a string of warm lights, "
                    "a small cross on the gable, dusk purple and amber palette"),
    ("mountain-sunrise", "layered blue mountain ridges with a sunrise behind them and a simple cross rising "
                         "in the sun, gold and deep blue palette"),
    ("bulb-dove", "a single glowing porch light bulb with a small white dove in flight inside its glow, "
                  "charcoal background, warm amber light"),
    ("open-bible-light", "an open Bible whose pages give off warm light shaped like rays, set on a porch "
                         "railing silhouette, deep green and gold palette"),
]
BANNER_STYLE = ("Wide cinematic YouTube banner background, painterly warm illustration, the center third kept "
                "calm and uncluttered (dark sky or soft bokeh) so text can sit on it, no text, no letters, "
                "no people's faces. Scene: ")
BANNERS = [
    ("porch-dusk", "a Southern front porch at dusk in the North Georgia mountains, string lights, rocking chairs, "
                   "fireflies, misty blue ridges and a fading amber sky"),
    ("church-valley", "a small white country church with its windows glowing at golden hour, seen across a "
                      "valley of autumn trees, soft sun rays"),
    ("sunrise-ridges", "sunrise over layered Blue Ridge mountains, mist in the valleys, gold light breaking "
                       "through clouds, a lone porch lantern in the foreground"),
    ("starry-porch", "a quiet porch at night under a sky full of stars, a single lantern and an open Bible on a "
                     "small table, deep blue and amber tones"),
    ("candle-hymnal", "close, warm, shallow-focus scene of candles and an old leather hymnal on a wooden porch "
                      "table, bokeh string lights behind, rich amber and brown tones"),
]


def brand_kit(cfg: dict) -> None:
    """Five logo and five banner options, posted to Slack and saved to assets/brand/."""
    from pathlib import Path

    from . import art, video
    out = Path(__file__).resolve().parent.parent / "assets" / "brand"
    out.mkdir(parents=True, exist_ok=True)
    ts = slack.post("🎨 *Still Chosen brand options*: 5 logos and 5 banners coming up. Reply with your picks.")
    for i, (name, concept) in enumerate(LOGOS, 1):
        raw = out / f"logo-{i}-{name}-raw.png"
        art.generate(cfg, {"raw_prompt": LOGO_STYLE + concept, "size": "1024x1024", "quality": "high"}, raw)
        final = out / f"logo-{i}-{name}.png"
        video._run(["-i", str(raw), "-vf", "scale=800:800:flags=lanczos", str(final)])
        raw.unlink()
        slack.upload(final, ts, title=f"Logo {i}: {name}")
    for i, (name, concept) in enumerate(BANNERS, 1):
        raw = out / f"banner-{i}-{name}-raw.png"
        art.generate(cfg, {"raw_prompt": BANNER_STYLE + concept, "size": "1536x1024", "quality": "high"}, raw)
        bg = out / f"banner-{i}-{name}-bg.png"
        video._run(["-i", str(raw), "-vf", "scale=2560:1440:force_original_aspect_ratio=increase,crop=2560:1440,"
                    "eq=brightness=-0.04", str(bg)])
        layer = video._text_layer(out / "text.png", 2560, 1440, [
            ("Still Chosen", 120, "center", "560"),
            ("New Christian songs every day", 54, "center", "720")])
        final = out / f"banner-{i}-{name}.png"
        video._run(["-i", str(bg), "-i", str(layer), "-filter_complex", "[0][1]overlay=0:0", str(final)])
        for f in (raw, bg, out / "text.png"):
            f.unlink(missing_ok=True)
        slack.upload(final, ts, title=f"Banner {i}: {name}")


def channel_scan(channel_id: str) -> None:
    """Writes a public channel's videos (titles, descriptions, stats, tags, captions list) to
    research/<channel_id>.json, for studying a channel's songs and voice."""
    import json
    from pathlib import Path

    from . import youtube
    yt = youtube._client()
    ch = yt.channels().list(part="snippet,statistics,contentDetails,brandingSettings", id=channel_id).execute()["items"][0]
    uploads = ch["contentDetails"]["relatedPlaylists"]["uploads"]
    ids, token = [], None
    while True:
        r = yt.playlistItems().list(part="contentDetails", playlistId=uploads, maxResults=50, pageToken=token).execute()
        ids += [i["contentDetails"]["videoId"] for i in r["items"]]
        token = r.get("nextPageToken")
        if not token:
            break
    videos = []
    for k in range(0, len(ids), 50):
        r = yt.videos().list(part="snippet,statistics,contentDetails,topicDetails",
                             id=",".join(ids[k:k + 50])).execute()
        for v in r["items"]:
            sn = v["snippet"]
            videos.append({"id": v["id"], "title": sn["title"], "published": sn["publishedAt"],
                           "description": sn.get("description", ""), "tags": sn.get("tags", []),
                           "duration": v["contentDetails"]["duration"], "stats": v.get("statistics", {}),
                           "category": sn.get("categoryId")})
    out = Path(__file__).resolve().parent.parent / "research"
    out.mkdir(exist_ok=True)
    data = {"channel": {"title": ch["snippet"]["title"], "description": ch["snippet"].get("description", ""),
                        "stats": ch.get("statistics", {}), "keywords": ch.get("brandingSettings", {})
                        .get("channel", {}).get("keywords", "")}, "videos": videos}
    (out / f"{channel_id}.json").write_text(json.dumps(data, indent=2, ensure_ascii=False))
    print(f"{ch['snippet']['title']}: {len(videos)} videos")


def main() -> None:
    cmd = sys.argv[1] if len(sys.argv) > 1 else "daily"
    cfg = load_config()
    try:
        if cmd == "daily":
            pipeline.daily(cfg)
        elif cmd == "poll":
            pipeline.poll(cfg)
        elif cmd == "visibility":  # visibility private ID ID ...
            from . import youtube
            youtube.set_visibility(cfg, sys.argv[3:], sys.argv[2])
        elif cmd == "drip":
            pipeline.drip(cfg)
        elif cmd == "tiktok":
            from . import tiktok
            tiktok.make_all(cfg, st.load(), st.save)
        elif cmd == "suno":  # the song's JSON, download link and day arrive as environment variables
            import json
            import os

            from . import suno
            t = suno.add(cfg, json.loads(os.environ["SUNO_SONG"]), os.environ["SUNO_AUDIO_URL"],
                         os.environ["SUNO_DAY"])
            print(t["id"], t["title"], t["status"])
        elif cmd == "weekly":
            state = st.load()
            pipeline.weekly(cfg, state, pipeline.now(cfg).date())
            st.save(state)
        elif cmd == "selftest":
            selftest(cfg)
        elif cmd == "ytauth":
            from . import ytauth
            code = sys.argv[2] if len(sys.argv) > 2 else ""
            if code == "whoami":
                from . import youtube
                me = youtube._client().channels().list(part="id,snippet", mine=True).execute()["items"][0]
                print("SIGNED-IN CHANNEL:", me["snippet"]["title"], me["id"])
            elif code:
                ytauth.exchange(code)
                from . import youtube
                try:
                    print("SIGNED-IN CHANNEL:", youtube.check_channel(cfg), "(matches config)")
                except Exception as e:  # noqa: BLE001
                    print("CHANNEL CHECK:", e)
            else:
                import os
                cid = os.environ.get("YT_CLIENT_ID", "")
                print("client id is the Still Chosen Uploader client:",
                      cid.startswith("199806272480-6rsgv6ul"), "| secret ends:",
                      os.environ.get("YT_CLIENT_SECRET", "")[-4:] == "egYa" and "newer" or "older/other")
                print("OPEN THIS LINK:", ytauth.auth_url())
                # GitHub masks the client id in logs, which breaks the link there, so send it to Slack too
                slack.post(f"🔑 <{ytauth.auth_url()}|Tap here to approve YouTube> and choose the Still Chosen channel.\n"
                           "Then copy the whole address of the page you land on, open "
                           "<https://github.com/mikelamar-beep/porchlight-beats/actions/workflows/ytauth.yml|this page>, "
                           "tap *Run workflow*, paste it in the box and run it.")
                print("link sent to Slack")
        elif cmd == "ytwhoami":
            from . import youtube
            yt = youtube._client()
            me = yt.channels().list(part="id,snippet", mine=True).execute()["items"][0]
            print("SIGNED-IN CHANNEL:", me["snippet"]["title"], me["id"])
        elif cmd == "brandkit":
            brand_kit(cfg)
        elif cmd == "scan":
            channel_scan(sys.argv[2])
        elif cmd == "optimize":
            from . import optimize
            optimize.run(cfg, sys.argv[2] if len(sys.argv) > 2 else "preview")
        elif cmd == "approve":
            approve(cfg, sys.argv[2])
        elif cmd == "voices":
            print(make_voices(cfg, force="--force" in sys.argv))
        elif cmd == "vocaltest":
            vocal_test(cfg)
        elif cmd == "preview":
            hid = sys.argv[2] if len(sys.argv) > 2 and sys.argv[2] not in ("", "random") else None
            secs = int(sys.argv[3]) if len(sys.argv) > 3 and sys.argv[3] else 120
            preview(cfg, hid, secs)
        else:
            raise SystemExit(f"unknown command {cmd}")
    except SystemExit:
        raise
    except Exception as e:
        traceback.print_exc()
        try:
            slack.post(f"⚠️ Still Chosen `{cmd}` hit an error: {str(e)[:300]}\n"
                       f"It will retry on the next run. Logs: {run_url()}")
        except Exception:
            pass
        sys.exit(1)


if __name__ == "__main__":
    main()
