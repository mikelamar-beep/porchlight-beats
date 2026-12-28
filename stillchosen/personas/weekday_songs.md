# Weekly batch: five new worship songs, one per weekday

Plan (Mike, Dec 28 2026): one new Suno song each weekday on YouTube, a weekly YouTube playlist, and one weekly
DistroKid upload for Spotify and Apple Music. "Don't burn all the credits."

## Limits
- One `audio-create` call per song: 10 credits, two versions. No retries unless Mike asks, or both versions fail.
  Five songs = 50 credits a week, out of 2,500 for the period shown by `account-usage`.
- One download credit per song posted (about 20 a month). Download only a version Mike picked.
- Don't pay for stems, extra credits or extra downloads.

## Sound
Read `reference_sound.md`. Model v6.1, male vocal. A long patient build: one quiet voice and piano, first chorus held
back, full band at the second chorus, whispered bridge that climbs four times, huge final chorus, quiet ending.
4:15 to 5:00. Never all the energy at the start. Big live worship-night feel; not storytelling, country, rap or hymns.
Vary tempo (68 to 80 BPM, one a week around 100 to 120 that still builds), theme, key images and chorus shape so the
five songs don't sound alike. Lyrics are original: vertical, simple, singable, Scripture-rooted, no quoted songs.
Never put artist names in Suno prompts. negative_style: country, rap, lo-fi, over-compressed, cluttered mix,
screaming, autotune, robotic vocals.

## One hymn a week (Mike, Dec 28 2026)
One of the five is a traditional hymn in this sound, with the same long build. Only hymns listed in
`stillchosen/data/hymns.json`, checked as public domain in the US (published 1929 or earlier), and only their original
words and tune: no modern arrangement, chorus or added verse by a living writer. A new bridge of our own that climbs
four times is welcome. Good fits: It Is Well, Come Thou Fount, Holy Holy Holy, Crown Him With Many Crowns, Be Thou My
Vision, Amazing Grace, I Stand Amazed. One a week, no repeats.
Words alone may give a different tune. To keep the real one, use `audio-covers-create` on a piano guide of the melody
in Mike's Suno library (named "<hymn> - piano melody guide"; find it with `library-search`). If there's no guide for
the hymn, use one that has a guide, or say so and make a fifth original instead. In song.json set hymn_credit (from
hymns.json `credit`), so YouTube and DistroKid name the writers and nothing calls it original.
Not usable: How Great Thou Art and current worship songs (still under copyright).

## Adding a picked song
Get a fresh link with `audio-download`, then start `suno.yml` on main. Wait for each run to finish before starting
the next: GitHub cancels extra waiting runs.

    jq -n --arg song "$(cat song.json)" --arg audio_url "$URL" --arg day 2027-01-04 \
      '{song:$song,audio_url:$audio_url,day:$day}' | gh workflow run suno.yml --ref main --json --repo mikelamar-beep/porchlight-beats

song.json: title, scripture, sections [{name, lines}] (sung lines only, in the order they're sung), art_scene (a live
worship night, no faces, no text), description (2 or 3 sentences), tags, theme, bpm, suno_id (the picked version), and
seo {search_title, about, short_hook, thumb_text, question}.
`drip.yml` posts it on its day, makes the playlist after Friday's song, and `daily.yml` makes the kit on Sunday.
Never title anything "live at", and leave YouTube's AI label on.
