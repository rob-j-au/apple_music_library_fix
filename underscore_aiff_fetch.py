#!/usr/bin/env python3
"""Find AIFF versions on Deezer for the non-AIFF tracks of the "_" playlists.

Steps:
  1. Ask Music.app (AppleScript) which tracks are in a playlist whose name starts with
     "_" (default prefix), and which of those library tracks are NOT AIFF files.
     Result: <out>/non_aiff_tracks.tsv (read-only scan, nothing in Music.app changes).
  2. Search each track on Deezer through the running Deemix container (the same matcher
     as deezer_fetch_missing.py: artist + title + duration). Result:
     <out>/deezer_matches.tsv (MATCH / NO MATCH + reason). Tracks already listed there are
     not searched again, so an interrupted run resumes.
  3. Download every MATCH as FLAC and convert it losslessly to AIFF
     (<out>/<Artist> - <Name>.aiff). Every FLAC is checked with ffprobe and every AIFF is
     proved bit-exact against its FLAC (same decoded-audio md5), and its length is compared
     with the library track. Deezer serves FLAC only for some tracks; when it serves an MP3
     instead, the track is NOT kept (you asked for AIFF only) and is reported as NO FLAC.
  4. Write <out>/manifest.tsv (persistent ID -> AIFF file) for underscore_aiff_relink.py.

Music.app files are never modified, moved or deleted by this script.

Usage:
  python3 underscore_aiff_fetch.py --scan-only          # step 1 only
  python3 underscore_aiff_fetch.py --dry-run            # steps 1-2: scan + search, no download
  python3 underscore_aiff_fetch.py --dry-run --limit 20 # try it on the first 20 tracks
  python3 underscore_aiff_fetch.py                      # everything
  python3 underscore_aiff_fetch.py -f                   # redo tracks whose AIFF already exists
  python3 underscore_aiff_fetch.py --no-music           # reuse the saved non_aiff_tracks.tsv: Music.app is
                                                        # never contacted or opened (needs an earlier scan)
Needs: Music.app Automation permission (not with --no-music), the Deemix container running (docker compose up -d),
docker, ffmpeg/ffprobe and local_config.json (see local_config.example.json).
"""

import argparse
import csv
import logging
import subprocess
import sys
import time
import unicodedata
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import apple_music_library_fix as amf  # noqa: E402  (MUSIC_ROOT, run)
import deezer_fetch_missing as dfm     # noqa: E402  (Deezer search / download / FLAC -> AIFF)

DEFAULT_OUT = amf.MUSIC_ROOT / "underscore_playlist_aiffs"
DEFAULT_PREFIX = "_"
DEFAULT_MAX_MINUTES = 20     # Deezer has songs, not mixes: longer tracks are not searched
DEFAULT_DURATION_TOLERANCE_S = 30   # allowed length difference between the AIFF and the library track

SCAN_NAME = "non_aiff_tracks.tsv"
MATCHES_NAME = "deezer_matches.tsv"
MANIFEST_NAME = "manifest.tsv"
SCAN_COLS = ["persistent_id", "artist", "name", "album", "duration", "kind", "location",
             "date_added", "playlists"]
MATCH_COLS = ["persistent_id", "artist", "name", "album", "duration", "status", "deezer_id",
              "deezer_artist", "deezer_title", "deezer_album", "deezer_duration", "reason"]
MANIFEST_COLS = ["persistent_id", "label", "destination", "deezer_id", "old_kind", "old_location",
                 "date_added"]

log = logging.getLogger("underscore_aiff_fetch")

