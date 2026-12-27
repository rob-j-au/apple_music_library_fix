#!/usr/bin/env python3
"""Match the AIFFs downloaded by bandcamp_purchases.py against the Music.app library, then relink or import.

For every audio file in the Bandcamp download folder it looks for the same song in the library
(artist + title, fuzzy, and the length must agree) and decides:

  RELINK      the library has the track but its file is missing ("original file could not be found")
              -> point the existing library track at the Bandcamp AIFF. Persistent ID, play counts,
                 ratings, playlists and "Date Added" are kept (checked after every relink).
  IN_LIBRARY  the library already has the track with a working file -> nothing to do (the lossy/lossless
              kind of that file is shown so you can see where an upgrade would be possible).
  CLOUD_ONLY  the library has the track only in the cloud (no file on this Mac) -> left alone, listed.
  REVIEW      a track with the same title exists but the length differs, or several candidates tie
              -> NOT imported, listed for you to decide (importing it could create a duplicate).
  IMPORT      nothing like it in the library -> add the file to the library.

Steps (subcommands):
  plan   read the library (read-only) and write the decisions to <out>/bandcamp_match_plan.tsv
  apply  back up the library, relink ONE canary track and check Date Added, relink the rest, then import
         (one canary import first; its location is checked so you know whether Music.app copied the file).

Usage:
  python3 bandcamp_match.py plan
  python3 bandcamp_match.py apply --dry-run
  python3 bandcamp_match.py apply --quit-music
"""

import argparse
import csv
import difflib
import json
import logging
import subprocess
import sys
import tempfile
from collections import defaultdict
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import apple_music_library_fix as amf   # noqa: E402  (norm, backup, relink helpers, MUSIC_ROOT)

DEFAULT_DIR = amf.MUSIC_ROOT / "bandcamp_purchases"
PLAN_NAME = "bandcamp_match_plan.tsv"
PLAN_COLS = ["action", "file", "artist", "title", "album", "seconds", "lib_pid", "lib_artist", "lib_name",
             "lib_kind", "lib_location", "lib_date_added", "note"]
TITLE_MIN = 0.88          # fuzzy title similarity for a confident match
ARTIST_MIN = 0.55
DUR_TOL_S, DUR_TOL_FRAC = 3.0, 0.02
AUDIO_EXTS = {".aiff", ".aif"}

log = logging.getLogger("bandcamp_match")

# Every track of the library: persistent ID, name, artist, album, duration, kind, date added; then
# "@@" and "persistent ID<TAB>POSIX path" for every FILE track that has a file ("" = file missing).
LIBRARY_SCRIPT = r'''
on safeText(v)
	try
		if v is missing value then return ""
		return v as text
	on error
		return ""
	end try
end safeText

with timeout of 3600 seconds
	tell application "Music"
		set lib to library playlist 1
		set pids to persistent ID of every track of lib
		set nms to name of every track of lib
		set arts to artist of every track of lib
		set albs to album of every track of lib
		set durs to duration of every track of lib
		set kinds to kind of every track of lib
		set dts to date added of every track of lib
		set fpids to persistent ID of every file track of lib
		set flocs to location of every file track of lib
	end tell
end timeout
set out to {}
repeat with i from 1 to (count of pids)
	set end of out to (my safeText(item i of pids)) & tab & (my safeText(item i of nms)) & tab & (my safeText(item i of arts)) & tab & (my safeText(item i of albs)) & tab & (my safeText(item i of durs)) & tab & (my safeText(item i of kinds)) & tab & (my safeText(item i of dts))
end repeat
set end of out to "@@"
repeat with i from 1 to (count of fpids)
	set loc to ""
	try
		set l to item i of flocs
		if l is not missing value then set loc to POSIX path of l
	end try
	set end of out to (my safeText(item i of fpids)) & tab & loc
end repeat
set AppleScript's text item delimiters to linefeed
return out as text
'''

