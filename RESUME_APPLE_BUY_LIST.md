# Resume the Apple Music buy list

[`apple_music_buy_list.py`](apple_music_buy_list.py) builds [`APPLE_MUSIC_LOCAL.md`](APPLE_MUSIC_LOCAL.md): a buy list of every Apple Music cloud-only track in the Music.app library, with its iTunes Store link and price. A full run was **stopped half way on request**, so the report does not exist yet. This file says where it stopped, how to resume, and what the script does.

## Where it stopped

| | |
|---|---|
| Tracks to look up | 3,062 (iCloud status "subscription") |
| (artist, album) groups | 1,051 |
| Groups finished | 533 of 1,051 (about half) |
| Responses saved in the cache | 1,177 (533 album searches, 283 album lookups, 361 song searches) |
| Cache file | `/Users/$USER/Music/apple-music-local/.itunes_cache.json` |
| Remaining time | roughly 1 hour (the first half took about 1 hour) |

Nothing was downloaded and nothing was added to the library. The only things written are the cache file and, at the end of a full run, `APPLE_MUSIC_LOCAL.md`.

## How to resume

1. Open Music.app and make sure it is responding, with no dialog waiting for an answer. The script re-reads the library on every run, and a Music.app that is stuck behind a dialog makes the scan hang with no error (this has happened before).
2. Run the script again with no options:

   ```sh
   python3 /Users/$USER/code/local_mac/apple_music_library_fix/apple_music_buy_list.py
   ```

   It starts again from group 1, but every request it already made is answered from the cache, so the first 533 groups go by in seconds with no network traffic. The "requests so far" number in the log counts only real requests. It then carries on with the remaining groups at about 3.2 s per request (about 19 per minute, inside the iTunes API limit).

3. To run it in the background and watch it:

   ```sh
   cd /Users/$USER/code/local_mac/apple_music_library_fix
   nohup python3 apple_music_buy_list.py --log-file /tmp/buy_list_full.log > /tmp/buy_list_full.out 2>&1 &
   tail -f /tmp/buy_list_full.log
   ```

4. When it finishes it prints `Report: .../APPLE_MUSIC_LOCAL.md` and a final line:

   ```
   SUMMARY: tracks=3062 found=N not_found=M requests=R minutes=T
   ```

   Check that `found + not_found` equals the number of tracks (3,062 unless the library changed).

There is no time limit, so a slow API only makes the run longer.

## Stopping and restarting safely

- The cache is saved after every 25 new API responses and again when the script exits normally or is interrupted with **Ctrl-C** in a foreground terminal. Each save is atomic (written to a temporary file, then renamed), so a stop can never leave a corrupt cache.
- If you stop it with `pkill -f apple_music_buy_list.py` (or the process is killed), up to 24 of the latest responses may not have been saved. They are simply fetched again on the next run. A background process started with `&` ignores Ctrl-C, so use `pkill` for that.
- The cache is keyed by the exact request, so it stays valid if the library changes between runs; only new or changed tracks cause new requests.
- Failed requests (network errors, repeated rate limiting) are not cached, so running the script again retries them. A track whose lookup failed is listed as "not found" in that run's report, so look for `request failed` or `HTTP 429` lines in the log and re-run if there are any.
- To start from scratch, delete the cache file. That throws away the work done so far.

## What the script does

It is read-only. It changes nothing in Music.app and downloads no audio.

1. **Scan.** It asks Music.app, through AppleScript, for every "shared track" (a cloud-only track with no file on this Mac) whose iCloud status is `subscription`, with its artist, title, album, length and track number. Music.app does not expose a store ID for these tracks, so they have to be looked up by name.
2. **Group.** The tracks are grouped by (artist, album).
3. **Album route.** For each group it searches the iTunes Store (AU storefront) for the album, then looks up the best matching album once and matches the whole group's tracks against that album's track list. This keeps the number of requests to about two per group instead of one per track.
4. **Song route.** For any track the album route did not match, it does one song search.
5. **Matching rules.** A store track is accepted only if its title is similar enough (85 % or more) and, when the library has an artist, the artist matches too. Titles that only match once their "(...)" parts are ignored, such as "(DJ Mix)" against "(Dub Mix)", are treated as different versions and accepted only if the length is within 10 s.
6. **Report.** It writes `APPLE_MUSIC_LOCAL.md` next to the script, with:
   - a summary (tracks found, not found, match quality, total of the per-track prices);
   - a table of found tracks with store link, price in AUD and match quality;
   - an "Albums with 2 or more of your tracks" table, showing when buying the whole album is cheaper;
   - a "Not found in the iTunes Store" table with Bandcamp and Beatport search links.

Match quality values: **exact** (same title, length within 3 s), **close** (within 10 s), **different length** (same title but a different edit, so check the version), **title only** (the library has no length to compare).

iTunes Store purchases are DRM-free **256 kbps AAC**, not lossless. For AIFF or WAV use Beatport or Bandcamp.

## Options

| Option | Meaning |
|---|---|
| `--dry-run` | Scan Music.app and print the plan; no API requests, no report. |
| `--sample N` | Only N random (artist, album) groups, for testing; the report goes to `/tmp/APPLE_MUSIC_LOCAL_sample.md`. |
| `--offline` | No network: build the report from the cache only. Use it only **after** a full run, because every request missing from the cache counts as "not found". |
| `--delay S` | Seconds between API requests (default 3.2). |
| `--status S` | iCloud status to list (default `subscription`). |
| `--cache PATH` | Cache file (default `/Users/$USER/Music/apple-music-local/.itunes_cache.json`). |
| `--report PATH` | Report file (default `APPLE_MUSIC_LOCAL.md` next to the script). |
| `--log-file PATH` | Log file (default `apple_music_buy_list_<timestamp>.log` next to the script; `*.log` is git-ignored). |

The storefront (`AU`, so prices are in AUD) is the `COUNTRY` constant at the top of the script.

## Requirements

- Python 3 (standard library only) and macOS.
- Music.app, with Automation permission for the app running the script.
- Internet access (not needed for `--offline`).

## Test result so far

A 12-group sample matched 11 of 15 tracks. The 4 it did not match were two remix/live versions of LCD Soundsystem tracks and two DJ-mix edits (e.g. "Scratch N Sniff (DJ Mix)", where the store only has a different 8:23 mix). These are tracks the matcher could not pair with a store track; I did not check whether the store lists them under another title, so "not found" in the report means "not matched", not "definitely not sold".
