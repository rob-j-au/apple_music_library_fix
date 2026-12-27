# apple_music_library_fix

Fixes "original file could not be found" (exclamation mark) tracks in Music.app by locating the audio files on disk, or fetching them from the sources below, and relinking them.

Main script: [`apple_music_library_fix.py`](apple_music_library_fix.py) (Python 3, standard library only, macOS). The other scripts fetch files from the sources below and feed them to it.

## Music sources

Every place the scripts get audio files from, roughly in the order they are tried. Each downloaded file is named after the library track so the relink step can match it by name, and the fetch scripts check the real length with `ffprobe` before keeping a file.

**No unnecessary transcoding.** Files are kept in the format the source served. `internet_fetch_missing.py` picks the highest-bitrate format Music.app can play natively (mp3, m4a/AAC, wav, aiff); `yt-dlp` only copies that stream into an `.m4a`/`.mp3` container (`-c copy`), it never re-encodes. Only if a site offers nothing playable (e.g. only webm/opus) is the audio wrapped losslessly as ALAC, never converted to another lossy codec. Where an original file is available it is preferred over a streaming copy (e.g. a 320 kbps mp3 from the Internet Archive instead of SoundCloud's 160 kbps AAC stream). Deezer is the only place audio is converted: FLAC to AIFF, which is lossless, and every conversion is verified bit-exact (the decoded audio of FLAC and AIFF has the same md5). There are no overall time limits in the scripts; only per-connection stall timeouts remain.

| # | Source | Script | How | Notes |
|---|---|---|---|---|
| 1 | Local disk: `~/Music` (iTunes folder, old download folders) | [`apple_music_library_fix.py`](apple_music_library_fix.py) | Indexes audio files and matches by name, artist, album and duration | Relinks in place; no copy. `--fuzzy` also accepts close names (e.g. files Music.app saved as `<name> 1.mp3`) |
| 2 | Other folders and mounted network shares (e.g. an SMB share) | `apple_music_library_fix.py` (`--search-root`, `--full-disk`), then [`link_matches.py`](link_matches.py) | Same matching as above against the extra folders | `link_matches.py` copies matches to `~/Music/matches` so playback does not depend on the share |
| 3 | iCloud Music Library / Apple Music | [`icloud_download.py`](icloud_download.py) | Asks Music.app to download tracks that are uploaded, matched or in the Apple Music catalogue | Copies to `~/Music/icloud_recovered`. Needs Accessibility permission; cannot help with tracks iCloud marks "not uploaded" or "ineligible" |
| 4 | Deezer | [`deezer_fetch_missing.py`](deezer_fetch_missing.py) | Searches via a local Deemix container and the public Deezer API, downloads FLAC, converts to AIFF; an MP3 is kept as an MP3 if Deezer has no FLAC | Output in `missing_deezer/`; `link_matches.py copy-deezer` copies it to `~/Music/matches`. Needs your own Deezer login inside the Deemix container. `--verify` re-downloads and proves FLAC + bit-exact AIFF for existing files; `--from-matches` reuses earlier match lists |
| 5 | Podcast feeds (via the iTunes Search API) | [`internet_fetch_missing.py`](internet_fetch_missing.py) | Finds an episode with a similar title and the same length, downloads its audio file directly | Output in `~/Music/internet_matches`; the original file, byte for byte |
| 6 | SoundCloud | `internet_fetch_missing.py` | `yt-dlp` search (`scsearch`) | Lossy source (AAC 160 kbps stream, or the uploader's mp3); kept as served, no re-encode |
| 7 | Mixcloud | `internet_fetch_missing.py` | Public Mixcloud search API (cloudcasts), then `yt-dlp` to download | Lossy source, kept as served; some uploads return HTTP 404 for the audio stream and cannot be downloaded |
| 8 | YouTube | `internet_fetch_missing.py` | `yt-dlp` search (`ytsearch`) | Lossy source (AAC ~128 kbps), kept as served |
| 9 | MixesDB | [`mixesdb_search.py`](mixesdb_search.py) | Read-only MediaWiki API lookup (4 s delay, request cap) for mix pages and the listening links on them | Does not download anything itself; results in `mixesdb_links.md` |
| 10 | Internet Archive (Wayback Machine) | `curl` on a `web.archive.org/web/<timestamp>id_/<original url>` link | Fetches the archived original file of a dead link (byte-exact, e.g. a 320 kbps mp3) | Used by hand for a dead Mixcloud/podcast mp3; then copy the file into `~/Music/internet_matches` |
| 11 | Any URL you supply (links found via MixesDB or Mixcloud, e.g. hearthis.at, SoundCloud, YouTube, or a direct audio URL) | `internet_fetch_missing.py --links-file <tsv> --links-only` | `yt-dlp` or a direct download for the listed URLs | The length check still decides whether a file is kept |

Search order inside `internet_fetch_missing.py`: podcast feeds, then SoundCloud, then Mixcloud, then YouTube (`--sources` changes this). Tracks under 10 minutes are skipped, because a mix or podcast cannot match them, and no piracy or file-sharing sources are used. Relink the results with `apple_music_library_fix.py --quit-music --search-root /Users/$USER/Music/internet_matches` (add `--ignore-duration` only if you accept a file whose length differs from the library entry).

Relinking makes Music.app re-read the file's tags: the track's title, artist and album can change to the new file's tags (e.g. an uploader's title instead of your own). A track whose name changed this way no longer matches by name, so relink it by persistent ID with `link_matches.py link --relocate` and a manifest row.

## What it does

1. **Backup** — copies `/Users/$USER/Music/Music/Music Library.musiclibrary` to `/Users/$USER/Music/Music_Backup_<timestamp>/` with `ditto`, then verifies file count and total bytes. Music.app must not be running (use `--quit-music` to quit it automatically). Only the library database bundle is backed up, **not the song files**; the script never moves, edits or deletes audio files (relinking only changes track locations in the database).
2. **Scan** — asks Music.app via AppleScript for every file track whose location is `missing value`.
3. **Search** — indexes audio files under `/Users/$USER/Music` (skipping `*.musiclibrary` and `Music_Backup_*`) and matches each missing track by name, artist, album and duration (duration read with Spotlight `mdls`, tolerance 3 s).
4. **Relink** — sets the track location in Music.app for each match and logs `RELINKED` / `RELINK FAILED`.

Supported formats: mp3, m4a, m4p, m4b, aac, aif, aiff, aifc, wav, caf (Music.app cannot relink flac/ogg).

## Requirements

Grant these to the terminal app running the script:

- **Full Disk Access** (System Settings > Privacy & Security) to read the library bundle.
- **Automation** permission to control "Music" (prompted on first run).

## Usage

Run from any directory; paths are absolute and the log file is written next to the script.

```sh
# Preview: scan and match only; no backup, no changes to Music.app
python3 /Users/$USER/code/local_mac/apple_music_library_fix/apple_music_library_fix.py --dry-run

# Backup, then relink (quits Music.app first if it is running)
python3 /Users/$USER/code/local_mac/apple_music_library_fix/apple_music_library_fix.py --quit-music

# Show only close (fuzzy) filename matches; read-only
python3 /Users/$USER/code/local_mac/apple_music_library_fix/apple_music_library_fix.py --print-fuzzy
```

## Options

| Option | Description |
|---|---|
| `--dry-run` | Scan and match only; no backup, no relinking. |
| `-f`, `--force` | Overwrite an existing backup folder. |
| `--skip-backup` | Do not back up the library (not recommended). |
| `--quit-music` | Quit Music.app automatically before backing up. |
| `--library PATH` | Library bundle to back up (default: `Music Library.musiclibrary`). |
| `--search-root PATH` | Folder to search for files; repeatable (default: `/Users/$USER/Music`). |
| `--full-disk` | Search the entire startup disk (`/`) for missing files, skipping `/Volumes`, `/System` and other system-only paths. Requires Full Disk Access; overrides `--search-root`. |
| `--fuzzy` | Also accept close filename matches when relinking. |
| `--fuzzy-cutoff N` | Minimum similarity 0–1 for fuzzy matches (default 0.9). |
| `--print-fuzzy` | Print fuzzy matches for each missing track, then exit (read-only). |
| `--ignore-duration` | Skip the Spotlight duration comparison. |
| `--log-file PATH` | Log file (default: `apple_music_library_fix_<timestamp>.log` next to the script). |

## Output

- Per track: `MISSING`, then `FOUND <path>` or `NOT FOUND <reason>`, then `RELINKED` / `RELINK FAILED`.
- Ambiguous matches (several equally good, non-identical files) are reported as `AMBIGUOUS` and not relinked.
- Final line: `SUMMARY: missing=… found=… not_found=… relinked=… relink_failed=…`.

## Recommended workflow

1. `--dry-run` and review the log.
2. Optionally `--print-fuzzy` to see near-misses, then re-run with `--fuzzy`.
3. Run for real with `--quit-music`.

## link_matches.py — copy matches locally, then relink

[`link_matches.py`](link_matches.py) takes the `FOUND` results from a log (e.g. a `--dry-run` against the Pi SMB shares), copies those files to `/Users/$USER/Music/matches/` and relinks the tracks to the local copies, so playback does not depend on the shares being mounted. It reuses the backup/scan/relink code from `apple_music_library_fix.py`.

```sh
cd /Users/$USER/code/local_mac/apple_music_library_fix
# 1. Copy FOUND files + write matches/manifest.tsv (sources are never modified)
python3 link_matches.py copy --log apple_music_library_fix_20261222_063430.log [--dry-run] [-f]
# 1b. Copy the Deezer downloads (deezer_fetch_missing.py, status MATCH) into the same
#     folder and merge them into manifest.tsv (existing rows are kept)
python3 link_matches.py copy-deezer [--dry-run] [-f]
# 2. Back up the library, then relink tracks that are still missing
python3 link_matches.py link --dry-run
python3 link_matches.py link --quit-music
```

`link` only touches tracks Music.app still reports as missing, so it is safe to re-run. Add `--relocate` to also repoint tracks that are already linked to a different file than the manifest's (e.g. tracks linked to files outside `matches/`). Options: `--manifest`, `--relocate`, `--skip-backup`, `-f/--force` (backup folder), `--library`, `--log-file`.

## Upgrading the "_" playlists to AIFF

[`underscore_aiff_fetch.py`](underscore_aiff_fetch.py) and [`underscore_aiff_relink.py`](underscore_aiff_relink.py) replace the lossy or non-AIFF files of every track in a playlist whose name starts with `_` with a bit-exact AIFF made from Deezer's FLAC, while keeping each track's **Date Added**.

```sh
cd /Users/$USER/code/local_mac/apple_music_library_fix
# 1. Scan Music.app (read-only) -> ~/Music/underscore_playlist_aiffs/non_aiff_tracks.tsv
python3 underscore_aiff_fetch.py --scan-only
# 2. Search Deezer only (no download); review deezer_matches.tsv
python3 underscore_aiff_fetch.py --dry-run [--limit 20]
# 3. Search + download FLAC -> AIFF into ~/Music/underscore_playlist_aiffs, write manifest.tsv
python3 underscore_aiff_fetch.py
# 4. Preview the relink, then do it (backs up the library, relinks one canary track first)
python3 underscore_aiff_relink.py --dry-run
python3 underscore_aiff_relink.py --quit-music
```

**Fetch.** Lists the library tracks that are in a `_` playlist and are not AIFF files (MP3, AAC, WAV, Apple Lossless, ...), skips tracks longer than 20 minutes (`--max-minutes`; mixes and podcasts are not on Deezer), and searches Deezer with the same matcher as `deezer_fetch_missing.py` (artist, title, duration within 6 s). Each match is downloaded as FLAC and converted to AIFF with the same bit-exact check; the AIFF's length must be within 30 s of the library track (`--duration-tolerance`; the search itself still requires 6 s). Deezer serves FLAC for most but not all tracks: when it serves an MP3 instead, the track is dropped (`NO FLAC`), because only AIFF is wanted here. Re-running resumes: tracks already in `deezer_matches.tsv` are not searched again and existing AIFFs are skipped (`-f` redoes them; `--research` searches again). Output files:

| File (in `~/Music/underscore_playlist_aiffs`) | Content |
|---|---|
| `non_aiff_tracks.tsv` | every non-AIFF track in a `_` playlist: ID, tags, kind, current file, Date Added, playlists |
| `deezer_matches.tsv` | MATCH / NO MATCH per track, with Deezer's artist, title, album and duration, or the reason |
| `<Artist> - <Name>.aiff` | the converted files |
| `manifest.tsv` | persistent ID, new AIFF path, and the old kind, location and Date Added of each downloaded track |

**Relink.** For each manifest row, sets the track's file location in Music.app to the AIFF (the track keeps its persistent ID, play count, rating and playlists; Music re-reads the file's tags, so title, artist and album may change). Music's AppleScript cannot set `date added`, so the script protects it instead: it backs up the library first (verified `ditto` copy), relinks **one canary track** and compares its Date Added before and after, and stops with the backup path if it changed. Every other track is checked the same way and any change is logged as `DATE CHANGED`. Tracks already linked to their AIFF are skipped, so it is safe to re-run. The old files are never deleted or modified. Options: `--dry-run`, `--limit N`, `--quit-music`, `--skip-backup`, `--skip-canary`, `-f/--force` (backup folder), `--manifest`, `--dir`, `--library`, `--log-file`.

