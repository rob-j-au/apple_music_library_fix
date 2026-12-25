#!/usr/bin/env python3
"""Copy matched tracks locally and relink them in Music.app.

Steps (subcommands):

  copy         Parse an apple_music_library_fix log for "MISSING ... (id PID)" /
               "FOUND: <path>" pairs, copy each found file into
               /Users/$USER/Music/matches/ and write manifest.tsv there
               (persistent ID <TAB> label <TAB> source <TAB> destination).
               Source files are never modified or deleted.

  copy-deezer  Copy the tracks downloaded by deezer_fetch_missing.py (rows with
               status MATCH in missing_deezer/deezer_matches.tsv) into the same
               matches folder and MERGE them into manifest.tsv (existing rows
               are kept).

  link         Read manifest.tsv, back up the Music library (same verified
               `ditto` backup as apple_music_library_fix.py), then set each
               track's location in Music.app to the copied file. Only tracks
               that are still missing are relinked, so re-running is safe.

Usage:
  python3 link_matches.py copy --log apple_music_library_fix_20261222_063430.log --dry-run
  python3 link_matches.py copy --log apple_music_library_fix_20261222_063430.log
  python3 link_matches.py copy-deezer --dry-run
  python3 link_matches.py copy-deezer
  python3 link_matches.py link --dry-run
  python3 link_matches.py link --quit-music

Requirements: Full Disk Access (library backup) and Automation access to "Music".
Standard library only.
"""

import argparse
import csv
import logging
import os
import re
import shutil
import sys
import tempfile
from datetime import datetime
from pathlib import Path

# Reuse backup / scan / relink logic from the sibling script.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import apple_music_library_fix as amf  # noqa: E402

MATCHES_DIR = amf.MUSIC_ROOT / "matches"
MANIFEST_NAME = "manifest.tsv"

log = logging.getLogger("link_matches")

MISSING_RE = re.compile(r"MISSING: (?P<label>.*) \(id (?P<pid>[0-9A-F]+)\)\s*$")
# FOUND lines may carry a trailing "  (reason)" note; paths themselves can contain
# parentheses, so only strip a note that follows two spaces.
FOUND_RE = re.compile(r"^\s*FOUND: (?P<path>.+?)(?:  \(.*\))?\s*$")


def parse_log(log_path):
    """Return [(pid, label, Path)] for every MISSING line followed by FOUND."""
    pairs, current = [], None
    for line in log_path.read_text(encoding="utf-8").splitlines():
        msg = line.split(" ", 2)[2] if line[:4].isdigit() and line.count(" ") >= 2 else line
        m = MISSING_RE.search(msg)
        if m:
            current = (m["pid"], m["label"])
            continue
        f = FOUND_RE.match(msg)
        if f and current and "NOT FOUND" not in msg:
            pairs.append((current[0], current[1], Path(f["path"])))
            current = None
    return pairs


def unique_dest(dest_dir, src, pid, taken):
    """Keep the original filename; on a clash with a different file, append the PID."""
    dest = dest_dir / src.name
    if dest.name in taken:
        dest = dest_dir / f"{src.stem} [{pid}]{src.suffix}"
    taken.add(dest.name)
    return dest


