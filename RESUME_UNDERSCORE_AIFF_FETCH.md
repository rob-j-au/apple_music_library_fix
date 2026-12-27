# Resume: upgrade the "_" playlists to AIFF

Paused on 2026-12-26. Nothing has been relinked in Music.app yet; only files were downloaded.

## Resume command

1. Make sure the Deemix container is running (it holds the Deezer login):

   ```sh
   docker ps --format '{{.Names}} {{.Status}}' | grep Deemix || (cd <deemix_compose_dir from local_config.json> && docker compose up -d)
   ```

2. Run the fetch. It skips every track already searched or downloaded, so it picks up where it stopped:

   ```sh
   cd /Users/$USER/code/local_mac/apple_music_library_fix
   caffeinate -i python3 underscore_aiff_fetch.py
   ```

   `caffeinate -i` stops the Mac idle-sleeping during the run. Add `--log-file <path>` to choose the log (default: `underscore_aiff_fetch_<timestamp>.log` next to the script).

3. Watch progress (the log lines are `[n/234] DOWNLOAD ...`, then `OK  FLAC -> AIFF`, `FAILED` or `NO FLAC`):

   ```sh
   tail -f /Users/$USER/code/local_mac/apple_music_library_fix/underscore_aiff_fetch_*.log
   ```

## Stop it safely

```sh
pkill -TERM -f underscore_aiff_fetch.py
```

`manifest.tsv` is rewritten after every finished track, so stopping loses at most the track in progress. After a kill, clean up two possible leftovers from that track:

- a temporary `.flac` in the Deemix downloads folder (the host folder is `deemix_downloads_host` in `local_config.json`);
- a `*.aiff.part` file in `/Users/$USER/Music/underscore_playlist_aiffs/`.

The script converts to `<name>.aiff.part` and renames it to `<name>.aiff` only after the bit-exact and length checks pass, so a half-written file never has the final name (on resume, an existing `.aiff` counts as finished). The script itself does not clean up either leftover after a kill, so delete them by hand:

```sh
rm -f /Users/$USER/Music/underscore_playlist_aiffs/*.aiff.part
```

## State when paused

| | |
|---|---|
| Non-AIFF tracks in `_` playlists | 609 |
| Skipped (longer than 20 min: mixes/podcasts) | 110 |
| Searched on Deezer | 499 |
| Found on Deezer | 234 |
| Not on Deezer | 265 (reason per track in `deezer_matches.tsv`) |
| AIFFs downloaded and verified | 111 (112 manifest rows, see "Known issue") |
| Still to do | 122 |
| Failed in the first run | 3 (network error, timeout, length mismatch) |
| Dropped: Deezer had no FLAC | 5 |

Of the 122 still to do, about 8 are tracks that failed or had no FLAC the first time. Those are retried (the no-FLAC ones are downloaded again and dropped again), so a few will fail again. At about 25 s per track, the rest takes roughly 1 to 1.5 hours.

## What these scripts do

Both live in this folder.

**[`underscore_aiff_fetch.py`](underscore_aiff_fetch.py)** (read-only on Music.app):

1. Asks Music.app for the tracks of every playlist whose name starts with `_`, and keeps the library tracks that are not AIFF (MP3, AAC, WAV, Apple Lossless, ...). Writes `non_aiff_tracks.tsv`.
2. Skips tracks longer than 20 minutes (`--max-minutes`), then searches Deezer through the local Deemix container (artist, title, duration within 6 s). Writes `deezer_matches.tsv` (`MATCH` / `NO MATCH` + reason).
3. Downloads each match as FLAC and converts it to AIFF. Every FLAC is checked with `ffprobe`; every AIFF must have the same decoded-audio md5 as its FLAC (bit-exact) and a length within 30 s of the library track (`--duration-tolerance`, default 30; the Deezer search itself still requires a duration within 6 s).
4. If Deezer serves an MP3 instead of FLAC, the track is dropped (only AIFF is wanted). Writes `manifest.tsv`.

**[`underscore_aiff_relink.py`](underscore_aiff_relink.py)** (changes Music.app, run it only when the fetch is finished):

- Sets each manifest track's file location in Music.app to its AIFF. The track keeps its persistent ID, play count, rating and playlists; Music re-reads the file's tags, so title/artist/album may change.
- **Date Added is protected.** Music's AppleScript cannot set `date added`, so it cannot be repaired afterwards. The script backs up the library first (verified `ditto` copy), relinks one canary track, and compares its Date Added before and after. If it changed, the script stops with the backup path and touches nothing else. Every other track is checked the same way; a change is logged as `DATE CHANGED`.
- Old files are never deleted or modified. Tracks already linked to their AIFF are skipped, so it is safe to re-run.

All output is in `/Users/$USER/Music/underscore_playlist_aiffs/`:

| File | Content |
|---|---|
| `non_aiff_tracks.tsv` | every non-AIFF track in a `_` playlist: ID, tags, kind, current file, Date Added, playlists |
| `deezer_matches.tsv` | per track: MATCH / NO MATCH, Deezer artist/title/album/duration, or the reason |
| `<Artist> - <Name>.aiff` | the converted files |
| `manifest.tsv` | persistent ID, AIFF path, and the old kind, location and Date Added |

## When the fetch has finished

```sh
cd /Users/$USER/code/local_mac/apple_music_library_fix
# Preview: no backup, no change to Music.app
python3 underscore_aiff_relink.py --dry-run
# Try a few first (backup, canary, then 5 tracks)
python3 underscore_aiff_relink.py --quit-music --limit 5
# Then the rest
python3 underscore_aiff_relink.py --quit-music
```

Needs Full Disk Access (library backup) and Automation access to "Music" for the terminal app.

## Known issue

The first run created one `manifest.tsv` row too many. The library has two tracks that differ only by capital letters, `Efdemin - Back to School` (ID `1D0F2588DC1B68D3`) and `Efdemin - Back To School` (ID `FA3B275EA3C7A207`). macOS treats the two file names as one file, so both rows point at `Efdemin - Back To School.aiff`. The relink would link both library tracks to that one file, which Music.app allows but you may not want. Decide before relinking: either accept it, or remove one of the two rows from `manifest.tsv`. The script is fixed for new downloads: a name clash that differs only by case now gets the persistent ID added to the file name.

## Other notes

- Apple Lossless (10) and WAV (66) tracks are included because the scan keeps everything that is not AIFF. To leave them as they are, delete their rows from `non_aiff_tracks.tsv`, `deezer_matches.tsv` and `manifest.tsv` before relinking, or skip them with a filter on the `kind` column.
- `--research` searches Deezer again for tracks already in `deezer_matches.tsv`; `-f` redoes tracks whose AIFF already exists.
- More background: the "Upgrading the `_` playlists to AIFF" section of [`README.md`](README.md).