## Bandcamp purchases

[`bandcamp_purchases.py`](bandcamp_purchases.py) logs in to Bandcamp, lists every purchase of your fan account and downloads each one as AIFF (`aiff-lossless`) into `~/Music/bandcamp_purchases/<Artist> - <Title>/`. [`bandcamp_match.py`](bandcamp_match.py) then compares those files with the Music.app library. [`bandcamp_fetch_missing.py`](bandcamp_fetch_missing.py) holds the shared login and collection code (and a `login` / `collection` command of its own). Only your own purchases are touched and nothing is bought. Needs `python3 -m pip install playwright && python3 -m playwright install chromium`.

Bandcamp shows a browser check and a reCAPTCHA on its login form, so the scripts drive a **visible** Chromium window with a persistent profile in `.bandcamp_profile/` (git-ignored; it holds session cookies). Two ways to log in:

- `bandcamp_username` / `bandcamp_password` in `local_config.json`: the script types them in and you solve the captcha (and 2FA, if set) in the window.
- `bandcamp_identity_cookie` in `local_config.json`: the value of the `identity` cookie of bandcamp.com from your own, already logged-in browser. No captcha is needed while the cookie is valid; if Bandcamp stops accepting it the script falls back to the form.

```sh
cd /Users/$USER/code/local_mac/apple_music_library_fix
python3 bandcamp_purchases.py --dry-run             # log in and list what would be downloaded
python3 bandcamp_purchases.py --limit 1             # try one purchase
python3 bandcamp_purchases.py                       # everything not done yet
python3 bandcamp_purchases.py --only "Recondite"    # purchases whose artist or title contains the text
python3 bandcamp_match.py plan                      # read-only: decide for every downloaded file
python3 bandcamp_match.py apply --dry-run
python3 bandcamp_match.py apply --quit-music        # backup, relink missing tracks, import new ones
```