# Import one file; prints the persistent ID and POSIX location Music.app gave the new track.
IMPORT_SCRIPT = r'''
on run argv
	with timeout of 600 seconds
		tell application "Music"
			set t to add (POSIX file (item 1 of argv)) to library playlist 1
			set loc to ""
			try
				set loc to POSIX path of (location of t)
			end try
			return (persistent ID of t) & tab & loc
		end tell
	end timeout
end run
'''


# --------------------------------------------------------------------------- #
def ffprobe_info(path):
    res = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-select_streams",
                          "a:0", "-show_streams", str(path)], capture_output=True, text=True)
    try:
        j = json.loads(res.stdout)
    except ValueError:
        return None
    tags = {k.lower(): v for k, v in (j.get("format", {}).get("tags") or {}).items()}
    streams = j.get("streams") or []
    return {"title": tags.get("title", ""), "artist": tags.get("artist") or tags.get("album_artist", ""),
            "album": tags.get("album", ""), "seconds": float(j.get("format", {}).get("duration") or 0),
            "codec": streams[0].get("codec_name", "") if streams else ""}


def read_library():
    """[{pid, name, artist, album, seconds, kind, date_added, location, is_file}] for the whole library."""
    log.info("Reading the whole library from Music.app (about half a minute) ...")
    res = amf.run(["osascript", "-e", LIBRARY_SCRIPT], check=False, timeout=3700)
    if res.returncode != 0:
        sys.exit("osascript library query failed (Music.app hung or Automation not allowed?):\n" + res.stderr.strip())
    head, _, tail = res.stdout.partition("\n@@\n")
    locs = {}
    for line in tail.split("\n"):
        if "\t" in line:
            pid, loc = line.rstrip("\r").split("\t", 1)
            locs[pid] = loc
    tracks = []
    for line in head.split("\n"):
        parts = line.rstrip("\r").split("\t")
        if len(parts) != 7:
            continue
        pid, name, artist, album, dur, kind, dated = parts
        try:
            seconds = float(dur.replace(",", "."))
        except ValueError:
            seconds = 0.0
        tracks.append({"pid": pid, "name": name, "artist": artist, "album": album, "seconds": seconds,
                       "kind": kind, "date_added": dated, "is_file": pid in locs, "location": locs.get(pid, "")})
    log.info("Library: %d track(s), %d file tracks, %d with a missing file, %d without a file (cloud)",
             len(tracks), sum(t["is_file"] for t in tracks),
             sum(1 for t in tracks if t["is_file"] and not t["location"]), sum(1 for t in tracks if not t["is_file"]))
    return tracks


def sim(a, b):
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    return difflib.SequenceMatcher(None, a, b).ratio()


def dur_ok(a, b):
    return not a or not b or abs(a - b) <= max(DUR_TOL_S, DUR_TOL_FRAC * max(a, b))


def build_index(tracks):
    by_artist = defaultdict(list)
    for t in tracks:
        t["n_name"], t["n_artist"] = amf.norm(t["name"]), amf.norm(t["artist"])
        by_artist[t["n_artist"]].append(t)
    return by_artist


def candidates(f, tracks, by_artist):
    """Library tracks with a similar title and artist -> [(title_sim, artist_sim, track)] best first."""
    n_title, n_artist = amf.norm(f["title"]), amf.norm(f["artist"])
    pool = []
    for a, lst in by_artist.items():                      # artists: equal, contained in each other, or similar
        s = 1.0 if a == n_artist else (0.9 if (a and n_artist and (a in n_artist or n_artist in a)) else sim(a, n_artist))
        if s >= ARTIST_MIN:
            pool += [(s, t) for t in lst]
    out = []
    for a_sim, t in pool:
        t_sim = sim(t["n_name"], n_title)
        if t_sim >= TITLE_MIN:
            out.append((t_sim, a_sim, t))
    return sorted(out, key=lambda x: (-x[0], -x[1]))


