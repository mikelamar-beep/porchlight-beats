"""CLI: python -m porchlight {daily|poll|weekly|selftest|preview [hymn_id] [seconds]}"""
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


def preview(cfg: dict, hymn_id: str | None, seconds: int) -> None:
    """Make one hymn arrangement and post the MP3 to Slack. Nothing is published or added to the queue."""
    import datetime as dt
    import random
    import tempfile
    from pathlib import Path

    from . import concept, hymn, music
    state = st.load()
    day = pipeline.now(cfg).date()
    if pipeline.is_songs(cfg):  # original-song format: write and produce one song, post it, queue nothing
        from . import songs
        song = songs.write_song(cfg, day, state, random.Random())
        chunks = songs.build_plan(song, song["style"], song["voice"], song["bpm"],
                                  max_seconds=cfg["schedule"].get("song_max_seconds", 230))
        secs = sum(c["duration_ms"] for c in chunks) / 1000
        lyrics = songs.lyrics_text(song)
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "song.mp3"
            music.compose_song(cfg, chunks, out, f"{song['style_label']}, {song['voice']}. Lyrics:\n{lyrics}")
            st.add_usage(state, day.strftime("%Y-%m"), secs)
            st.save(state)
            ts = slack.post(f"🎧 *Preview:* {song['title']} · {song['style_label']} · {song['voice']} · "
                            f"{song['scripture']} (not queued, nothing gets published)")
            slack.upload(out, ts, title=f"{song['title']} (preview).mp3")
            slack.post(f"*Lyrics*\n```{lyrics[:3500]}```", ts)
        print(song["title"], song["style"], secs)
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
            slack.post(f"⚠️ Porchlight Beats `{cmd}` hit an error: {str(e)[:300]}\n"
                       f"It will retry on the next run. Logs: {run_url()}")
        except Exception:
            pass
        sys.exit(1)


if __name__ == "__main__":
    main()
