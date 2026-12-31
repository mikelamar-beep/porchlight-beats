# Weekly batch: five new worship songs, one per weekday

Plan (Mike, Dec 28 2026): one new Suno song each weekday on YouTube, a weekly YouTube playlist, and one weekly
DistroKid upload for Spotify and Apple Music. "Don't burn all the credits."

**The week** (Mike, Dec 29 2026): "Only post Monday - Friday. Make a playlist post on Saturday. And a distrokid package on
Sunday for Spotify and Apple Music." The Saturday post is made by itself: the week's songs back to back in one lyric video
(`weekly_mix` in pipeline.py), plus a YouTube playlist. Suno Pro gives 20 downloads a month (25 were left on Dec 29) and
some months have up to 23 weekdays, so check `account-usage` and tell Mike early if they will run short.

## Limits
- One `audio-create` call per song: 10 credits, two versions. No retries unless Mike asks, or both versions fail.
  Five songs = 50 credits a week, out of 2,500 for the period shown by `account-usage`.
- One download credit per song posted (about 20 a month). Download only the version you picked.
- Don't pay for stems, extra credits or extra downloads.

## Sound
Read `reference_sound.md`. Model v6.1, male vocal. A long patient build: one quiet voice and piano, first chorus held
back, full band at the second chorus, whispered bridge that climbs four times, huge final chorus, quiet ending.
4:15 to 5:00. Never all the energy at the start. Big live worship-night feel; not storytelling, country, rap or hymns.
Vary tempo (68 to 80 BPM, one a week around 100 to 120 that still builds), theme, key images and chorus shape so the
five songs don't sound alike. Lyrics are original: vertical, simple, singable, Scripture-rooted, no quoted songs.
Never put artist names in Suno prompts. negative_style: country, rap, lo-fi, over-compressed, cluttered mix,
screaming, autotune, robotic vocals.

## Search demand, and the rock test (Mike, Dec 31 2026)
He wants songs "with searched demand". Famous songs are out: covers cost money, and Suno's copyright check also refused the
"Amazing Grace" tune on Dec 31, uploaded as MIDI. Don't retry it, and don't offer ACE again. So new songs start from the search:
- Before writing, use WebSearch (standard mode, up to 6 searches) to pick a phrase people look for, one per song, such as "worship songs for
  anxiety" or "songs about trusting God". Signs of demand: several videos or playlists on that phrase with high views.
  This gives no search volumes, so never quote one. No vidIQ. Mix big phrases with narrower ones.
- Build the theme, chorus and seo.search_title around the phrase, in natural words. The lyrics stay original.
- **Test, week of Jan 4 2027 only:** the Friday Jan 8 song is Christian rock or metal, whichever phrase looks stronger.
  Same patient build and clear, emotional male vocal, heavier band; no growling. negative_style as usual. Set "kind" in song.json to
  "Christian Rock Song" or "Christian Metal Song"; search_title then needs "Christian Rock" or "Christian Metal"
  instead of "Worship". Later weeks are worship only unless Mike asks for more.

## Hymns: on hold, don't generate them
Mike wants one traditional hymn a week in this sound. On Dec 28 2026 Suno refused "It Is Well" (1873) twice and
"Come Thou Fount" (1758) once as "copyrighted material", although both are public domain. Refused calls cost nothing.
Don't keep testing hymns or disguise the words to get past the filter. Until Mike decides otherwise, make all five
songs originals. If he picks hymn-inspired originals: new words and tune of our own on the hymn's theme, called original,
never using the hymn's title or lines. If a real hymn ever does get made, set hymn_credit in song.json (from
hymns.json `credit`) so nothing calls it original.

### What works for hymns (Mike: "this is much better", Dec 28 2026)
ACE Music sings public-domain words and follows a score. `hymns/it-is-well/` holds the score, style and words he liked
("It Is Well (Big Build)", https://acemusic.ai/song/jy54id5c2nee and https://acemusic.ai/song/ydxrsz5n5npc);
`hymns/make_score_example.py` shows how the score was made. The first try sounded "a little christmasy": avoid hymnal
chords, even quarter notes, the tune on solo piano, bells and classical choir. Use modern chords (I, IV, vi, Vsus4), push
notes an eighth early, verse one an octave low, a bridge in three rising steps, and last choruses above everything else.
**Mike will not pay for ACE** (Dec 28). Songs from its free plan are tests: no downloads, no commercial use, not even
after upgrading. Never post one. The open ACE Music v1 Flash model was tried on Dec 28 and rejected:
"That song is terrible. Sounds monotone ai." Don't use it or test it again.

## Adding a picked song
Fully automated (Mike, Dec 29 2026: "Use your own judgment. This should be fully automated."): pick the version yourself.
No approval requests in Slack; he only gets a "Posted" message with the link once a video is public.
Always read `audio-lyrics-alignment` for the picked version before importing it. Suno sometimes leaves out the closing lines
("Crowns at Your Feet" did): remove lines it didn't sing from `sections`, and put its times in `line_times`, one per line.
Set `fade_from` half a second after its last word if the music gets loud again after that.
Get a fresh link with `audio-download`, then start `suno.yml` on main. Wait for each run to finish before starting
the next: GitHub cancels extra waiting runs.

    jq -n --arg song "$(cat song.json)" --arg audio_url "$URL" --arg day 2027-01-04 \
      '{song:$song,audio_url:$audio_url,day:$day}' | gh workflow run suno.yml --ref main --json --repo mikelamar-beep/porchlight-beats

song.json: title, scripture, sections [{name, lines}] (sung lines only, in the order they're sung), art_scene (a live
worship night, no faces, no text), description (2 or 3 sentences), tags, theme, bpm, suno_id (the picked version), and
seo {search_title, about, short_hook, thumb_text, question}.
**SEO copy:** search_title is the phrase people type, max 45 characters, and must contain "Worship" (the rock test song: see above) ("New Year Worship
Song 2027", "Prodigal Son Worship Song"). thumb_text is 2 or 3 words, not the song title. short_hook is the on-screen
opening line of the Short. First 2 tags: phrases about this song's theme. Never put artist names in titles, tags,
thumbnails or hashtags (YouTube can strike the channel); the "For fans of" line is added to descriptions by itself.
If the suno.yml log says "WARNING seo...", fix the copy and import again with `redo: true`.
Check every picked song's last 30 seconds: "Even Here" had a loud bass swell after its last line. `fade_from` (seconds) in
song.json eases the ending out, `line_times` ([[start, end], ...], one per line) sets exact lyric times, and `redo: true`
replaces a song that is booked but not uploaded yet.
**New style only** (Mike, Dec 29: "I don't want those. Pivot to the new style"): the 12 older songs are held. Don't post them.
`drip.yml` posts it on its day, makes the playlist and its video on Saturday, and `daily.yml` makes the kit on Sunday.
Never title anything "live at", and leave YouTube's AI label on.