def decide(f, tracks, by_artist):
    """-> (action, library track or None, note)."""
    cands = candidates(f, tracks, by_artist)
    if not cands:
        return "IMPORT", None, ""
    exact = [c for c in cands if dur_ok(c[2]["seconds"], f["seconds"])]
    if not exact:
        t = cands[0][2]
        return "REVIEW", t, f"same title but length differs (library {t['seconds']:.0f}s, file {f['seconds']:.0f}s)"
    missing = [c for c in exact if c[2]["is_file"] and not c[2]["location"]]
    present = [c for c in exact if c[2]["is_file"] and c[2]["location"]]
    cloud = [c for c in exact if not c[2]["is_file"]]
    note = f"{len(exact)} library match(es)" if len(exact) > 1 else ""
    if missing:
        return "RELINK", missing[0][2], note + ("; others: %d present, %d cloud" % (len(present), len(cloud)) if len(exact) > 1 else "")
    if present:
        return "IN_LIBRARY", present[0][2], note
    return "CLOUD_ONLY", cloud[0][2], note


def read_plan(path):
    if not path.is_file():
        sys.exit(f"{path} not found: run `plan` first")
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh, delimiter="\t"))


# --------------------------------------------------------------------------- #
def cmd_plan(args):
    files = sorted(p for p in args.dir.rglob("*") if p.is_file() and p.suffix.lower() in AUDIO_EXTS
                   and ".tmp" not in p.parts)
    log.info("%d audio file(s) in %s", len(files), args.dir)
    tracks = read_library()
    by_artist = build_index(tracks)
    rows, counts = [], defaultdict(int)
    for p in files:
        info = ffprobe_info(p)
        if not info or not info["codec"].startswith("pcm_"):
            log.warning("Skipping (not readable as AIFF): %s", p)
            continue
        f = {**info, "title": info["title"] or p.stem}
        action, t, note = decide(f, tracks, by_artist)
        counts[action] += 1
        rows.append({"action": action, "file": str(p), "artist": f["artist"], "title": f["title"],
                     "album": f["album"], "seconds": f"{f['seconds']:.1f}",
                     "lib_pid": t["pid"] if t else "", "lib_artist": t["artist"] if t else "",
                     "lib_name": t["name"] if t else "", "lib_kind": t["kind"] if t else "",
                     "lib_location": t["location"] if t else "", "lib_date_added": t["date_added"] if t else "",
                     "note": note})
    out = args.dir / PLAN_NAME
    with out.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, delimiter="\t", lineterminator="\n")
        w.writerow(PLAN_COLS)
        for r in rows:
            w.writerow([r[c] for c in PLAN_COLS])
    log.info("PLAN: %s  (%s)", ", ".join(f"{k}={v}" for k, v in sorted(counts.items())), out)
    for action in ("RELINK", "REVIEW", "CLOUD_ONLY"):
        for r in rows:
            if r["action"] == action:
                log.info("   %-10s %s - %s   <->  %s - %s  %s", action, r["artist"], r["title"], r["lib_artist"],
                         r["lib_name"], r["note"])
    return 0


def run_import(path, timeout=300):
    """Add one file to the library. Returns (persistent ID, location) or raises."""
    proc = subprocess.Popen(["osascript", "-e", IMPORT_SCRIPT, str(path)], stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True)
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.communicate()
        raise TimeoutError(f"Music.app did not answer within {timeout} s")
    if proc.returncode != 0:
        raise RuntimeError(err.strip()[:200])
    pid, _, loc = out.strip().partition("\t")
    return pid, loc


