#!/usr/bin/env python3
"""Download missing iCloud Music Library tracks and copy them to a local folder.

Reads a TSV (persistent_id, cloud_status, artist, name) such as
icloud_downloadable_20261225.tsv.

Flow (designed to take Music.app's foreground only ONCE, for a few seconds):
  1. Tracks that already have a local file (linked, or an identical-size file under
     ~/Music) are copied straight to the destination. No UI involved.
  2. All remaining tracks are duplicated (AppleScript, background) into a temporary
     playlist "icloud_download_tmp".
  3. One short UI burst: Music is brought to the front, the temp playlist is opened,
     Edit > Select All, Song > Remove Download (only resets tracks whose file is missing;
     they have nothing to delete) and Song > Download. The previously frontmost app is
     then re-activated immediately. Downloads continue in the background.
  4. The script polls the download folders (no UI), copies each finished file to
     ~/Music/icloud_recovered as "<artist> - <name>.<ext>", then deletes the
     temporary playlist.

Afterwards, relink every missing-file track with apple_music_library_fix.py / link_matches.py.

Requirements: Music.app running and signed in; Accessibility permission for the app that
runs this script (VSCodium / Terminal) and Automation permission for Music.

Sources are never modified. Existing files in the destination are not overwritten
unless -f/--force.

Usage:
  python3 icloud_download.py --dry-run
  python3 icloud_download.py
"""

import argparse
import getpass
import logging
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_TSV = SCRIPT_DIR / "icloud_downloadable_20261225.tsv"
# getpass.getuser() honours $USER (same convention as apple_music_library_fix.py).
MUSIC_ROOT = Path("/Users") / getpass.getuser() / "Music"
DEFAULT_DEST = MUSIC_ROOT / "icloud_recovered"
# Folders where Music.app stores downloads (watched while waiting for downloads).
DOWNLOAD_ROOTS = [MUSIC_ROOT / "iTunes", MUSIC_ROOT / "Music" / "Media.localized"]
AUDIO_EXTS = {".mp3", ".m4a", ".m4p", ".m4b", ".aac", ".aif", ".aiff", ".aifc", ".wav", ".caf"}
TMP_PLAYLIST = "icloud_download_tmp"

# argv[1] = persistent ID -> "<class>\t<POSIX path or empty>\t<size>\t<name>\t<cloud status>" or "NOTFOUND".
STATE_SCRIPT = r'''
on run argv
	set pid to item 1 of argv
	tell application "Music"
		try
			set t to first track of library playlist 1 whose persistent ID is pid
		on error
			return "NOTFOUND"
		end try
		set loc to ""
		try
			set l to location of t
			if l is not missing value then set loc to POSIX path of l
		end try
		set sz to ""
		try
			set sz to (size of t) as string
		end try
		set cs to ""
		try
			set cs to (cloud status of t) as string
		end try
		return (class of t as string) & tab & loc & tab & sz & tab & (name of t) & tab & cs
	end tell
end run
'''

# argv = persistent IDs. Recreates the temp playlist and duplicates each track into it
# (background; no UI). Returns the number of tracks added.
PLAYLIST_SCRIPT = r'''
on run argv
	tell application "Music"
		try
			delete (first user playlist whose name is "icloud_download_tmp")
		end try
		set pl to make new user playlist with properties {name:"icloud_download_tmp"}
		set n to 0
		repeat with pid in argv
			try
				duplicate (first track of library playlist 1 whose persistent ID is (pid as string)) to pl
				set n to n + 1
			end try
		end repeat
		return n
	end tell
end run
'''

DELETE_PLAYLIST_SCRIPT = r'''
tell application "Music"
	try
		delete (first user playlist whose name is "icloud_download_tmp")
	end try
end tell
'''

# The single foreground burst. Returns a short report; restores the previous frontmost app.
BURST_SCRIPT = r'''
tell application "System Events"
	set prevApp to name of first application process whose frontmost is true
end tell
set report to ""
set t0 to current date
try
	tell application "Music"
		activate
		set pl to first user playlist whose name is "icloud_download_tmp"
		-- revealing a track of the playlist switches the window to that playlist
		reveal (track 1 of pl)
	end tell
	delay 1
	tell application "System Events" to tell process "Music"
		-- window 1 can be an unnamed dialog: always address the standard window explicitly
		set w to first window whose subrole is "AXStandardWindow"
		set tbl to table 1 of scroll area 2 of splitter group 1 of w
		set clicked to false
		set removed to false
		repeat while ((current date) - t0) < 13
			-- select the track table rows (click the first row title, then Select All)
			try
				click static text 1 of UI element 3 of row 1 of tbl
			end try
			try
				click menu item "Select All" of menu "Edit" of menu bar 1
			end try
			delay 0.5
			if not removed then
				set mi to menu item "Remove Download" of menu "Song" of menu bar 1
				if enabled of mi then
					click mi
					set removed to true
					set report to report & "RemoveDownload=clicked "
					delay 2
				end if
			end if
			set mi to menu item "Download" of menu "Song" of menu bar 1
			if enabled of mi then
				click mi
				set clicked to true
				exit repeat
			end if
			delay 0.5
		end repeat
		if clicked then
			set report to report & "Download=clicked "
		else
			set report to report & "Download=disabled(aborted) "
		end if
	end tell
on error errMsg
	set report to report & "ERR: " & errMsg
end try
try
	tell application prevApp to activate
end try
return report
'''

