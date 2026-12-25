#!/usr/bin/env python3
"""Fix "original file could not be found" tracks in Music.app.

Steps:
  1. Back up the Music library database ("Music Library.musiclibrary" bundle)
     to /Users/$USER/Music/Music_Backup_<timestamp>/ using `ditto`, then verify
     the copy (file count + total bytes). Music.app must not be running.
  2. Ask Music.app (AppleScript) for every file track whose location is
     "missing value" (the "not found" tracks).
  3. For each one, search /Users/$USER/Music for the audio file by
     name / artist / album / duration and log whether it was FOUND or NOT FOUND.
  4. Relink found tracks by setting the track's location in Music.app and
     log RELINKED / RELINK FAILED.

Requirements (grant to the terminal app running this script):
  - Full Disk Access (System Settings > Privacy & Security) to read the
    protected library bundle.
  - Automation permission to control "Music" (prompted on first run).

Standard library only. Usage examples:
  python3 apple_music_library_fix.py --dry-run          # scan + match, change nothing
  python3 apple_music_library_fix.py --dry-run --full-disk   # search the whole startup disk
  python3 apple_music_library_fix.py --quit-music       # backup, then fix
  python3 apple_music_library_fix.py --skip-backup      # NOT recommended
"""

import argparse
import difflib
import logging
import getpass
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unicodedata
from collections import defaultdict
from datetime import datetime
from pathlib import Path

# getpass.getuser() honours $USER (falls back to the passwd database).
MUSIC_ROOT = Path("/Users") / getpass.getuser() / "Music"
LIBRARY_BUNDLE = MUSIC_ROOT / "Music" / "Music Library.musiclibrary"

# Formats Music.app can actually play/import (no flac/ogg - relinking those fails).
AUDIO_EXTS = {".mp3", ".m4a", ".m4p", ".m4b", ".aac", ".aif", ".aiff", ".aifc", ".wav", ".caf"}

# Directories never searched for replacement files.
SKIP_DIR_SUFFIXES = (".musiclibrary",)
SKIP_DIR_PREFIXES = ("Music_Backup_",)

# --full-disk: walk "/" but never descend into these absolute paths.
#   /Volumes  - other mounted disks and network shares
#   /System   - read-only OS volume; /System/Volumes/Data would duplicate every file
#   others    - virtual/system-only trees with no user audio
FULL_DISK_EXCLUDES = (
    "/Volumes", "/System", "/dev", "/cores", "/private/var/vm", "/private/var/db",
    "/private/var/folders", "/Library/Caches", "/.Spotlight-V100", "/.fseventsd",
    "/.DocumentRevisions-V100", "/.MobileBackups", "/.vol", "/net", "/home",
)

DURATION_TOLERANCE_S = 3.0
FUZZY_CUTOFF = 0.9  # difflib similarity (0-1) for close filename matches

log = logging.getLogger("apple_music_library_fix")

# AppleScript: list file tracks whose file is missing.
# Output: one line per track, tab separated: persistent ID, name, artist, album, duration.
# Property lists are fetched in bulk (one Apple event each) so this stays fast
# on large libraries; the loop below only touches local lists.
SCAN_SCRIPT = r'''
on safeText(v)
	try
		if v is missing value then return ""
		return v as text
	on error
		return ""
	end try
end safeText

with timeout of 7200 seconds
	tell application "Music"
		set lib to library playlist 1
		set pids to persistent ID of every file track of lib
		set nms to name of every file track of lib
		set arts to artist of every file track of lib
		set albs to album of every file track of lib
		set durs to duration of every file track of lib
		set locs to location of every file track of lib
		set out to {}
		repeat with i from 1 to (count of pids)
			if (item i of locs) is missing value then
				set end of out to (my safeText(item i of pids)) & tab & (my safeText(item i of nms)) & tab & (my safeText(item i of arts)) & tab & (my safeText(item i of albs)) & tab & (my safeText(item i of durs))
			end if
		end repeat
	end tell
end timeout
set AppleScript's text item delimiters to linefeed
return out as text
'''