# AppleScript: "persistent ID<TAB>playlist name" for every track of every user playlist whose
# name starts with argv[1]. Folder and smart playlists are user playlists too; a track that is
# in several playlists appears once per playlist.
# MATCHOP is replaced by "starts with" or "contains" (see --contains).
PLAYLISTS_SCRIPT = r'''
on run argv
	set prefix to item 1 of argv
	set out to {}
	with timeout of 7200 seconds
		tell application "Music"
			set pls to every user playlist whose name MATCHOP prefix
			repeat with p in pls
				set pn to name of p
				set ids to {}
				try
					set ids to persistent ID of every track of p
				end try
				repeat with i in ids
					set end of out to (i as text) & tab & pn
				end repeat
			end repeat
		end tell
	end timeout
	set AppleScript's text item delimiters to linefeed
	return out as text
end run
'''

# AppleScript: every file track of the library that is not an AIFF file, tab separated:
# persistent ID, name, artist, album, duration, kind, POSIX location ("" if missing), date added.
# Property lists are fetched in bulk (one Apple event each), as in apple_music_library_fix.py.
LIBRARY_SCRIPT = r'''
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
		set kinds to kind of every file track of lib
		set locs to location of every file track of lib
		set dts to date added of every file track of lib
		set out to {}
		repeat with i from 1 to (count of pids)
			set k to my safeText(item i of kinds)
			if k does not contain "AIFF" then
				set loc to ""
				try
					set l to item i of locs
					if l is not missing value then set loc to POSIX path of l
				end try
				set end of out to (my safeText(item i of pids)) & tab & (my safeText(item i of nms)) & tab & (my safeText(item i of arts)) & tab & (my safeText(item i of albs)) & tab & (my safeText(item i of durs)) & tab & k & tab & loc & tab & (my safeText(item i of dts))
			end if
		end repeat
	end tell
end timeout
set AppleScript's text item delimiters to linefeed
return out as text
'''


def mmss(seconds):
    """Seconds -> 'M:SS' (minutes may exceed 59), the duration format dfm.best_match expects."""
    s = int(round(seconds))
    return f"{s // 60}:{s % 60:02d}"


def scan(prefix, contains=False):
    """Return [track dict] for non-AIFF library tracks that are in a playlist whose name
    starts with (or, if contains, contains) prefix."""
    op = "contains" if contains else "starts with"
    log.info("Asking Music.app for the tracks of playlists whose name %s %r ...", op, prefix)
    res = amf.run(["osascript", "-e", PLAYLISTS_SCRIPT.replace("MATCHOP", op), prefix], check=False)
    if res.returncode != 0:
        sys.exit("osascript playlist query failed (grant Automation access to Music?):\n" + res.stderr.strip())
    playlists = {}                              # persistent ID -> [playlist names]
    for line in res.stdout.split("\n"):
        if "\t" in line:
            pid, name = line.rstrip("\r").split("\t", 1)
            names = playlists.setdefault(pid, [])
            if name not in names:
                names.append(name)
    log.info("%d distinct track(s) in playlists starting with %r", len(playlists), prefix)

    log.info("Asking Music.app for the non-AIFF file tracks of the library (can take a while) ...")
    res = amf.run(["osascript", "-e", LIBRARY_SCRIPT], check=False)
    if res.returncode != 0:
        sys.exit("osascript library query failed:\n" + res.stderr.strip())
    tracks = []
    for line in res.stdout.split("\n"):
        if not line.strip():
            continue
        parts = line.rstrip("\r").split("\t")
        if len(parts) != 8:
            log.warning("Skipping malformed scan line: %r", line)
            continue
        pid, name, artist, album, dur, kind, loc, date_added = parts
        if pid not in playlists:
            continue
        try:
            seconds = float(dur.replace(",", "."))
        except ValueError:
            seconds = 0.0
        tracks.append({"persistent_id": pid, "artist": artist, "name": name, "album": album,
                       "duration": mmss(seconds), "seconds": seconds, "kind": kind,
                       "location": loc, "date_added": date_added,
                       "playlists": " | ".join(playlists[pid])})
    return tracks


def read_tsv(path):
    if not path.is_file():
        return []
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh, delimiter="\t"))


def parse_mmss(s):
    """'M:SS' (or 'H:MM:SS') -> seconds; 0.0 if it cannot be read."""
    try:
        parts = [int(x) for x in (s or "").split(":")]
    except ValueError:
        return 0.0
    sec = 0
    for p in parts:
        sec = sec * 60 + p
    return float(sec)


