#!/usr/bin/env python3
"""Relink Music.app tracks to the AIFF files made by underscore_aiff_fetch.py.

Reads <aiff dir>/manifest.tsv (persistent ID -> AIFF file) and, for each track, sets the
track's file location in Music.app to the AIFF. The track keeps its persistent ID, play
counts, rating and playlist membership. Music.app re-reads the new file's tags, so
title/artist/album etc. may change (accepted). "Date Added" must NOT change, and this
script checks that:

  * Music's AppleScript cannot set "date added" (read-only), so it cannot be repaired
    afterwards. The script therefore backs up the library first (verified `ditto` copy, the
    same as apple_music_library_fix.py) and relinks ONE canary track before the rest.
    If the canary's Date Added changed, it stops and tells you how to restore the backup.
  * Every track's Date Added is compared before and after the relink; any change is logged
    as DATE CHANGED and counted.

The old (non-AIFF) files are never deleted or modified; they just stop being used by Music.app.
Re-running is safe: tracks already linked to their AIFF are skipped.

Usage:
  python3 underscore_aiff_relink.py --dry-run             # show what would be relinked
  python3 underscore_aiff_relink.py --quit-music          # backup, canary, then relink all
  python3 underscore_aiff_relink.py --limit 5 --quit-music  # only the first 5 tracks
Requirements: Full Disk Access (library backup) and Automation access to "Music".
"""

import argparse
import csv
import logging
import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import apple_music_library_fix as amf  # noqa: E402  (backup, run, MUSIC_ROOT)
import deezer_fetch_missing as dfm     # noqa: E402  (ffprobe helpers)
import link_matches as lm              # noqa: E402  (current_locations)

DEFAULT_DIR = amf.MUSIC_ROOT / "underscore_playlist_aiffs"
MANIFEST_NAME = "manifest.tsv"

log = logging.getLogger("underscore_aiff_relink")

# AppleScript: relink tracks and verify Date Added. argv[1] = file of "persistent ID<TAB>POSIX path".
# Output per line: "persistent ID<TAB>STATUS<TAB>kind after<TAB>date before<TAB>date after" where
# STATUS is OK, DATE CHANGED (relinked, but Date Added moved) or "ERR: message".
RELINK_SCRIPT = r'''
on run argv
	set theLines to paragraphs of (read POSIX file (item 1 of argv) as «class utf8»)
	set out to {}
	with timeout of 7200 seconds
		tell application "Music"
			repeat with ln in theLines
				if (ln as text) is not "" then
					set AppleScript's text item delimiters to tab
					set pid to text item 1 of (ln as text)
					set p to text item 2 of (ln as text)
					set AppleScript's text item delimiters to ""
					set dBefore to missing value
					set dBeforeText to ""
					try
						set t to (first file track of library playlist 1 whose persistent ID is pid)
						set dBefore to date added of t
						set dBeforeText to dBefore as text
						try
							set location of t to (POSIX file p)
						on error
							set location of t to ((POSIX file p) as alias)
						end try
						if (location of t) is missing value then error "location still missing after set"
						set dAfter to date added of t
						set kAfter to kind of t
						set resultStatus to "OK"
						if dAfter is not dBefore then set resultStatus to "DATE CHANGED"
						set end of out to pid & tab & resultStatus & tab & kAfter & tab & dBeforeText & tab & (dAfter as text)
					on error e
						set end of out to pid & tab & "ERR: " & e & tab & "" & tab & dBeforeText & tab & ""
					end try
				end if
			end repeat
		end tell
	end timeout
	set AppleScript's text item delimiters to linefeed
	return out as text
end run
'''


def relink(pairs):
    """pairs: [(pid, Path)] -> {pid: (status, kind_after, date_before, date_after)}."""
    with tempfile.NamedTemporaryFile("w", suffix=".tsv", delete=False, encoding="utf-8") as tf:
        for pid, path in pairs:
            tf.write(f"{pid}\t{path}\n")
        listfile = tf.name
    try:
        res = amf.run(["osascript", "-e", RELINK_SCRIPT, listfile], check=False)
    finally:
        os.unlink(listfile)
    if res.returncode != 0:
        sys.exit("osascript relink failed:\n" + res.stderr.strip())
    results = {}
    for line in res.stdout.split("\n"):
        parts = line.rstrip("\r").split("\t")
        if len(parts) == 5:
            results[parts[0]] = tuple(parts[1:])
    return results


