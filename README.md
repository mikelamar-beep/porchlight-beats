# 🕯️ Still Chosen Hymns — lofi hymns, on autopilot

Every morning at 7 AM ET a public-domain hymn, rearranged as cozy lofi, lands in Slack with its artwork.
React ✅ and the full video **plus a YouTube Short** are published. Tuesdays, Thursdays and Sundays you also get a
one-hour compilation, and Sundays a ready-to-upload Spotify kit.

```
 7:00 AM  GitHub Actions wakes up
          ├─ picks today's hymn (no repeats; carols from Nov 20 to Jan 6, about every other day in December)
          ├─ ElevenLabs makes an original lofi drum groove (drums only, nothing copyrighted in the prompt)
          ├─ the real hymn melody + its public-domain 4-part harmony is played on Rhodes / bell / guitar / bass
          │  synths, locked to the drums' beat grid, through a warm lofi mix bus
          ├─ Claude writes the hymn-aware description, tags and art scene
          ├─ OpenAI paints the porch artwork
          └─ Slack: "🕯️ Amazing Grace · lofi hymn · 3:52" + audio + art
 You      react ✅ publish · 🔁 new groove + art (same hymn) · ❌ skip today
 ≤20 min  12-min video (song plays 3× with chapters) + 45-s vertical Short → YouTube (or Slack, in manual mode)
 Tue/Thu/Sun  1-hour compilation (Sleep · Study & Bible Reading · Sunday Morning) from approved hymns → Slack for ✅
 Sunday   Spotify kit (FLAC masters, 3000×3000 cover, public-domain credits) → DistroKid
```