# AppleScript: relink tracks. argv[1] = file of "persistent ID<TAB>POSIX path" lines.
# Output: "persistent ID<TAB>OK" or "persistent ID<TAB>ERR: message" per line.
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
					try
						set t to (first file track of library playlist 1 whose persistent ID is pid)
						try
							set location of t to (POSIX file p)
						on error
							set location of t to ((POSIX file p) as alias)
						end try
						if (location of t) is missing value then error "location still missing after set"
						set end of out to pid & tab & "OK"
					on error e
						set end of out to pid & tab & "ERR: " & e
					end try
				end if
			end repeat
		end tell
	end timeout
	set AppleScript's text item delimiters to linefeed
	return out as text
end run
'''


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def run(cmd, check=True, **kw):
    return subprocess.run(cmd, check=check, capture_output=True, text=True, **kw)


def norm(s):
    """Normalise for comparison: strip accents/case/punctuation, '&' -> 'and'."""
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = s.lower().replace("&", " and ")
    return re.sub(r"[\W_]+", " ", s).strip()


def strip_track_number(stem):
    """'01 - Name', '1-05 Name', '12. Name' -> 'Name'."""
    return re.sub(r"^(?:\d{1,2}[-.]\d{1,3}|\d{1,3})[\s._-]+", "", stem)


def music_running():
    return run(["pgrep", "-x", "Music"], check=False).returncode == 0


def tree_stats(root):
    """(file_count, total_bytes) for a directory tree."""
    count = size = 0
    for dirpath, _dirs, files in os.walk(root):
        for f in files:
            count += 1
            try:
                size += (Path(dirpath) / f).stat().st_size
            except OSError:
                pass
    return count, size


# --------------------------------------------------------------------------- #
# Step 1: backup
# --------------------------------------------------------------------------- #
def ensure_music_quit(quit_music):
    if not music_running():
        return
    if not quit_music:
        sys.exit("Music.app is running. Quit it first (or pass --quit-music) so the "
                 "database backup is consistent.")
    log.info("Quitting Music.app ...")
    run(["osascript", "-e", 'tell application "Music" to quit'], check=False)
    for _ in range(60):
        if not music_running():
            return
        time.sleep(0.5)
    sys.exit("Music.app did not quit within 30s; aborting.")


def backup_library(library, force):
    if not library.exists():
        sys.exit(f"Library bundle not found: {library}")
    src_count, src_size = tree_stats(library)
    if src_count == 0:
        sys.exit(f"Library bundle looks empty/unreadable ({library}). The terminal "
                 "needs Full Disk Access (System Settings > Privacy & Security).")

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    dest_dir = MUSIC_ROOT / f"Music_Backup_{stamp}"
    dest = dest_dir / library.name
    if dest.exists() and not force:
        sys.exit(f"Backup destination already exists: {dest} (use -f/--force)")
    if dest.exists():
        shutil.rmtree(dest)
    dest_dir.mkdir(parents=True, exist_ok=True)

    log.info("Backing up %s -> %s (%d files, %.1f MB)", library, dest, src_count, src_size / 1e6)
    run(["ditto", str(library), str(dest)])
    dst_count, dst_size = tree_stats(dest)
    if (dst_count, dst_size) != (src_count, src_size):
        sys.exit(f"Backup verification FAILED: source {src_count} files/{src_size} bytes, "
                 f"backup {dst_count} files/{dst_size} bytes. Nothing was modified.")
    log.info("Backup verified OK: %d files, %.1f MB at %s", dst_count, dst_size / 1e6, dest)
    return dest


# --------------------------------------------------------------------------- #
# Step 2: scan Music.app for missing tracks
# --------------------------------------------------------------------------- #
def scan_missing():
    log.info("Asking Music.app for tracks with missing files (can take a while) ...")
    res = run(["osascript", "-e", SCAN_SCRIPT], check=False)
    if res.returncode != 0:
        sys.exit("osascript scan failed (grant Automation access to Music?):\n" + res.stderr.strip())
    tracks = []
    for line in res.stdout.split("\n"):
        if not line.strip():
            continue
        parts = line.rstrip("\r").split("\t")
        if len(parts) != 5:
            log.warning("Skipping malformed scan line: %r", line)
            continue
        pid, name, artist, album, dur = parts
        try:
            duration = float(dur.replace(",", "."))
        except ValueError:
            duration = None
        tracks.append({"pid": pid, "name": name, "artist": artist, "album": album,
                       "duration": duration})
    return tracks


# --------------------------------------------------------------------------- #
# Step 3: find files on disk
# --------------------------------------------------------------------------- #
def build_index(roots, exclude=(), quiet_errors=False):
    """Map normalised file stem -> [Path]. Also reports unreadable directories.

    exclude: absolute directory paths that are never descended into.
    quiet_errors: count unreadable dirs and only log a summary (used for --full-disk,
    where hundreds of SIP/TCC-protected system dirs are expected).
    """
    index = defaultdict(list)
    nfiles = 0
    excluded = {os.path.normpath(e) for e in exclude}
    unreadable = []

    def onerror(err):
        if quiet_errors:
            unreadable.append(err.filename)
        else:
            log.warning("Cannot read %s (%s) - files there will not be found", err.filename, err.strerror)

    for root in roots:
        log.info("Indexing audio files under %s ...", root)
        # os.walk does not follow symlinks (followlinks=False), so no loops / double counting.
        for dirpath, dirs, files in os.walk(root, onerror=onerror):
            dirs[:] = [d for d in dirs
                       if not d.endswith(SKIP_DIR_SUFFIXES) and not d.startswith(SKIP_DIR_PREFIXES)
                       and os.path.join(dirpath, d) not in excluded]
            for f in files:
                if f.startswith("._"):
                    continue
                p = Path(dirpath) / f
                if p.suffix.lower() not in AUDIO_EXTS:
                    continue
                nfiles += 1
                stem = p.stem
                for key in {norm(stem), norm(strip_track_number(stem))}:
                    if key:
                        index[key].append(p)
    log.info("Indexed %d audio files under %s", nfiles, ", ".join(str(r) for r in roots))
    if unreadable:
        log.info("Skipped %d unreadable director(ies) (protected system paths), e.g.: %s",
                 len(unreadable), ", ".join(str(u) for u in unreadable[:5]))
    return index


def file_duration(path):
    """Duration in seconds via Spotlight metadata, or None if unavailable."""
    res = run(["mdls", "-raw", "-name", "kMDItemDurationSeconds", str(path)], check=False)
    try:
        return float(res.stdout.strip())
    except ValueError:
        return None


def fuzzy_matches(track, index, cutoff):
    """Close (but not exact) filename matches: [(ratio, normalised key, [Path])], best first."""
    nname, nart = norm(track["name"]), norm(track["artist"])
    if not nname:
        return []
    exact = {nname}
    if nart:
        exact |= {f"{nart} {nname}", f"{nname} {nart}"}
    keys = [k for k in index if k not in exact]
    out = []
    for k in difflib.get_close_matches(nname, keys, n=5, cutoff=cutoff):
        out.append((difflib.SequenceMatcher(None, nname, k).ratio(), k, index[k]))
    out.sort(key=lambda x: x[0], reverse=True)
    return out


def find_candidates(track, index, fuzzy, cutoff=FUZZY_CUTOFF):
    nname, nart = norm(track["name"]), norm(track["artist"])
    if not nname:
        return [], "empty track name"
    keys = [nname]
    if nart:
        keys += [f"{nart} {nname}", f"{nname} {nart}"]
    seen, cands = set(), []
    for k in keys:
        for p in index.get(k, []):
            if p not in seen:
                seen.add(p)
                cands.append(p)
    if not cands and fuzzy:
        for k in difflib.get_close_matches(nname, list(index), n=5, cutoff=cutoff):
            for p in index[k]:
                if p not in seen:
                    seen.add(p)
                    cands.append(p)
    return cands, ("" if cands else "no file with a matching name")


def score(path, track):
    nart, nalb = norm(track["artist"]), norm(track["album"])
    parents = [norm(x) for x in path.parts[-4:-1]]
    stem = norm(path.stem)
    s = 0
    if nart and (nart in stem or any(nart and (nart in p or (p and p in nart)) for p in parents if p)):
        s += 2
    if nalb and any(p == nalb for p in parents):
        s += 1
    return s


def pick_match(track, index, fuzzy, check_duration, cutoff=FUZZY_CUTOFF):
    """Return (path_or_None, reason)."""
    cands, reason = find_candidates(track, index, fuzzy, cutoff)
    if not cands:
        return None, reason

    if check_duration and track["duration"]:
        kept = []
        for p in cands:
            d = file_duration(p)
            if d is None or abs(d - track["duration"]) <= DURATION_TOLERANCE_S:
                kept.append(p)
        if not kept:
            return None, (f"{len(cands)} name match(es) rejected: duration differs from "
                          f"{track['duration']:.1f}s by more than {DURATION_TOLERANCE_S:.0f}s")
        cands = kept

    ranked = sorted(cands, key=lambda p: score(p, track), reverse=True)
    best = score(ranked[0], track)
    top = [p for p in ranked if score(p, track) == best]
    if len(top) == 1:
        return top[0], ""
    # Several equally good candidates: fine if they are byte-identical copies.
    try:
        if len({p.stat().st_size for p in top}) == 1:
            return top[0], f"{len(top)} same-size duplicate files, picked first"
    except OSError:
        pass
    return None, "AMBIGUOUS: " + " | ".join(str(p) for p in top[:5])


# --------------------------------------------------------------------------- #
# Step 4: relink
# --------------------------------------------------------------------------- #
def relink(pairs):
    """pairs: [(pid, Path)] -> {pid: error_or_None}."""
    with tempfile.NamedTemporaryFile("w", suffix=".tsv", delete=False, encoding="utf-8") as tf:
        for pid, path in pairs:
            tf.write(f"{pid}\t{path}\n")
        listfile = tf.name
    try:
        res = run(["osascript", "-e", RELINK_SCRIPT, listfile], check=False)
    finally:
        os.unlink(listfile)
    if res.returncode != 0:
        sys.exit("osascript relink failed:\n" + res.stderr.strip())
    results = {}
    for line in res.stdout.split("\n"):
        if "\t" not in line:
            continue
        pid, status = line.rstrip("\r").split("\t", 1)
        results[pid] = None if status == "OK" else status
    return results


def label(t):
    who = f"{t['artist']} - {t['name']}" if t["artist"] else t["name"]
    return f"{who} [{t['album']}]" if t["album"] else who


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true",
                    help="scan and match only: no backup, no changes to Music.app")
    ap.add_argument("-f", "--force", action="store_true", help="overwrite an existing backup folder")
    ap.add_argument("--skip-backup", action="store_true", help="do NOT back up the library (not recommended)")
    ap.add_argument("--quit-music", action="store_true", help="quit Music.app automatically before backing up")
    ap.add_argument("--library", type=Path, default=LIBRARY_BUNDLE, help="library bundle to back up")
    ap.add_argument("--search-root", type=Path, action="append",
                    help=f"folder to search for files (repeatable, default {MUSIC_ROOT})")
    ap.add_argument("--full-disk", action="store_true",
                    help="search the entire startup disk (/) for missing files; skips /Volumes, "
                         "/System and other system-only paths. Needs Full Disk Access. "
                         "Overrides --search-root")
    ap.add_argument("--fuzzy", action="store_true", help="also try close filename matches when relinking")
    ap.add_argument("--fuzzy-cutoff", type=float, default=FUZZY_CUTOFF,
                    help="minimum similarity 0-1 for fuzzy matches (default %(default)s)")
    ap.add_argument("--print-fuzzy", action="store_true",
                    help="only print fuzzy (close, non-exact) filename matches for each missing "
                         "track, then exit: no backup, no changes to Music.app")
    ap.add_argument("--ignore-duration", action="store_true", help="do not compare durations via Spotlight")
    ap.add_argument("--log-file", type=Path, default=None,
                    help="log file (default: apple_music_library_fix_<timestamp>.log next to this script)")
    args = ap.parse_args()

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_file = args.log_file or Path(__file__).resolve().parent / f"apple_music_library_fix_{stamp}.log"
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s",
                        handlers=[logging.StreamHandler(sys.stdout), logging.FileHandler(log_file)])
    log.info("Log file: %s%s", log_file, "  (DRY RUN)" if args.dry_run else "")

    # 1. Backup (Music must be closed so the database is consistent).
    if args.print_fuzzy:
        log.info("--print-fuzzy: read-only, skipping backup")
    elif args.dry_run:
        log.info("Dry run: skipping backup")
    elif args.skip_backup:
        log.warning("Backup skipped by --skip-backup")
    else:
        ensure_music_quit(args.quit_music)
        backup_library(args.library, args.force)

    # 2. Find the broken tracks.
    missing = scan_missing()
    log.info("Found %d track(s) whose file Music.app cannot find", len(missing))
    if not missing:
        return 0

    # 3. Search disk.
    if args.full_disk:
        if args.search_root:
            log.info("--full-disk given: ignoring --search-root")
        log.info("Full-disk search of / (excluding %s) - this can take several minutes",
                 ", ".join(FULL_DISK_EXCLUDES))
        index = build_index([Path("/")], exclude=FULL_DISK_EXCLUDES, quiet_errors=True)
    else:
        index = build_index(args.search_root or [MUSIC_ROOT])

    if args.print_fuzzy:
        n_with = 0
        for t in missing:
            matches = fuzzy_matches(t, index, args.fuzzy_cutoff)
            if not matches:
                continue
            n_with += 1
            log.info("MISSING: %s (id %s)", label(t), t["pid"])
            for ratio, _key, paths in matches:
                for p in paths:
                    log.info("   FUZZY %.2f: %s", ratio, p)
        log.info("FUZZY SUMMARY: missing=%d with_fuzzy_matches=%d cutoff=%.2f",
                 len(missing), n_with, args.fuzzy_cutoff)
        return 0

    found = []
    n_found = n_not_found = 0
    for t in missing:
        log.info("MISSING: %s (id %s)", label(t), t["pid"])
        path, reason = pick_match(t, index, args.fuzzy, not args.ignore_duration, args.fuzzy_cutoff)
        if path:
            n_found += 1
            found.append((t, path))
            log.info("   FOUND: %s%s", path, f"  ({reason})" if reason else "")
        else:
            n_not_found += 1
            log.info("   NOT FOUND: %s", reason)

    # 4. Relink.
    n_ok = n_fail = 0
    if found and not args.dry_run:
        log.info("Relinking %d track(s) in Music.app ...", len(found))
        results = relink([(t["pid"], p) for t, p in found])
        for t, p in found:
            err = results.get(t["pid"], "no result returned")
            if err is None:
                n_ok += 1
                log.info("RELINKED: %s -> %s", label(t), p)
            else:
                n_fail += 1
                log.info("RELINK FAILED: %s -> %s : %s", label(t), p, err)
    elif found:
        log.info("Dry run: %d track(s) would be relinked", len(found))

    log.info("SUMMARY: missing=%d found=%d not_found=%d relinked=%d relink_failed=%d",
             len(missing), n_found, n_not_found, n_ok, n_fail)
    return 0


if __name__ == "__main__":
    sys.exit(main())