def read_manifest(path):
    if not path.is_file():
        sys.exit(f"Manifest not found: {path} (run underscore_aiff_fetch.py first)")
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh, delimiter="\t"))


def is_valid_target(path):
    """True if the file is a real AIFF (big-endian PCM) or a real MP3 (underscore_mp3_upgrade.py output)."""
    codec, ext = dfm.audio_codec(path), path.suffix.lower()
    return (codec.startswith("pcm_") and ext in (".aiff", ".aif")) or (codec == "mp3" and ext == ".mp3")


def report(row, res, counts):
    status, kind, d_before, d_after = res
    label = row["label"]
    if status == "OK":
        counts["ok"] += 1
        log.info("RELINKED: %s -> %s  [%s; Date Added unchanged: %s]", label, row["destination"], kind, d_before)
    elif status == "DATE CHANGED":
        counts["date_changed"] += 1
        log.error("DATE CHANGED: %s  Date Added %s -> %s (relinked to %s)", label, d_before, d_after, row["destination"])
    else:
        counts["failed"] += 1
        log.info("RELINK FAILED: %s -> %s : %s", label, row["destination"], status)


# AppleScript: current kind ("AIFF audio file", "MPEG audio file", ...) and POSIX location per persistent ID.
# argv[1] = file with one persistent ID per line. Output: "ID<TAB>kind<TAB>POSIX path".
STATE_SCRIPT = r'''
on run argv
	set ids to paragraphs of (read POSIX file (item 1 of argv) as «class utf8»)
	set out to {}
	with timeout of 7200 seconds
		tell application "Music"
			repeat with p in ids
				if (p as text) is not "" then
					set k to ""
					set loc to ""
					try
						set t to (first file track of library playlist 1 whose persistent ID is (p as text))
						set k to kind of t
						set l to location of t
						if l is not missing value then set loc to POSIX path of l
					end try
					set end of out to (p as text) & tab & k & tab & loc
				end if
			end repeat
		end tell
	end timeout
	set AppleScript's text item delimiters to linefeed
	return out as text
end run
'''