log = logging.getLogger("icloud_download")


def osa(script, *args, timeout=None):
    res = subprocess.run(["osascript", "-e", script, *args], capture_output=True, text=True, timeout=timeout)
    if res.returncode != 0:
        raise RuntimeError(res.stderr.strip() or "osascript failed")
    return res.stdout.rstrip("\n")


def foreground_burst():
    """Run BURST_SCRIPT with a hard 20 s wall-clock cap; always hand focus back afterwards."""
    prev = osa('tell application "System Events" to return name of first application process whose frontmost is true')
    try:
        return osa(BURST_SCRIPT, timeout=20)
    except subprocess.TimeoutExpired:
        return "ERR: burst exceeded 20 s and was killed"
    finally:
        if prev and prev != "Music":
            subprocess.run(["osascript", "-e", f'tell application "{prev}" to activate'], capture_output=True)


def get_state(pid):
    out = osa(STATE_SCRIPT, pid)
    if out == "NOTFOUND":
        return None
    cls, loc, sz, name, cs = (out.split("\t") + [""] * 5)[:5]
    return {"class": cls, "loc": loc, "size": int(sz) if sz.isdigit() else 0, "name": name, "cloud": cs}


def read_tracks(tsv):
    tracks = []
    for i, line in enumerate(tsv.read_text(encoding="utf-8").splitlines()):
        if i == 0 and line.startswith("persistent_id"):
            continue
        parts = line.split("\t")
        if len(parts) < 4 or not parts[0].strip():
            continue
        tracks.append({"pid": parts[0].strip(), "status": parts[1].strip(),
                       "artist": parts[2].strip(), "name": parts[3].strip()})
    return tracks


def safe_name(s):
    s = re.sub(r'[/:\\*?"<>|\x00-\x1f]', "_", s).strip(" .")
    return s[:150] or "untitled"


def label_of(track):
    return f"{track['artist']} - {track['name']}" if track["artist"] else track["name"]


def dest_name(track, ext):
    return safe_name(label_of(track)) + ext


def walk_audio(roots, skip_dirs=()):
    """Yield (Path, size, mtime) for audio files under roots."""
    for root in roots:
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames
                           if not d.endswith(".musiclibrary") and not d.startswith("Music_Backup_")
                           and d not in skip_dirs]
            for fn in filenames:
                if Path(fn).suffix.lower() in AUDIO_EXTS:
                    p = Path(dirpath) / fn
                    try:
                        st = p.stat()
                    except OSError:
                        continue
                    yield p, st.st_size, st.st_mtime


def build_size_index():
    idx = {}
    for p, size, _ in walk_audio([MUSIC_ROOT], skip_dirs=("icloud_recovered",)):
        idx.setdefault(size, []).append(p)
    return idx


def pick_local(size_idx, size, name):
    """Prefer a same-size local file whose name resembles the track name."""
    cands = size_idx.get(size, []) if size else []
    if not cands:
        return None
    key = re.sub(r"[^a-z0-9]+", "", name.lower())
    for p in cands:
        if key and key[:20] in re.sub(r"[^a-z0-9]+", "", p.stem.lower()):
            return p
    return cands[0]


