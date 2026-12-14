# apple_music_library_fix

Fixes "original file could not be found" (exclamation mark) tracks in Music.app by locating the audio files on disk and relinking them.

Script: [`apple_music_library_fix.py`](apple_music_library_fix.py) (Python 3, standard library only, macOS).

## What it does

1. **Backup** — copies `/Users/robert/Music/Music/Music Library.musiclibrary` to `/Users/robert/Music/Music_Backup_<timestamp>/` with `ditto`, then verifies file count and total bytes. Music.app must not be running (use `--quit-music` to quit it automatically). Only the library database bundle is backed up, **not the song files**; the script never moves, edits or deletes audio files (relinking only changes track locations in the database).
2. **Scan** — asks Music.app via AppleScript for every file track whose location is `missing value`.
3. **Search** — indexes audio files under `/Users/robert/Music` (skipping `*.musiclibrary` and `Music_Backup_*`) and matches each missing track by name, artist, album and duration (duration read with Spotlight `mdls`, tolerance 3 s).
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
python3 /Users/robert/code/local_mac/apple_music_library_fix/apple_music_library_fix.py --dry-run

# Backup, then relink (quits Music.app first if it is running)
python3 /Users/robert/code/local_mac/apple_music_library_fix/apple_music_library_fix.py --quit-music

# Show only close (fuzzy) filename matches; read-only
python3 /Users/robert/code/local_mac/apple_music_library_fix/apple_music_library_fix.py --print-fuzzy
```

## Options

| Option | Description |
|---|---|
| `--dry-run` | Scan and match only; no backup, no relinking. |
| `-f`, `--force` | Overwrite an existing backup folder. |
| `--skip-backup` | Do not back up the library (not recommended). |
| `--quit-music` | Quit Music.app automatically before backing up. |
| `--library PATH` | Library bundle to back up (default: `Music Library.musiclibrary`). |
| `--search-root PATH` | Folder to search for files; repeatable (default: `/Users/robert/Music`). |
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