**Download.** Albums arrive as a zip and are extracted flat; single tracks arrive as one file. Re-running skips finished purchases (a `.complete` marker per folder), never overwrites files without `-f/--force`, and records every purchase in `manifest.tsv`. **A purchase whose download link has expired is skipped** (status `EXPIRED`): Bandcamp then asks for the purchase e-mail address, which the script does not enter. Every audio file is checked with `ffprobe` to be PCM AIFF. Long file names are shortened without losing the extension.

**Match.** Every downloaded file is compared with the library by artist and title (fuzzy) and length (3 s or 2 %): a library track whose file is missing is **relinked** (persistent ID, plays, ratings, playlists and Date Added kept; Date Added is checked on a canary track first, as in `underscore_aiff_relink.py`); a file that is not in the library at all is **imported**; tracks already in the library with a working file, cloud-only tracks, and tracks with the same title but a different length (`REVIEW`) are left alone and listed in `bandcamp_match_plan.tsv`. `apply` backs up the library first. Music.app copies imported files into its own media folder, so imported tracks exist twice (the download folder and the library).

## Local configuration (not committed)

Machine-specific paths live in `local_config.json`, which is git-ignored. Copy the template and fill in your own paths:

```sh
cp local_config.example.json local_config.json
```

| Key | Used by | Meaning |
|---|---|---|
| `deemix_downloads_host` | `deezer_fetch_missing.py` | Host folder bind-mounted as `/downloads` in the Deemix container. |
| `deemix_compose_dir` | `deezer_fetch_missing.py` | Folder with the Deemix `docker-compose.yml` (only used in the "API not reachable" hint). |
| `bandcamp_username`, `bandcamp_password` | `bandcamp_*.py` | Bandcamp login for the form (you still solve the captcha). |
| `bandcamp_identity_cookie` | `bandcamp_*.py` | Optional: your browser's Bandcamp `identity` cookie value, to log in without a captcha. Treat it like a password. |

The scripts derive the Music folder from the current user (`getpass.getuser()`), so no username is hardcoded. `.gitignore` also excludes run logs, TSV/TXT scan output and `missing_deezer/`, because those contain home paths, persistent IDs and file locations.
