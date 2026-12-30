# Still Chosen: the full process

Last updated: December 30, 2026

This is everything needed to run Still Chosen. It replaces all earlier plans (lofi, hymns, ElevenLabs, daily Slack approvals).

## 1. The project in short

- **Channel:** Still Chosen, https://www.youtube.com/@StillChosenMedia (channel ID `UChoB-wpVwyNFkLT2R6ZzHRg`)
- **Owner:** Mike. He wants it fully automated: "Use your own judgment. This should be fully automated."
- **What it does:** makes original worship songs, turns them into lyric videos and Shorts, posts them to YouTube, and prepares a weekly release for Spotify and Apple Music.
- **Code:** GitHub repo `mikelamar-beep/porchlight-beats` (public, so its automation is free). "Porchlight" is the project's old name.
- **Mike's only regular job:** upload the DistroKid package on Sunday, about five minutes.

## 2. Weekly schedule (all times Eastern)

| When | What happens | What runs it |
|---|---|---|
| Mon to Fri, 9:30 AM | One new song: a full lyric video plus a Short | GitHub, `drip.yml` |
| Sat, 9:30 AM | Playlist video: the week's songs back to back, with lyrics. A YouTube playlist of the same songs goes up that day too | GitHub, `drip.yml` |
| Sat, 1:34 PM | Next week's five songs are written, made, picked, checked and booked | Claude scheduled task "Still Chosen: next week's five songs" |
| Sun, early morning | DistroKid package is built and linked in Slack | GitHub, `daily.yml` |

No songs post on Saturday or Sunday. Nothing from the old style posts at all.

**Why uploads happen early:** GitHub often skips or delays scheduled runs. Songs are uploaded as private up to two days ahead with a release time set, and YouTube makes them public on time. One successful GitHub run in that window is enough.

## 3. The sound

**What Mike wants:** big live worship, in the spirit of modern arena worship bands. It should feel real and emotional.

- Starts as a whisper with one voice and piano.
- First chorus is held back. The full band arrives at the second chorus.
- The bridge starts whispered and climbs four times.
- The final chorus is huge, with choir and crowd. Then a quiet ending.
- Length is about 4:15 to 5:00. Male lead, raspy and soulful.
- Most songs are 68 to 80 BPM. One a week is faster (100 to 120) but still builds.

**What he doesn't want:** all the energy at the start, storytelling, country, rap, mundane or "christmasy" songs, or monotone AI vocals.

**Lyrics:** original, simple, singable, sung to God and rooted in Scripture. Broad faith themes. Nothing about his wife, kids, gym or daily life. Don't reuse titles, themes or main images from the last 30 songs.

**Hymns:** he'd like traditional hymns in this style, but Suno blocks hymn words, even old public-domain ones. Write originals inspired by a hymn's theme instead, without its title or lines. "Even Here" was made this way.

## 4. Making the songs (Saturday)

1. Check which weekdays already have a song booked, and skip those.
2. Check the Suno balance (song credits and downloads).
3. Write five sets of lyrics.
4. Make each song with **one** Suno call, model v6.1. Each call costs 10 credits and always returns two versions.
5. Compare both versions: build, vocals, clear words, mix, ending. Claude picks. Mike isn't asked.
6. Download only the picked version. This uses one download credit.
7. Get Suno's exact word timings (`audio-lyrics-alignment`). Remove any lyric lines Suno didn't sing, and use the timings for the on-screen words.
8. Check the last 30 seconds. Suno often swells loudly after the last line. The import catches most of these and fades them; set `fade_from` by hand if needed.
9. Book the song with `suno.yml`, one at a time.
10. Send Mike one short message listing the week. He can swap or stop a song by replying.

**Suno prompt settings:** never use artist names. Tell it to avoid country, rap, lo-fi, over-compressed, cluttered mix, screaming, autotune and robotic vocals.

**Suno plan:** Pro, paid yearly. On Dec 30 it had 2,430 song credits and 20 downloads left. The plan includes 20 downloads a month, and unused ones don't roll over. Five songs a week uses 50 credits and 5 downloads. A month with more than 20 weekdays can run short, so warn Mike early.

## 5. The worship videos

**Weekday lyric video (1080p)**
- Live concert look: band, crowd, raised hands, light beams and haze, cut to the song.
- Quiet sections get slow, dim shots. Choruses and bridges get fast, bright cuts.
- Large white lyrics timed to the singing.
- The first song with this look is "Brand New Mercy" on Jan 1, 2027. Earlier songs use still artwork.

**Short:** a vertical clip built around the final chorus, posted with the full video.

**Saturday playlist video:** the week's songs joined into one lyric video, with a chapter for each song. It needs at least two songs.

**Artwork and thumbnail:** each song gets its own arena worship scene in its own colors, with a short hook on the thumbnail. No faces and no text in the art itself.

**Concert footage library:** 10 shots so far, in `assets/concert`. The list of shots to make is in `assets/concert/SHOTS.md`.
- Made only with free tools, about eight images a day. The next step is turning the best ones into moving clips.
- Shots should have motion and joy. People stay in silhouette, turned away or small.
- Reject bad hands, bad instruments, clearly lit faces, and any lettering or logos.

**Titles and descriptions:** "Song Name | what people search for (Lyrics)". The description has a short message, the Scripture, the lyrics and a question for the comments.

**YouTube rules:** keep the AI label on. Never title anything "live at". No artist names in titles or tags.

## 6. Slack

