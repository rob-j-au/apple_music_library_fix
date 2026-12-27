#!/usr/bin/env python3
"""List the tracks of playlists starting with a prefix (default "_") whose file Music.app cannot find.

Read-only: nothing in Music.app changes. Writes a TSV with the columns that
deezer_fetch_missing.py reads (persistent_id, artist, name, album, duration as M:SS) plus the
date added and the playlists each track is in:

  python3 playlist_missing_scan.py                         # -> playlist_missing_<date>.tsv
  python3 playlist_missing_scan.py --prefix "_" --out x.tsv
  python3 playlist_missing_scan.py --contains --prefix Stables

Then, for example:
  python3 deezer_fetch_missing.py --tsv playlist_missing_<date>.tsv --out /Users/<you>/Music/playlist_missing_deezer
"""

import argparse
import csv
import logging
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import apple_music_library_fix as amf   # noqa: E402  (scan_missing, run)
import underscore_aiff_fetch as uaf     # noqa: E402  (PLAYLISTS_SCRIPT, mmss)

COLS = ["persistent_id", "artist", "name", "album", "duration", "playlists"]

log = logging.getLogger("playlist_missing_scan")


def playlist_membership(prefix, contains):
    """{persistent ID: [playlist names]} for every playlist whose name starts with/contains prefix."""
    op = "contains" if contains else "starts with"
    log.info("Asking Music.app for the tracks of playlists whose name %s %r ...", op, prefix)
    res = amf.run(["osascript", "-e", uaf.PLAYLISTS_SCRIPT.replace("MATCHOP", op), prefix], check=False)
    if res.returncode != 0:
        sys.exit("osascript playlist query failed (grant Automation access to Music?):\n" + res.stderr.strip())
    members = {}
    for line in res.stdout.split("\n"):
        if "\t" in line:
            pid, name = line.rstrip("\r").split("\t", 1)
            names = members.setdefault(pid, [])
            if name not in names:
                names.append(name)
    log.info("%d distinct track(s) in matching playlists", len(members))
    return members


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--prefix", default="_", help="playlist name prefix (default %(default)r)")
    ap.add_argument("--contains", action="store_true", help="match playlists whose name contains --prefix")
    ap.add_argument("--out", type=Path, default=None,
                    help="output TSV (default: playlist_missing_<date>.tsv next to this script)")
    ap.add_argument("--log-file", type=Path, default=None, help="log file (default: next to this script)")
    args = ap.parse_args()

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_file = args.log_file or HERE / f"playlist_missing_scan_{stamp}.log"
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s",
                        handlers=[logging.StreamHandler(sys.stdout), logging.FileHandler(log_file)])
    out = args.out or HERE / f"playlist_missing_{datetime.now().strftime('%Y%m%d')}.tsv"

    members = playlist_membership(args.prefix, args.contains)
    missing = amf.scan_missing()
    log.info("%d track(s) in the whole library have a missing file", len(missing))

    rows = []
    for t in missing:
        if t["pid"] not in members:
            continue
        rows.append({"persistent_id": t["pid"], "artist": t["artist"], "name": t["name"], "album": t["album"],
                     "duration": uaf.mmss(t["duration"]) if t["duration"] else "",
                     "playlists": " | ".join(members[t["pid"]])})
        log.info("MISSING: %s - %s  [%s]  (%s)", t["artist"] or "(no artist)", t["name"],
                 rows[-1]["duration"], rows[-1]["playlists"])

    with out.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, delimiter="\t", lineterminator="\n")
        w.writerow(COLS)
        for r in rows:
            w.writerow([r[c] for c in COLS])
    log.info("SCAN SUMMARY: playlist_tracks=%d missing_in_playlists=%d  (list: %s)", len(members), len(rows), out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