**Why it's built this way**
- *Copyright:* every melody and harmony comes from the [Open Hymnal Project](https://openhymnal.org) and was checked
  to be published in 1930 or earlier (U.S. public domain), or released to the public domain by its arranger.
  ElevenLabs never sees a song title, lyric or melody; it only makes drums.
- *Accuracy:* AI music models can't reliably play a specific melody, so the hymn is played note-for-note from the score.
- *YouTube monetization:* one hand-approved, genuinely different arrangement a day, with compilations made from
  your library, avoids the "mass-produced / repetitive content" pattern that gets AI channels demonetized.

**Search optimization (in `stillchosen/seo.py`)**
- Titles lead with what people search: `Amazing Grace (Lofi Hymn) 🌙 Peaceful Christian Lofi for Prayer, Study & Sleep`
- The first two description lines repeat the hymn name and use case (that's what search results show),
  then the hymn's story, chapters, the public-domain first verse (lyrics searches), credits and 3 hashtags.
- Tags: `<hymn> lofi`, `<hymn> instrumental`, `lofi hymns`, `christian lofi`, `hymns for sleep` …, kept under YouTube's limit.
- Shorts: `<Hymn>, but it's a cozy lofi hymn 🌙 #shorts #lofihymns`, starting right where the melody comes in.

**Try a hymn without publishing:** Actions → **Hymn preview** → Run workflow (optionally type a hymn id like
`it_is_well_with_my_soul`). The MP3 shows up in Slack in ~5 minutes. Uses ~2 minutes of music budget.

**Add more hymns:** `git clone --depth 1 https://github.com/mzealey/openhymnal /tmp/openhymnal`, add entries to
`CURATED` in `scripts/build_hymns.py`, run `python scripts/build_hymns.py /tmp/openhymnal/Complete`.

**Switch back to original lofi beats:** set `format: "lofi"` in `config.yaml`.

**Your time:** ~1 minute a day (listen + react) and ~5 minutes on Sundays (DistroKid upload).
**Cost:** unchanged, about $27/month: ElevenLabs Creator $22 (drums use the same ~4 min/day), OpenAI ~$3–4, Claude <$1.

---

## Setup (about 45 minutes, once)

Do this on a computer. Keep a notes file open to paste keys into; you'll add them all to GitHub in Step 5.

### 1. API keys

| Service | Where | What to do | Save as |
|---|---|---|---|
| **ElevenLabs** | elevenlabs.io → sign up → subscribe to **Creator** ($22/mo; Starter does *not* allow Spotify) | Profile icon → **API Keys** → Create | `ELEVENLABS_API_KEY` |
| **OpenAI** | platform.openai.com → Settings → **Billing**: add $10 credit | **API keys** → Create new secret key | `OPENAI_API_KEY` |
| **Anthropic (Claude)** | console.anthropic.com → **Billing**: add $5 credit | **API Keys** → Create Key | `ANTHROPIC_API_KEY` |

> OpenAI image models can require organization verification (Settings → Organization → Verify). If the setup check says the image model isn't available, do that, or change `art.model` to `gpt-image-1` in `config.yaml`.

### 2. Slack bot (5 min)

1. In Slack, create a channel, e.g. **#still-chosen**.
2. Go to **api.slack.com/apps** → **Create New App** → **From a manifest** → pick your workspace → paste the contents of `slack-app-manifest.yaml` → Create.
3. **Install to Workspace** → Allow.
4. **OAuth & Permissions** → copy the **Bot User OAuth Token** (`xoxb-…`) → save as `SLACK_BOT_TOKEN`.
5. In #still-chosen, type `/invite @Still Chosen`.
6. Click the channel name → scroll to the bottom → copy the **Channel ID** (`C0…`) → save as `SLACK_CHANNEL_ID`.

### 3. YouTube channel

Create the **Still Chosen** channel at youtube.com (profile → Create a channel). To unlock custom thumbnails, verify it at youtube.com/verify. Nothing else is needed for now: the bot starts in **manual mode**, where finished MP4s plus copy/paste text arrive in Slack (Step 7 explains why).

### 4. GitHub repo

1. github.com → **New repository** → name `porchlight-beats` → **Private** → Create.
2. Upload this folder's contents. The easiest way, from a terminal in the unzipped folder:
   ```bash
   git init && git add . && git commit -m "Still Chosen"
   git branch -M main
   git remote add origin https://github.com/<you>/porchlight-beats.git
   git push -u origin main
   ```
   *(Using drag-and-drop instead? On a Mac, press Cmd+Shift+. in Finder so the hidden `.github` folder gets included. Without it nothing runs.)*
3. Repo **Settings → Actions → General → Workflow permissions** → **Read and write permissions** → Save.

### 5. Add your secrets

Repo **Settings → Secrets and variables → Actions → New repository secret**. Add each one:

`ANTHROPIC_API_KEY` · `OPENAI_API_KEY` · `ELEVENLABS_API_KEY` · `SLACK_BOT_TOKEN` · `SLACK_CHANNEL_ID`

(The three `YT_…` secrets come later, in Step 7.)

### 6. Test it

1. **Actions** tab → **Setup check** → **Run workflow**. Slack should show ✅ for every service.
2. **Actions** → **Daily track** → **Run workflow** → tick **force** → Run. About 3 minutes later, your first track appears in #still-chosen.
3. React ✅. Within 20 minutes the finished video arrives in the thread. *(To skip the wait: Actions → Check approvals → Run workflow.)*

That's it. From now on it runs on its own every day.

### 7. Later: switch YouTube to fully automatic (optional, recommended)

Google locks every video uploaded through the YouTube API as **private** until your Google Cloud project passes a free compliance audit. That's why the bot starts in manual mode. Start the audit now; approval usually takes a few weeks.

1. console.cloud.google.com → create a project named `porchlight-beats`.
2. **APIs & Services → Library** → enable **YouTube Data API v3**.
3. **OAuth consent screen** → External → app name "Still Chosen" → add your email → Save. Then click **Publish app** (set it to "In production"). *If you leave it in Testing, the login expires every 7 days.*
4. **Credentials → Create credentials → OAuth client ID → Desktop app** → download the JSON.
5. On your computer:
   ```bash
   pip install google-auth-oauthlib
   python scripts/get_youtube_token.py ~/Downloads/client_secret_XXXX.json
   ```
   Sign in with the account that owns the channel. Click through the "unverified app" warning (Advanced → Go to Still Chosen), since this is your own app. Add the three printed values as GitHub secrets: `YT_CLIENT_ID`, `YT_CLIENT_SECRET`, `YT_REFRESH_TOKEN`.
6. Submit the **YouTube API Services – Audit and Quota Extension Form** (search that name). Describe it as: *"Personal tool that uploads my own original music videos to my own channel after I manually approve each one."*
7. Once Google approves it, edit `config.yaml` on GitHub (pencil icon): change `mode: "manual"` to `mode: "api"` → Commit. From then on, ✅ means live on YouTube automatically.

### 8. Spotify (DistroKid)

Sign up at distrokid.com (**Musician** plan). Each Sunday, Slack posts a **💿 release kit** link. On a computer: download the zip → DistroKid **Upload** → add the FLAC files in order and the cover → copy the details from `RELEASE-INFO.txt` → answer the **AI disclosure questions Yes** (AI music; lyrics only if there were vocal tracks). Pass on the YouTube Content ID add-on.

---

## Daily use

| React | What happens |
|---|---|
| ✅ | Renders the video and publishes it (or sends the MP4 in manual mode) |
| 🔁 | Throws this one out and makes a fresh version right away (uses budget) |
| ❌ | Skips today; nothing is posted |

- Tracks you don't react to stay pending; you can approve them anytime.
- Sunday's mix uses every approved track not already in a mix, and needs at least 3.
- If anything fails, Slack gets a ⚠️ message with a log link, and it retries on the next run.

## Changing things

Edit **`config.yaml`** on GitHub. No coding needed:
- `vocal_weekdays`: which days get soft vocals (0 = Mon … 6 = Sun; `[]` for none)
- `track_seconds`: song length range
- `music.base_style` / `art.base_style`: the channel's sound and look
- `monthly_minutes_budget`: raise this if you upgrade ElevenLabs (Pro ≈ 667 min)
- `youtube.tags`, `disclosure`, and the mix/EP naming

## Budget & limits

- **ElevenLabs Creator** covers ~134 min/month; one 2.5–3.5 min track a day uses about 90, leaving room for roughly 10 re-rolls. The bot stops and tells you in Slack before going over.
- **GitHub Actions** (private repo) gives 2,000 free minutes a month; this setup uses roughly 1,500. If you go over, make the repo public (secrets stay hidden) or change the approval check from every 20 to every 30 minutes in `.github/workflows/poll.yml`.
- Files live in the repo's **Releases** (one per track), so nothing clutters the code.

## Staying on the right side of the platforms

- Every upload is marked as AI/synthetic, and descriptions say so. That's what YouTube and DistroKid ask for.
- One consistent artist, one hand-approved track a day, and a weekly EP looks like a real project, not a spam farm. Don't raise the volume.
- Never prompt for a real artist's name or voice.

## Files

```
config.yaml                 ← all settings
stillchosen/                 ← the code (concept, music, hymn, synth, seo, art, video, slack, youtube, pipeline)
stillchosen/data/hymns.json  ← the public-domain hymn catalog (built by scripts/build_hymns.py)
.github/workflows/          ← daily.yml, poll.yml (approvals), selftest.yml
state/tracks.json           ← history and status (updated automatically)
scripts/get_youtube_token.py
slack-app-manifest.yaml
tests/test_hymns_dry_run.py ← simulated hymn week, no API keys needed: python tests/test_hymns_dry_run.py
tests/test_dry_run.py       ← same for the original lofi format
```

## YouTube search copy (Still Chosen)
Titles are `Song | genre + who it's for (Lyrics)`; the songwriter fills in `seo` for each new song and `seo.py` checks it.
Similar artists appear only as a "For fans of" sentence in the description, never in titles or tags (YouTube's misleading-metadata rules).
Actions → **Optimize live videos** updates what's already published (`preview`, `test`, `apply`), and `restore` puts the original text back.