def load_saved_scan(path):
    """Tracks from an earlier scan (non_aiff_tracks.tsv), without touching Music.app.

    The saved file has no 'seconds' column: it is rebuilt from the 'M:SS' duration, which is rounded to the
    second (the same value the matcher compares)."""
    rows = read_tsv(path)
    for r in rows:
        r["seconds"] = parse_mmss(r.get("duration"))
    return rows


def write_tsv(path, cols, rows):
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, delimiter="\t", lineterminator="\n")
        w.writerow(cols)
        for r in rows:
            w.writerow([r.get(c, "") for c in cols])


def fs_key(name):
    """File name as the (case-insensitive, normalisation-insensitive) macOS filesystem sees it."""
    return unicodedata.normalize("NFC", name).casefold()


def track_label(t):
    return f"{t['artist']} - {t['name']}" if t["artist"] else t["name"]


def search_phase(tracks, out, args):
    """Search Deezer for tracks not already in deezer_matches.tsv. Returns {pid: match row}."""
    matches_tsv = out / MATCHES_NAME
    done = {} if args.research else {r["persistent_id"]: r for r in read_tsv(matches_tsv)}
    todo = [t for t in tracks if t["persistent_id"] not in done]
    log.info("Deezer search: %d track(s) to search, %d already in %s", len(todo), len(done), matches_tsv.name)

    new_file = args.research or not matches_tsv.is_file()
    with matches_tsv.open("w" if new_file else "a", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, delimiter="\t", lineterminator="\n")
        if new_file:
            w.writerow(MATCH_COLS)
        for i, t in enumerate(todo, 1):
            d, reason = dfm.best_match(t)
            if d:
                row = {"persistent_id": t["persistent_id"], "artist": t["artist"], "name": t["name"],
                       "album": t["album"], "duration": t["duration"], "status": "MATCH",
                       "deezer_id": d["id"], "deezer_artist": d["artist"]["name"],
                       "deezer_title": d["title"], "deezer_album": d["album"]["title"],
                       "deezer_duration": d["duration"], "reason": ""}
                log.info("[%d/%d] MATCH    %s  ->  %s - %s [%s] %s", i, len(todo), track_label(t),
                         d["artist"]["name"], d["title"], d["album"]["title"], d["link"])
            else:
                row = {"persistent_id": t["persistent_id"], "artist": t["artist"], "name": t["name"],
                       "album": t["album"], "duration": t["duration"], "status": "NO MATCH", "reason": reason}
                log.info("[%d/%d] NO MATCH %s  (%s)", i, len(todo), track_label(t), reason)
            w.writerow([row.get(c, "") for c in MATCH_COLS])
            fh.flush()
            done[t["persistent_id"]] = row
            time.sleep(0.2)   # be gentle with the API
    n_match = sum(1 for t in tracks if done.get(t["persistent_id"], {}).get("status") == "MATCH")
    log.info("SEARCH SUMMARY: tracks=%d matched=%d not_on_deezer=%d  (list: %s)",
             len(tracks), n_match, len(tracks) - n_match, matches_tsv)
    return done