def cmd_copy(args):
    pairs = parse_log(args.log)
    if not pairs:
        sys.exit(f"No MISSING/FOUND pairs found in {args.log}")
    log.info("Parsed %d matched track(s) from %s", len(pairs), args.log)

    dest_dir = args.dest
    if not args.dry_run:
        dest_dir.mkdir(parents=True, exist_ok=True)

    rows, taken = [], set()
    n_copied = n_skipped = n_failed = 0
    for pid, label, src in pairs:
        dest = unique_dest(dest_dir, src, pid, taken)
        if not src.is_file():
            n_failed += 1
            log.info("SOURCE MISSING: %s (%s) - is the share mounted?", src, label)
            continue
        if dest.exists() and not args.force:
            if dest.stat().st_size == src.stat().st_size:
                n_skipped += 1
                log.info("EXISTS (same size, skipped): %s", dest)
                rows.append((pid, label, str(src), str(dest)))
            else:
                n_failed += 1
                log.info("EXISTS (different size, not overwritten; use -f): %s", dest)
            continue
        if args.dry_run:
            log.info("WOULD COPY: %s -> %s", src, dest)
            n_copied += 1
            rows.append((pid, label, str(src), str(dest)))
            continue
        try:
            shutil.copy2(src, dest)
            if dest.stat().st_size != src.stat().st_size:
                raise OSError("size mismatch after copy")
        except OSError as e:
            n_failed += 1
            log.info("COPY FAILED: %s -> %s : %s", src, dest, e)
            continue
        n_copied += 1
        log.info("COPIED: %s -> %s", src, dest)
        rows.append((pid, label, str(src), str(dest)))

    manifest = dest_dir / MANIFEST_NAME
    if args.dry_run:
        log.info("Dry run: would write %s with %d row(s)", manifest, len(rows))
    else:
        with manifest.open("w", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh, delimiter="\t", lineterminator="\n")
            w.writerow(["persistent_id", "label", "source", "destination"])
            w.writerows(rows)
        log.info("Wrote manifest %s (%d row(s))", manifest, len(rows))

    log.info("COPY SUMMARY: matched=%d copied=%d skipped_existing=%d failed=%d%s",
             len(pairs), n_copied, n_skipped, n_failed, "  (DRY RUN)" if args.dry_run else "")
    return 1 if n_failed else 0


DEEZER_DIR = Path(__file__).resolve().parent / "missing_deezer"


def deezer_base_name(artist, name):
    """Same naming as deezer_fetch_missing.py: safe_name('<artist> - <name>')."""
    base = f"{artist} - {name}" if artist else name
    return re.sub(r'[/:\\?*"<>|]+', "_", base).strip() or "untitled"


def cmd_copy_deezer(args):
    tsv = args.tsv
    if not tsv.is_file():
        sys.exit(f"Deezer matches file not found: {tsv}")
    with tsv.open(encoding="utf-8", newline="") as fh:
        matches = [r for r in csv.DictReader(fh, delimiter="\t") if r["status"] == "MATCH"]
    log.info("%d Deezer MATCH row(s) in %s", len(matches), tsv)

    dest_dir = args.dest
    if not args.dry_run:
        dest_dir.mkdir(parents=True, exist_ok=True)
    manifest = dest_dir / MANIFEST_NAME

    # Keep existing manifest rows; Deezer rows are only added for persistent IDs
    # not already in the manifest (the first source for a track wins).
    rows = {}
    if manifest.is_file():
        with manifest.open(encoding="utf-8", newline="") as fh:
            for r in csv.DictReader(fh, delimiter="\t"):
                rows[r["persistent_id"]] = (r["persistent_id"], r["label"], r["source"], r["destination"])

    n_copied = n_skipped = n_failed = n_pending = 0
    for r in matches:
        pid, label = r["persistent_id"], deezer_base_name(r["artist"], r["name"])
        src = next((args.deezer_dir / f"{label}{ext}" for ext in (".aiff", ".mp3")
                    if (args.deezer_dir / f"{label}{ext}").is_file()), None)
        if src is None:
            n_pending += 1
            log.info("NOT DOWNLOADED YET: %s (id %s)", label, pid)
            continue
        dest = dest_dir / src.name
        if dest.exists() and not args.force:
            if dest.stat().st_size == src.stat().st_size:
                n_skipped += 1
                log.info("EXISTS (same size, skipped): %s", dest)
                rows.setdefault(pid, (pid, label, str(src), str(dest)))
            else:
                n_failed += 1
                log.info("EXISTS (different size, not overwritten; use -f): %s", dest)
            continue
        if args.dry_run:
            n_copied += 1
            log.info("WOULD COPY: %s -> %s", src, dest)
            rows.setdefault(pid, (pid, label, str(src), str(dest)))
            continue
        try:
            shutil.copy2(src, dest)
            if dest.stat().st_size != src.stat().st_size:
                raise OSError("size mismatch after copy")
        except OSError as e:
            n_failed += 1
            log.info("COPY FAILED: %s -> %s : %s", src, dest, e)
            continue
        n_copied += 1
        log.info("COPIED: %s -> %s", src, dest)
        rows.setdefault(pid, (pid, label, str(src), str(dest)))

    if args.dry_run:
        log.info("Dry run: would write %s with %d row(s)", manifest, len(rows))
    else:
        with manifest.open("w", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh, delimiter="\t", lineterminator="\n")
            w.writerow(["persistent_id", "label", "source", "destination"])
            w.writerows(rows.values())
        log.info("Wrote manifest %s (%d row(s))", manifest, len(rows))
    log.info("COPY-DEEZER SUMMARY: matched=%d copied=%d skipped_existing=%d not_downloaded=%d failed=%d%s",
             len(matches), n_copied, n_skipped, n_pending, n_failed, "  (DRY RUN)" if args.dry_run else "")
    return 1 if (n_failed or n_pending) else 0


