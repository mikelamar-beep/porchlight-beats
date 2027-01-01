# Still Chosen: project guide

Mike's Christian worship channel: https://www.youtube.com/@StillChosenMedia (id UChoB-wpVwyNFkLT2R6ZzHRg).
This repo (`mikelamar-beep/porchlight-beats`, public) makes and posts everything. "Porchlight" is the old name.

Full process, including the worship videos, Slack and DistroKid: [PROCESS.md](PROCESS.md).

## The week (Mike, Dec 29 2026)
| Day | What happens | How |
|---|---|---|
| Mon-Fri 9:30 AM ET | one new song: lyric video + Short | `drip.yml` uploads up to 2 days early, YouTube releases on time |
| Sat 9:30 AM ET | the week's songs in one lyric video, plus a YouTube playlist | `weekly_mix` and `weekly_playlist`, run by `drip.yml` |
| Sat 1:34 PM ET | next week's five songs are written, picked and booked | Claude scheduled task "Still Chosen: next week's five songs" |
| Sun | DistroKid package for Spotify and Apple Music, link in Slack | `daily.yml`; Mike uploads it at https://distrokid.com/new/ |

Fully automated: "Use your own judgment." No approvals. Slack (#still-chosen) only says "Posted" with the link.

## The sound
Big live worship: starts as a whisper, builds slowly, huge finish, real emotional vocals. Not storytelling, country, rap,
"christmasy" or monotone. Broad faith themes, nothing about his family. Hymns remade in this style are wanted, but Suno blocks
hymn words, so write originals inspired by them. Each song is built around a phrase people search for;
one rock or metal test posts Jan 8 2027. Details: `stillchosen/personas/weekday_songs.md`, `reference_sound.md`.

## Hard rules
- Spend nothing new. Suno Pro is paid (yearly); song credits and about 20 downloads a month are the limits. Don't waste credits.
- Songs come from Suno only. ElevenLabs is canceled. ACE Music: free songs can't be used, and he won't pay. No vidIQ unless he asks.
- The older songs are `held`: never post them. Never use Suno songs made before Pro.
- No artist names in prompts, titles, tags, thumbnails or hashtags (YouTube strikes for it). Big names appear once, in the
  description's "For fans of" line, which `seo.py` adds. Nothing titled "live at". Keep YouTube's AI label on.
- Don't disguise lyrics to get past Suno's filter. Never ask for keys or passwords in chat.
- He often works from his phone: do the steps yourself, keep replies short, give direct links.

## How it works
- `state/tracks.json` is the record: tracks, weekly mixes, playlists, DistroKid kits ("eps"). Audio and art sit in releases
  tagged `track-<id>`; always use the track's `tag`, which can differ from its id.
- Add a song: `suno.yml` (song JSON, download link, day). One run at a time. Options: `line_times`, `fade_from`, `redo`.
- `drip.yml` runs every 2 hours (GitHub skips some runs, hence the early uploads); `force` posts one song right away.
- `optimize.yml` mode `new` refreshes titles, descriptions, tags, thumbnails and lyric captions on the new-style videos.
- `state.all_songs` is the lasting playlist linked from every description. Captions need the YouTube sign-in run once more.
- `visibility.yml` makes videos private, unlisted or public.
- Video look: real moving worship-concert clips (`assets/concert/library.json`), never still photos. See PROCESS.md section 5.
- `drip.yml` input `remake`: make an uploaded song's video again. A public one stays up until the new one is posted.
- `video.check_words` looks at every finished video and blocks the upload if the lyrics aren't visible (Dec 31 bug: the server
  runs ffmpeg 7.0.2, which dropped all text when clips had different colour settings). Test video changes on that version.
- TikTok: `tiktok.yml` (daily, or run by hand) cuts a ~33 s clip from each new song's biggest crescendo: quiet build, then the drop
  with a crowd sweep, lyrics on screen throughout. Saved as `tiktok.mp4` in the song's release; link and caption in the track's
  `tiktok`. `tiktok2` is a second cut for days with no new song. Posted 1x a day at 12:30 PM ET through Buffer (TikTok
  @stillchosen965, channel 6b37c28dff36e1dda2725506) by the Claude scheduled task "Still Chosen: daily TikToks". Never post one without sound (`check_sound`), no links or artist names, AI label on.
- Tests: `test_tiktok.py`, `python3 tests/test_suno.py`, `test_drip.py`, `test_seo.py`, `test_concert.py`. Merge only when they pass.
- `gh pr` and `gh release` may not work in Claude's workspace; use `gh api` REST calls.

## Links
- Repo runs: https://github.com/mikelamar-beep/porchlight-beats/actions
- His own lyrics: https://drive.google.com/drive/folders/1eddfOfH7EyvWiE8ApmMSWhECmVWLn8g4