def download_phase(tracks, matches, out, args):
    """Download each MATCH as FLAC -> AIFF and keep manifest.tsv up to date. Returns exit code."""
    manifest_path = out / MANIFEST_NAME
    manifest = {r["persistent_id"]: r for r in read_tsv(manifest_path)}
    by_pid = {t["persistent_id"]: t for t in tracks}
    todo = [(by_pid[pid], m) for pid, m in matches.items()
            if pid in by_pid and m.get("status") == "MATCH" and m.get("deezer_id")]
    log.info("Downloading %d matched track(s) into %s", len(todo), out)

    try:
        dfm.login()
    except dfm.LoginError as e:
        sys.exit(f"ABORTED: {e}")

    n_ok = n_skip = n_fail = n_noflac = 0
    for i, (t, m) in enumerate(todo, 1):
        pid = t["persistent_id"]
        base = dfm.safe_name(track_label(t))
        # Two library tracks can share "<artist> - <name>": the second gets its persistent ID appended.
        # Compare case-insensitively and Unicode-normalised: APFS treats "Back to School.aiff" and
        # "Back To School.aiff" as the same file.
        taken = {fs_key(Path(r["destination"]).name) for p, r in manifest.items() if p != pid}
        dest = out / f"{base}.aiff"
        if fs_key(dest.name) in taken:
            dest = out / f"{base} [{pid}].aiff"
        row = {"persistent_id": pid, "label": track_label(t), "destination": str(dest),
               "deezer_id": m["deezer_id"], "old_kind": t["kind"], "old_location": t["location"],
               "date_added": t["date_added"]}

        if dest.exists() and not args.force:
            n_skip += 1
            manifest.setdefault(pid, row)
            log.info("[%d/%d] SKIP (exists, use -f): %s", i, len(todo), dest.name)
            continue

        log.info("[%d/%d] DOWNLOAD %s (deezer %s)", i, len(todo), track_label(t), m["deezer_id"])
        try:
            src, err = dfm.download({"id": m["deezer_id"]})
        except dfm.LoginError as e:
            sys.exit(f"ABORTED: {e}. Re-run (finished tracks are skipped).")
        except Exception as e:
            src, err = None, f"{type(e).__name__}: {e}"
        if src is None:
            n_fail += 1
            log.info("      FAILED: %s", err)
            continue
        try:
            codec = dfm.audio_codec(src)
            if not (src.suffix.lower() == ".flac" and codec == "flac"):
                # Deezer fell back to MP3: not wanted here (AIFF only), so drop it.
                n_noflac += 1
                log.info("      NO FLAC: Deezer served %s for this track; not kept", codec or src.suffix)
                src.unlink()
                continue
            # Convert to "<name>.aiff.part" and rename only after every check passed, so a kill
            # (or crash) can never leave a half-written file under the final name: on resume an
            # existing .aiff is treated as finished.
            part = dest.with_name(dest.name + ".part")
            md5 = dfm.to_aiff(src, part)        # raises (and removes part) unless bit-exact
            src.unlink()                         # our own temporary download in deemix_downloads
            want = t["seconds"]
            got = float(dfm.ffprobe_value(part, "format=duration") or 0)
            if want and abs(got - want) > args.duration_tolerance:
                part.unlink(missing_ok=True)
                n_fail += 1
                log.info("      FAILED: AIFF is %.1fs but the library track is %.1fs (more than %g s apart); removed",
                         got, want, args.duration_tolerance)
                continue
            part.replace(dest)
        except (subprocess.CalledProcessError, OSError, ValueError) as e:
            n_fail += 1
            log.info("      FAILED converting %s: %s %s", src, e, getattr(e, "output", "") or "")
            continue
        n_ok += 1
        manifest[pid] = row
        write_tsv(manifest_path, MANIFEST_COLS, manifest.values())   # after every track: safe to interrupt
        log.info("      OK  FLAC -> AIFF (bit-exact, pcm md5 %s, %.1fs): %s", md5, got, dest)

    write_tsv(manifest_path, MANIFEST_COLS, manifest.values())
    log.info("DOWNLOAD SUMMARY: matched=%d aiff=%d skipped_existing=%d no_flac=%d failed=%d  manifest=%s (%d row(s))",
             len(todo), n_ok, n_skip, n_noflac, n_fail, manifest_path, len(manifest))
    return 1 if n_fail else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT, help="output folder (default %(default)s)")
    ap.add_argument("--prefix", default=DEFAULT_PREFIX,
                    help="playlist name prefix to scan (default %(default)r)")
    ap.add_argument("--contains", action="store_true",
                    help="match playlists whose name CONTAINS --prefix instead of starting with it")
    ap.add_argument("--max-minutes", type=float, default=DEFAULT_MAX_MINUTES,
                    help="skip tracks longer than this (mixes/podcasts are never on Deezer; default %(default)s)")
    ap.add_argument("--duration-tolerance", type=float, default=DEFAULT_DURATION_TOLERANCE_S,
                    help="a downloaded AIFF is rejected if its length differs from the library track by more "
                         "than this many seconds (default %(default)s)")
    ap.add_argument("--limit", type=int, default=0, help="only handle the first N tracks (for trying it out)")
    ap.add_argument("--scan-only", action="store_true", help="only write non_aiff_tracks.tsv")
    ap.add_argument("--no-music", action="store_true",
                    help="do not contact Music.app at all: reuse the saved non_aiff_tracks.tsv from an earlier scan "
                         "(the track list may then be slightly out of date; it is never rewritten)")
    ap.add_argument("--dry-run", action="store_true", help="scan and search; download nothing")
    ap.add_argument("--research", action="store_true", help="search again even for tracks already in deezer_matches.tsv")
    ap.add_argument("-f", "--force", action="store_true", help="redo tracks whose AIFF already exists")
    ap.add_argument("--log-file", type=Path, default=None,
                    help="log file (default: underscore_aiff_fetch_<timestamp>.log next to this script)")
    args = ap.parse_args()

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_file = args.log_file or HERE / f"underscore_aiff_fetch_{stamp}.log"
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s",
                        handlers=[logging.StreamHandler(sys.stdout), logging.FileHandler(log_file)])
    log.info("Log file: %s%s", log_file, "  (DRY RUN)" if args.dry_run else "")

    out = args.out
    out.mkdir(parents=True, exist_ok=True)

    # 1. Scan Music.app (or, with --no-music, reuse the saved scan and never touch Music.app).
    if args.no_music:
        if args.scan_only:
            sys.exit("--no-music and --scan-only contradict each other: a scan needs Music.app")
        saved = out / SCAN_NAME
        if not saved.is_file():
            sys.exit(f"--no-music needs an earlier scan, but {saved} does not exist. Run once without --no-music.")
        tracks = load_saved_scan(saved)
        log.info("--no-music: using the saved scan %s (%d track(s)); Music.app is not contacted", saved, len(tracks))
    else:
        tracks = scan(args.prefix, args.contains)
        write_tsv(out / SCAN_NAME, SCAN_COLS, tracks)
    kinds = {}
    for t in tracks:
        kinds[t["kind"]] = kinds.get(t["kind"], 0) + 1
    log.info("%d non-AIFF track(s) in %r playlists (list: %s)", len(tracks), args.prefix, out / SCAN_NAME)
    for k, n in sorted(kinds.items(), key=lambda kv: -kv[1]):
        log.info("   %5d  %s", n, k)
    if args.scan_only or not tracks:
        return 0

    # Mixes/podcasts cannot be on Deezer; do not waste searches on them.
    limit_s = args.max_minutes * 60
    candidates = [t for t in tracks if not (t["seconds"] and t["seconds"] > limit_s)]
    if len(candidates) != len(tracks):
        log.info("Skipping %d track(s) longer than %g min", len(tracks) - len(candidates), args.max_minutes)
    if args.limit:
        candidates = candidates[: args.limit]
        log.info("--limit: only the first %d track(s)", len(candidates))

    # 2. Search Deezer.
    try:
        dfm.api("search?term=test&type=track&nb=1", timeout=10)
    except Exception as e:
        compose_dir = dfm.local_config().get("deemix_compose_dir", "<your deemix compose folder>")
        sys.exit(f"Deemix API not reachable at {dfm.BASE} ({e}). Start it: cd {compose_dir} && docker compose up -d")
    matches = search_phase(candidates, out, args)
    if args.dry_run:
        return 0

    # 3. Download + convert.
    return download_phase(candidates, matches, out, args)


if __name__ == "__main__":
    sys.exit(main())