def read_manifest(path):
    if not path.is_file():
        sys.exit(f"Manifest not found: {path} (run the 'copy' step first)")
    with path.open(encoding="utf-8", newline="") as fh:
        return [(r["persistent_id"], r["label"], Path(r["destination"]))
                for r in csv.DictReader(fh, delimiter="\t")]


# AppleScript: current POSIX location per persistent ID.
# argv[1] = file with one persistent ID per line.
# Output: "persistent ID<TAB>POSIX path" ("" when the file is missing/unknown).
LOCATIONS_SCRIPT = r'''
on run argv
	set ids to paragraphs of (read POSIX file (item 1 of argv) as «class utf8»)
	set out to {}
	with timeout of 7200 seconds
		tell application "Music"
			repeat with p in ids
				if (p as text) is not "" then
					set loc to ""
					try
						set t to (first track of library playlist 1 whose persistent ID is (p as text))
						set l to location of t
						if l is not missing value then set loc to POSIX path of l
					end try
					set end of out to (p as text) & tab & loc
				end if
			end repeat
		end tell
	end timeout
	set AppleScript's text item delimiters to linefeed
	return out as text
end run
'''


def current_locations(pids):
    """{persistent ID: POSIX path or ''} as currently set in Music.app."""
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as tf:
        tf.write("\n".join(pids) + "\n")
        listfile = tf.name
    try:
        res = amf.run(["osascript", "-e", LOCATIONS_SCRIPT, listfile], check=False)
    finally:
        os.unlink(listfile)
    if res.returncode != 0:
        sys.exit("osascript location query failed:\n" + res.stderr.strip())
    out = {}
    for line in res.stdout.split("\n"):
        if "\t" in line:
            pid, loc = line.rstrip("\r").split("\t", 1)
            out[pid] = loc
    return out