- **Channel:** #still-chosen. **Bot:** Still Chosen.
- **No approvals.** The old check mark, redo and skip reactions are no longer needed for new songs.
- About five minutes after each video goes public, Slack gets "Posted" with the video link and the Short link.
- On Saturday it also gets the playlist link.
- On Sunday it gets the DistroKid package link.
- If something fails, it may get an error message.

## 7. DistroKid, Spotify and Apple Music (Sunday)

GitHub builds a package from that week's posted songs. It includes:

- Each song as a FLAC file, numbered in order
- A 3000 x 3000 cover
- `RELEASE-INFO.txt` with the release title, artist, genre, track list, lyrics and answers for DistroKid's questions

Releases are named "Still Chosen, Vol. X". Vol. 4 was the last one from the old style, so the next package is Vol. 5. A package needs at least three songs; otherwise they roll into the next week.

**Mike's steps, on a computer:**

1. Open the package link in Slack and download the zip file.
2. Go to https://distrokid.com/new/
3. Upload the songs in order and add the cover.
4. Copy the details from `RELEASE-INFO.txt`.
5. Songwriter is Mike's legal name. These are originals, not covers.
6. Answer **yes** to the AI question.
7. Untick Tidal, which turns away fully AI-made songs. Keep Spotify and Apple Music on.
8. Set the release date one week out.
9. Skip the YouTube Content ID add-on, because it can claim his own videos.

DistroKid has no way for Claude to do this upload automatically.

## 8. Tools and costs

| Tool | Used for | Cost |
|---|---|---|
| Suno Pro | Songs | Paid yearly |
| GitHub | Runs the automation and stores songs and art | Free (public repo) |
| YouTube | Posting | Free |
| Slack | "Posted" messages | No added cost |
| OpenAI | Song artwork | Pay as you go, using the key already set up |
| Hugging Face | Concert shots | Free daily allowance |
| DistroKid | Spotify and Apple Music | Mike's own account |

**Not used:** ElevenLabs (canceled), ACE Music (Mike won't pay, and its free songs can't be used), vidIQ (only if Mike asks).

**Spend nothing new** without Mike's yes. Don't waste Suno credits.

All keys are stored in GitHub's secret settings. Never ask for or paste keys or passwords in chat.

## 9. Common jobs

| To do this | Do this |
|---|---|
| See what's booked or posted | Read `state/tracks.json` |
| Book a song | Run `suno.yml` with the song details, download link and date |
| Fix a booked song that isn't uploaded yet | Run `suno.yml` again with `redo: true` |
| Post the next due song right now | Run `drip.yml` with `force` on |
| Hide a video or make it public | Run `visibility.yml` with its video ID |
| Skip a day | Add the date to `skip_days` in `config.yaml` |
| Change posting times | Edit `backlog: times` in `config.yaml` |
| See recent runs | https://github.com/mikelamar-beep/porchlight-beats/actions |

**Technical notes**
- Run `suno.yml` one at a time. GitHub cancels extra waiting runs.
- Suno download links expire after about an hour. Asking again for the same song is free.
- A song's files are stored under its `tag`, which can differ from its ID. "Even Here" is one example.
- If a posted song has to be pulled, its "Posted" message is already scheduled in Slack and will still go out.
- Before merging a code change, run `test_suno.py`, `test_drip.py`, `test_seo.py` and `test_concert.py` in `tests`. Merge only if they pass.
- `gh pr` and `gh release` may not work in Claude's workspace. Use `gh api` instead.

**If a song doesn't post:** check the latest `drip.yml` run, then the song's status in `state/tracks.json`. "Scheduled" means it hasn't uploaded yet, and "approved" means it has. Run `drip.yml` again, or use `force` if it's already late.

## 10. Where things stand (December 30, 2026)

| Date | Song | Status |
|---|---|---|
| Dec 28 | Every Wall Comes Down | Posted: https://youtu.be/7xAbVtQ_xt8 |
| Dec 29 | Even Here | Posted: https://youtu.be/jxYYviNUnLY |
| Dec 30 | Crowns at Your Feet | Uploaded, set for 9:30 AM: https://youtu.be/Q5paC4vsJvc |
| Dec 31 | Carried Me Here | Uploaded, set for 9:30 AM: https://youtu.be/0OHvH-29A2w |
| Jan 1 | Brand New Mercy | Uploaded, set for 9:30 AM: https://youtu.be/PeO2rfI17vc |
| Jan 4 | You Came Running | Booked |
| Jan 5 | Still Rolled Away | Booked |
| Jan 6 to 8 | Three new songs | To be made Saturday, Jan 2 |

**First runs to watch:** the first Saturday playlist video (Jan 2) and the first new-style DistroKid package (Jan 3).

**The 12 leftover older songs are on hold. Never post them.** Older songs that were already public were left up.

## 11. How Mike likes to work

- He's often on his phone. Keep messages short and in plain language.
- Do the steps for him instead of handing them back. Decide, then tell him what was done.
- Give direct links to anything he needs to open.
- Say plainly when something failed or can't be done.
- Avoid using his browser when there's another way.

## 12. Links

- Channel: https://www.youtube.com/@StillChosenMedia
- YouTube Studio: https://studio.youtube.com/channel/UChoB-wpVwyNFkLT2R6ZzHRg
- Code: https://github.com/mikelamar-beep/porchlight-beats
- Automation runs: https://github.com/mikelamar-beep/porchlight-beats/actions
- DistroKid upload: https://distrokid.com/new/
- Mike's own lyrics: https://drive.google.com/drive/folders/1eddfOfH7EyvWiE8ApmMSWhECmVWLn8g4
- Claude scheduled tasks: https://claude.ai/scheduled-task