def current_state(pids):
    """{persistent ID: (kind, POSIX location)} as currently set in Music.app."""
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as tf:
        tf.write("\n".join(pids) + "\n")
        listfile = tf.name
    try:
        res = amf.run(["osascript", "-e", STATE_SCRIPT, listfile], check=False)
    finally:
        os.unlink(listfile)
    if res.returncode != 0:
        sys.exit("osascript state query failed:\n" + res.stderr.strip())
    out = {}
    for line in res.stdout.split("\n"):
        parts = line.rstrip("\r").split("\t")
        if len(parts) == 3:
            out[parts[0]] = (parts[1], parts[2])
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", type=Path, default=DEFAULT_DIR, help="AIFF folder with manifest.tsv (default %(default)s)")
    ap.add_argument("--manifest", type=Path, default=None, help="manifest (default <dir>/manifest.tsv)")
    ap.add_argument("--limit", type=int, default=0, help="only relink the first N tracks")
    ap.add_argument("--repoint-aiff", action="store_true",
                    help="also repoint tracks that are ALREADY AIFF files in Music.app (default: leave them "
                         "alone, e.g. tracks another job already relinked to a different AIFF)")
    ap.add_argument("--dry-run", action="store_true", help="no backup, no changes to Music.app")
    ap.add_argument("-f", "--force", action="store_true", help="overwrite an existing backup folder")
    ap.add_argument("--skip-backup", action="store_true", help="do NOT back up the library (not recommended)")
    ap.add_argument("--skip-canary", action="store_true",
                    help="do NOT relink one track first to check Date Added (not recommended)")
    ap.add_argument("--quit-music", action="store_true", help="quit Music.app before backing up")
    ap.add_argument("--library", type=Path, default=amf.LIBRARY_BUNDLE, help="library bundle to back up")
    ap.add_argument("--log-file", type=Path, default=None,
                    help="log file (default: underscore_aiff_relink_<timestamp>.log next to this script)")
    args = ap.parse_args()

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_file = args.log_file or HERE / f"underscore_aiff_relink_{stamp}.log"
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s",
                        handlers=[logging.StreamHandler(sys.stdout), logging.FileHandler(log_file)])
    log.info("Log file: %s%s", log_file, "  (DRY RUN)" if args.dry_run else "")

    manifest = args.manifest or args.dir / MANIFEST_NAME
    rows = read_manifest(manifest)
    log.info("Manifest %s: %d track(s)", manifest, len(rows))

    # Skip tracks already linked to their file, tracks that are already AIFF (unless --repoint-aiff),
    # and files that are missing/invalid. (Reading state does not need Music closed; the backup below does.)
    state = current_state([r["persistent_id"] for r in rows])
    todo, n_already_aiff = [], 0
    for r in rows:
        dest = Path(r["destination"])
        kind, loc = state.get(r["persistent_id"], ("", ""))
        if not dest.is_file():
            log.info("FILE MISSING, skipped: %s -> %s", r["label"], dest)
        elif not is_valid_target(dest):
            log.info("NOT A VALID AIFF/MP3, skipped: %s -> %s", r["label"], dest)
        elif loc == str(dest):
            log.info("ALREADY LINKED, skipped: %s", r["label"])
        elif "AIFF" in kind and dest.suffix.lower() in (".aiff", ".aif") and not args.repoint_aiff:
            n_already_aiff += 1
            log.info("ALREADY AIFF (%s), left alone: %s", loc or "no file", r["label"])
        else:
            todo.append(r)
    if n_already_aiff:
        log.info("%d track(s) are already AIFF in Music.app and were left alone (--repoint-aiff changes that)",
                 n_already_aiff)
    if args.limit:
        todo = todo[: args.limit]
        log.info("--limit: only the first %d track(s)", len(todo))

    if args.dry_run:
        for r in todo:
            log.info("WOULD RELINK: %s (id %s) -> %s   [now %s %s, Date Added %s]", r["label"], r["persistent_id"],
                     r["destination"], r["old_kind"], r["old_location"] or "(missing)", r["date_added"])
        log.info("RELINK SUMMARY: manifest=%d would_relink=%d  (DRY RUN)", len(rows), len(todo))
        return 0
    if not todo:
        log.info("RELINK SUMMARY: manifest=%d nothing to relink", len(rows))
        return 0

    # Back up (Music must be closed for a consistent copy).
    backup = None
    if args.skip_backup:
        log.warning("Backup skipped by --skip-backup")
    else:
        amf.ensure_music_quit(args.quit_music)
        backup = amf.backup_library(args.library, args.force)

    counts = {"ok": 0, "date_changed": 0, "failed": 0}

    # Canary: one track first. Date Added cannot be restored from AppleScript, so find out on one.
    if not args.skip_canary:
        canary, todo = todo[0], todo[1:]
        log.info("Canary: relinking one track first to check Date Added: %s", canary["label"])
        res = relink([(canary["persistent_id"], Path(canary["destination"]))]).get(
            canary["persistent_id"], ("ERR: no result returned", "", "", ""))
        report(canary, res, counts)
        if res[0] != "OK":
            reason = ("Date Added changed" if res[0] == "DATE CHANGED" else f"canary failed ({res[0]})")
            sys.exit(f"STOPPED after the canary track: {reason}. No other track was touched."
                     + (f" To undo, quit Music.app and restore the library from the backup {backup}."
                        if backup else ""))
        log.info("Canary OK: Date Added unchanged, continuing with %d more track(s)", len(todo))

    if todo:
        log.info("Relinking %d track(s) in Music.app ...", len(todo))
        results = relink([(r["persistent_id"], Path(r["destination"])) for r in todo])
        for r in todo:
            report(r, results.get(r["persistent_id"], ("ERR: no result returned", "", "", "")), counts)

    log.info("RELINK SUMMARY: manifest=%d relinked=%d date_changed=%d failed=%d%s",
             len(rows), counts["ok"], counts["date_changed"], counts["failed"],
             f"  backup={backup}" if backup else "")
    return 1 if (counts["date_changed"] or counts["failed"]) else 0


if __name__ == "__main__":
    sys.exit(main())