def cmd_link(args):
    rows = read_manifest(args.manifest)
    log.info("Manifest %s: %d track(s)", args.manifest, len(rows))

    # Back up before touching Music.app (Music must be closed for a consistent copy).
    if args.dry_run:
        log.info("Dry run: skipping backup")
    elif args.skip_backup:
        log.warning("Backup skipped by --skip-backup")
    else:
        amf.ensure_music_quit(args.quit_music)
        amf.backup_library(args.library, args.force)

    # Default: only relink tracks Music.app still reports as missing (safe to re-run).
    # --relocate: also repoint tracks that are linked to a different file than the manifest's.
    still_missing = {t["pid"] for t in amf.scan_missing()}
    locations = current_locations([pid for pid, _l, _d in rows]) if args.relocate else {}
    todo = []
    for pid, label, dest in rows:
        if not dest.is_file():
            log.info("FILE MISSING, skipped: %s -> %s", label, dest)
        elif pid in still_missing:
            todo.append((pid, label, dest))
        elif args.relocate and locations.get(pid, "") not in ("", str(dest)):
            log.info("RELOCATE: %s currently -> %s", label, locations[pid])
            todo.append((pid, label, dest))
        else:
            log.info("ALREADY LINKED, skipped: %s (id %s)", label, pid)

    if args.dry_run:
        for pid, label, dest in todo:
            log.info("WOULD RELINK: %s (id %s) -> %s", label, pid, dest)
        log.info("LINK SUMMARY: manifest=%d would_relink=%d  (DRY RUN)", len(rows), len(todo))
        return 0

    n_ok = n_fail = 0
    if todo:
        log.info("Relinking %d track(s) in Music.app ...", len(todo))
        results = amf.relink([(pid, dest) for pid, _l, dest in todo])
        for pid, label, dest in todo:
            err = results.get(pid, "no result returned")
            if err is None:
                n_ok += 1
                log.info("RELINKED: %s -> %s", label, dest)
            else:
                n_fail += 1
                log.info("RELINK FAILED: %s -> %s : %s", label, dest, err)
    log.info("LINK SUMMARY: manifest=%d attempted=%d relinked=%d relink_failed=%d",
             len(rows), len(todo), n_ok, n_fail)
    return 1 if n_fail else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--log-file", type=Path, default=None,
                    help="log file (default: link_matches_<timestamp>.log next to this script)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("copy", help="copy FOUND files from a log into the matches folder")
    c.add_argument("--log", type=Path, required=True, help="apple_music_library_fix_*.log to read")
    c.add_argument("--dest", type=Path, default=MATCHES_DIR, help="destination (default %(default)s)")
    c.add_argument("--dry-run", action="store_true", help="show what would be copied")
    c.add_argument("-f", "--force", action="store_true", help="overwrite existing destination files")

    d = sub.add_parser("copy-deezer", help="copy deezer_fetch_missing.py downloads into the matches folder")
    d.add_argument("--tsv", type=Path, default=DEEZER_DIR / "deezer_matches.tsv",
                   help="deezer_matches.tsv (default %(default)s)")
    d.add_argument("--deezer-dir", type=Path, default=DEEZER_DIR,
                   help="folder with the downloaded files (default %(default)s)")
    d.add_argument("--dest", type=Path, default=MATCHES_DIR, help="destination (default %(default)s)")
    d.add_argument("--dry-run", action="store_true", help="show what would be copied")
    d.add_argument("-f", "--force", action="store_true", help="overwrite existing destination files")

    lk = sub.add_parser("link", help="relink tracks in Music.app to the copied files")
    lk.add_argument("--manifest", type=Path, default=MATCHES_DIR / MANIFEST_NAME,
                    help="manifest written by 'copy' (default %(default)s)")
    lk.add_argument("--relocate", action="store_true",
                    help="also repoint tracks already linked to a different file than the manifest's")
    lk.add_argument("--dry-run", action="store_true", help="no backup, no changes to Music.app")
    lk.add_argument("-f", "--force", action="store_true", help="overwrite an existing backup folder")
    lk.add_argument("--skip-backup", action="store_true", help="do NOT back up the library")
    lk.add_argument("--quit-music", action="store_true", help="quit Music.app before backing up")
    lk.add_argument("--library", type=Path, default=amf.LIBRARY_BUNDLE, help="library bundle to back up")
    args = ap.parse_args()

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_file = args.log_file or Path(__file__).resolve().parent / f"link_matches_{stamp}.log"
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s",
                        handlers=[logging.StreamHandler(sys.stdout), logging.FileHandler(log_file)])
    log.info("Log file: %s%s", log_file, "  (DRY RUN)" if args.dry_run else "")

    if args.cmd == "copy":
        return cmd_copy(args)
    if args.cmd == "copy-deezer":
        return cmd_copy_deezer(args)
    return cmd_link(args)


if __name__ == "__main__":
    sys.exit(main())