def cmd_apply(args):
    import underscore_aiff_relink as rel                 # relink(): sets the location and checks Date Added
    plan = read_plan(args.dir / PLAN_NAME)
    relinks = [r for r in plan if r["action"] == "RELINK"]
    imports = [r for r in plan if r["action"] == "IMPORT"]
    log.info("Plan: %d to relink, %d to import (IN_LIBRARY/CLOUD_ONLY/REVIEW are left alone)", len(relinks), len(imports))
    for r in relinks:
        log.info("%s RELINK: %s - %s  ->  library track %s [%s]", "WOULD" if args.dry_run else "", r["artist"],
                 r["title"], r["lib_pid"], r["lib_name"])
    for r in imports:
        log.info("%s IMPORT: %s - %s  (%s)", "WOULD" if args.dry_run else "", r["artist"], r["title"], r["album"])
    if args.dry_run or not (relinks or imports):
        return 0

    backup = None
    amf.ensure_music_quit(args.quit_music)
    backup = amf.backup_library(args.library, args.force)
    amf.run(["open", "-a", "Music"], check=False)          # the backup needs Music closed; the work needs it open
    for _ in range(60):
        probe = amf.run(["osascript", "-e", 'with timeout of 20 seconds\ntell application "Music" to get count of user playlists\nend timeout'], check=False)
        if probe.returncode == 0:
            break
    counts = {"relinked": 0, "date_changed": 0, "relink_failed": 0, "imported": 0, "import_failed": 0}

    if relinks:
        canary, rest = relinks[0], relinks[1:]
        res = rel.relink([(canary["lib_pid"], Path(canary["file"]))]).get(canary["lib_pid"], ("ERR: no result", "", "", ""))
        if res[0] != "OK":
            sys.exit(f"STOPPED after the canary relink ({res[0]}): no other track was touched. Backup: {backup}")
        log.info("Canary relink OK (Date Added unchanged): %s - %s", canary["artist"], canary["title"])
        counts["relinked"] += 1
        if rest:
            results = rel.relink([(r["lib_pid"], Path(r["file"])) for r in rest])
            for r in rest:
                res = results.get(r["lib_pid"], ("ERR: no result", "", "", ""))
                if res[0] == "OK":
                    counts["relinked"] += 1
                    log.info("RELINKED: %s - %s", r["artist"], r["title"])
                elif res[0] == "DATE CHANGED":
                    counts["date_changed"] += 1
                    log.error("DATE CHANGED: %s - %s (%s -> %s)", r["artist"], r["title"], res[2], res[3])
                else:
                    counts["relink_failed"] += 1
                    log.warning("RELINK FAILED: %s - %s: %s", r["artist"], r["title"], res[0])

    done = set()
    for n, r in enumerate(imports, 1):
        if r["file"] in done:
            continue
        try:
            pid, loc = run_import(Path(r["file"]))
        except (TimeoutError, RuntimeError) as e:
            counts["import_failed"] += 1
            log.warning("IMPORT FAILED: %s - %s: %s", r["artist"], r["title"], e)
            if isinstance(e, TimeoutError):
                log.error("Music.app stopped answering; stopping the imports here (re-run `plan` and `apply` to continue).")
                break
            continue
        counts["imported"] += 1
        done.add(r["file"])
        if n == 1:
            copied = Path(loc).resolve() != Path(r["file"]).resolve()
            log.info("First import: library location is %s  (%s)", loc,
                     "Music.app COPIED the file into its media folder" if copied else "linked in place, no copy made")
        log.info("IMPORTED: %s - %s -> %s", r["artist"], r["title"], pid)

    log.info("APPLY SUMMARY: %s  backup=%s", ", ".join(f"{k}={v}" for k, v in counts.items()), backup)
    return 1 if (counts["date_changed"] or counts["relink_failed"] or counts["import_failed"]) else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", type=Path, default=DEFAULT_DIR, help="Bandcamp download folder (default %(default)s)")
    ap.add_argument("--log-file", type=Path, default=None, help="log file (default: next to this script)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("plan", help="read the library and decide for every file (read-only)")
    a = sub.add_parser("apply", help="relink and import according to the plan")
    a.add_argument("--dry-run", action="store_true", help="list what would happen; change nothing")
    a.add_argument("--quit-music", action="store_true", help="quit Music.app for the library backup")
    a.add_argument("-f", "--force", action="store_true", help="overwrite an existing backup folder")
    a.add_argument("--library", type=Path, default=amf.LIBRARY_BUNDLE, help="library bundle to back up")
    args = ap.parse_args()

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_file = args.log_file or HERE / f"bandcamp_match_{stamp}.log"
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s",
                        handlers=[logging.StreamHandler(sys.stdout), logging.FileHandler(log_file)])
    log.info("Log file: %s", log_file)
    return {"plan": cmd_plan, "apply": cmd_apply}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