def copy_track(track, src, dest, force, counts):
    dst = dest / dest_name(track, src.suffix.lower())
    if dst.exists() and not force:
        log.info("SKIPPED %s: %s exists (use -f)", label_of(track), dst.name)
        counts["skipped"] += 1
        return
    shutil.copy2(src, dst)
    log.info("COPIED %s -> %s", label_of(track), dst)
    counts["copied"] += 1


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tsv", type=Path, default=DEFAULT_TSV, help="Track list TSV.")
    ap.add_argument("--dest", type=Path, default=DEFAULT_DEST, help="Destination folder.")
    ap.add_argument("--dry-run", action="store_true", help="Show the plan per track; change nothing.")
    ap.add_argument("-f", "--force", action="store_true", help="Overwrite existing files in the destination.")
    ap.add_argument("--timeout", type=int, default=0,
                    help="Total seconds to wait for all downloads (default 0 = no time limit).")
    ap.add_argument("--log-file", type=Path,
                    default=SCRIPT_DIR / f"icloud_download_{datetime.now():%Y%m%d_%H%M%S}.log")
    args = ap.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s",
                        handlers=[logging.StreamHandler(sys.stdout), logging.FileHandler(args.log_file)])
    if not args.tsv.is_file():
        sys.exit(f"TSV not found: {args.tsv}")
    if subprocess.run(["pgrep", "-x", "Music"], capture_output=True).returncode != 0:
        sys.exit("Music.app is not running; open it (signed in to iCloud Music Library) and retry.")

    tracks = read_tracks(args.tsv)
    log.info("%d tracks in %s -> %s%s", len(tracks), args.tsv, args.dest, " (dry run)" if args.dry_run else "")
    log.info("Indexing local audio files by size ...")
    size_idx = build_size_index()
    if not args.dry_run:
        args.dest.mkdir(parents=True, exist_ok=True)

    counts = {"copied": 0, "skipped": 0, "failed": 0}

    # Phase 1: copy tracks that already have a local file (no UI).
    pending = []
    for t in tracks:
        try:
            st = get_state(t["pid"])
            if st is None:
                log.info("FAILED %s: track not found in Music.app", label_of(t))
                counts["failed"] += 1
                continue
            t["size"] = st["size"]
            src = None
            if st["loc"] and Path(st["loc"]).is_file():
                src = Path(st["loc"])
                log.info("LOCAL (linked) %s: %s", label_of(t), src)
            else:
                src = pick_local(size_idx, st["size"], st["name"])
                if src:
                    log.info("LOCAL (same size) %s: %s", label_of(t), src)
            if src is None:
                pending.append(t)
            elif not args.dry_run:
                copy_track(t, src, args.dest, args.force, counts)
        except Exception as e:  # keep going on per-track errors
            log.info("FAILED %s: %s", label_of(t), e)
            counts["failed"] += 1

    # Skip tracks whose destination file already exists (unless --force).
    todo = []
    for t in pending:
        existing = [p for p in args.dest.glob(safe_name(label_of(t)) + ".*")] if args.dest.exists() else []
        if existing and not args.force:
            log.info("SKIPPED %s: %s exists (use -f)", label_of(t), existing[0].name)
            counts["skipped"] += 1
        else:
            todo.append(t)

    log.info("%d tracks need downloading", len(todo))
    if args.dry_run or not todo:
        for t in todo:
            log.info("WOULD DOWNLOAD %s (%d bytes)", label_of(t), t["size"])
        log.info("SUMMARY: tracks=%d copied=%d skipped=%d failed=%d to_download=%d",
                 len(tracks), counts["copied"], counts["skipped"], counts["failed"], len(todo))
        return

    # Phase 2: temp playlist (background), then ONE short foreground burst.
    added = osa(PLAYLIST_SCRIPT, *[t["pid"] for t in todo])
    log.info("Temp playlist '%s' has %s tracks", TMP_PLAYLIST, added)
    start = time.time() - 2
    log.info("Foreground burst (Music.app will be frontmost for ~10 s, then focus returns) ...")
    report = foreground_burst()
    log.info("Burst result: %s", report)
    if "Download=clicked" not in report:
        osa(DELETE_PLAYLIST_SCRIPT)
        sys.exit("Download was not triggered; see report above.")

    # Phase 3: poll download folders (no UI) and copy finished files.
    waiting = {t["pid"]: t for t in todo}
    claimed = set()
    last_sizes = {}
    deadline = time.time() + args.timeout if args.timeout else float("inf")
    while waiting and time.time() < deadline:
        for p, sz, mtime in walk_audio([r for r in DOWNLOAD_ROOTS if r.exists()]):
            if mtime < start or p in claimed:
                continue
            for pid, t in list(waiting.items()):
                tol = max(65536, t["size"] // 200)
                if abs(sz - t["size"]) <= tol:
                    # require a stable size across two polls so partial downloads are not copied
                    if last_sizes.get(p) == sz:
                        try:
                            copy_track(t, p, args.dest, args.force, counts)
                        except Exception as e:
                            log.info("FAILED %s: %s", label_of(t), e)
                            counts["failed"] += 1
                        claimed.add(p)
                        del waiting[pid]
                    else:
                        last_sizes[p] = sz
                    break
        time.sleep(5)

    for t in waiting.values():
        log.info("FAILED %s: no downloaded file of ~%d bytes after %ds", label_of(t), t["size"], args.timeout)
        counts["failed"] += 1
    osa(DELETE_PLAYLIST_SCRIPT)
    log.info("SUMMARY: tracks=%d copied=%d skipped=%d failed=%d",
             len(tracks), counts["copied"], counts["skipped"], counts["failed"])


if __name__ == "__main__":
    main()
