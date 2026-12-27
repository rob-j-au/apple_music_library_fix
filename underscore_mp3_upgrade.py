#!/usr/bin/env python3
"""Use Deezer's MP3 for "_" playlist tracks that have no FLAC on Deezer, when it beats the file you have.

underscore_aiff_fetch.py only keeps tracks Deezer serves as FLAC (-> AIFF). For the others Deezer
serves an MP3 (320 kbps at best). This script looks at those leftovers (tracks matched on Deezer
but not in manifest.tsv, still non-AIFF in Music.app) and keeps Deezer's MP3 only when it is a
clear improvement:

  * the current file must be lossy and below --keep-above-kbps (default 256). A file at 256 kbps
    or more (e.g. a 320 kbps MP3, or a purchased 256 kbps AAC) cannot be meaningfully improved by
    a Deezer MP3 and is left alone without downloading anything;
  * the MP3 Deezer actually serves must be at least --min-gain times the current bitrate
    (default 1.15), so a 128 kbps fallback never replaces a better file;
  * its length must be within --duration-tolerance seconds (default 30) of the library track.
  * a track Deezer serves as FLAC is NOT handled here (run underscore_aiff_fetch.py for it).

Kept files go to <dir>/mp3_upgrades/<Artist> - <Name>.mp3 with <dir>/mp3_upgrades/manifest.tsv, which
underscore_aiff_relink.py reads (--manifest). Nothing in Music.app is changed by this script.

Usage:
  python3 underscore_mp3_upgrade.py --dry-run     # list the tracks that would be downloaded
  python3 underscore_mp3_upgrade.py               # download, check and keep the clear improvements
  python3 underscore_aiff_relink.py --manifest /Users/$USER/Music/underscore_playlist_aiffs/mp3_upgrades/manifest.tsv
Needs: the Deemix container running (docker compose up -d), docker, ffprobe, local_config.json.
"""

import argparse
import json
import logging
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import deezer_fetch_missing as dfm     # noqa: E402  (Deezer download, parse_duration, safe_name)
import underscore_aiff_fetch as uaf    # noqa: E402  (tsv helpers, folder defaults)

DEFAULT_KEEP_ABOVE_KBPS = 256
DEFAULT_MIN_GAIN = 1.15
MANIFEST_COLS = uaf.MANIFEST_COLS + ["old_kbps", "new_kbps"]

log = logging.getLogger("underscore_mp3_upgrade")


def audio_info(path):
    """(codec, kbps, seconds) of the first audio stream via ffprobe; ("", 0, 0.0) if unreadable."""
    p = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries",
                        "stream=codec_name,bit_rate:format=bit_rate,duration", "-of", "json", str(path)],
                       capture_output=True, text=True)
    try:
        j = json.loads(p.stdout)
        s = j["streams"][0]
        bps = int(s.get("bit_rate") or j["format"].get("bit_rate") or 0)
        return s["codec_name"], round(bps / 1000), float(j["format"].get("duration") or 0)
    except (ValueError, KeyError, IndexError):
        return "", 0, 0.0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", type=Path, default=uaf.DEFAULT_OUT,
                    help="folder with non_aiff_tracks.tsv, deezer_matches.tsv, manifest.tsv (default %(default)s)")
    ap.add_argument("--out", type=Path, default=None, help="output folder (default <dir>/mp3_upgrades)")
    ap.add_argument("--keep-above-kbps", type=int, default=DEFAULT_KEEP_ABOVE_KBPS,
                    help="leave tracks whose current file is at least this many kbps (default %(default)s)")
    ap.add_argument("--min-gain", type=float, default=DEFAULT_MIN_GAIN,
                    help="the Deezer MP3 must be at least this many times the current bitrate (default %(default)s)")
    ap.add_argument("--duration-tolerance", type=float, default=uaf.DEFAULT_DURATION_TOLERANCE_S,
                    help="reject an MP3 whose length differs from the library track by more than this many "
                         "seconds (default %(default)s)")
    ap.add_argument("--dry-run", action="store_true", help="list what would be downloaded; download nothing")
    ap.add_argument("-f", "--force", action="store_true", help="redo tracks whose MP3 already exists")
    ap.add_argument("--log-file", type=Path, default=None,
                    help="log file (default: underscore_mp3_upgrade_<timestamp>.log next to this script)")
    args = ap.parse_args()

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_file = args.log_file or HERE / f"underscore_mp3_upgrade_{stamp}.log"
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s",
                        handlers=[logging.StreamHandler(sys.stdout), logging.FileHandler(log_file)])
    log.info("Log file: %s%s", log_file, "  (DRY RUN)" if args.dry_run else "")

    out = args.out or args.dir / "mp3_upgrades"
    scan = {r["persistent_id"]: r for r in uaf.read_tsv(args.dir / uaf.SCAN_NAME)}
    matches = {r["persistent_id"]: r for r in uaf.read_tsv(args.dir / uaf.MATCHES_NAME)
               if r["status"] == "MATCH" and r.get("deezer_id")}
    aiff_done = {r["persistent_id"] for r in uaf.read_tsv(args.dir / uaf.MANIFEST_NAME)}
    if not scan or not matches:
        sys.exit(f"Missing {args.dir / uaf.SCAN_NAME} or {args.dir / uaf.MATCHES_NAME}: run underscore_aiff_fetch.py first")
    leftovers = [(scan[pid], m) for pid, m in matches.items() if pid in scan and pid not in aiff_done]
    log.info("%d matched track(s) still non-AIFF and without an AIFF in the manifest", len(leftovers))

    # Decide from the current file alone which tracks are worth a download.
    todo = []
    for t, m in leftovers:
        label = uaf.track_label(t)
        loc = Path(t["location"]) if t["location"] else None
        if loc is not None and loc.is_file():
            codec, kbps, _ = audio_info(loc)
            if kbps >= args.keep_above_kbps:
                log.info("KEEP CURRENT  %s: %s %d kbps (>= %d), a Deezer MP3 cannot improve it",
                         label, codec, kbps, args.keep_above_kbps)
                continue
        else:
            codec, kbps = "", 0          # file missing: any good MP3 is an improvement
        log.info("CANDIDATE     %s: now %s %s", label, codec or "no file",
                 f"{kbps} kbps" if kbps else "")
        todo.append((t, m, codec, kbps))
    log.info("%d candidate(s) to download", len(todo))
    if args.dry_run or not todo:
        return 0

    try:
        dfm.login()
    except dfm.LoginError as e:
        sys.exit(f"ABORTED: {e}")
    out.mkdir(parents=True, exist_ok=True)

    manifest_path = out / uaf.MANIFEST_NAME
    manifest = {r["persistent_id"]: r for r in uaf.read_tsv(manifest_path)}
    n_ok = n_keep = n_flac = n_fail = 0
    for i, (t, m, old_codec, old_kbps) in enumerate(todo, 1):
        pid, label = t["persistent_id"], uaf.track_label(t)
        base = dfm.safe_name(label)
        taken = {uaf.fs_key(Path(r["destination"]).name) for p, r in manifest.items() if p != pid}
        dest = out / f"{base}.mp3"
        if uaf.fs_key(dest.name) in taken:
            dest = out / f"{base} [{pid}].mp3"
        if dest.exists() and not args.force:
            log.info("[%d/%d] SKIP (exists, use -f): %s", i, len(todo), dest.name)
            continue

        log.info("[%d/%d] DOWNLOAD %s (deezer %s)", i, len(todo), label, m["deezer_id"])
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

        codec, new_kbps, seconds = audio_info(src)
        want = dfm.parse_duration(t["duration"]) or 0
        if codec == "flac":
            n_flac += 1
            log.info("      FLAC served: Deezer has FLAC for this track, use underscore_aiff_fetch.py; not kept")
        elif codec != "mp3":
            n_fail += 1
            log.info("      FAILED: Deezer served an unexpected codec %r; not kept", codec)
        elif new_kbps < old_kbps * args.min_gain:
            n_keep += 1
            log.info("      KEEP CURRENT: Deezer MP3 is %d kbps, not clearly better than the current %d kbps",
                     new_kbps, old_kbps)
        elif want and abs(seconds - want) > args.duration_tolerance:
            n_fail += 1
            log.info("      REJECTED: MP3 is %.1fs but the library track is %.1fs (more than %g s apart)",
                     seconds, want, args.duration_tolerance)
        else:
            # Move to <name>.mp3.part first and rename last, so a kill never leaves a half-copied .mp3.
            part = dest.with_name(dest.name + ".part")
            shutil.move(str(src), str(part))
            part.replace(dest)
            n_ok += 1
            manifest[pid] = {"persistent_id": pid, "label": label, "destination": str(dest),
                             "deezer_id": m["deezer_id"], "old_kind": t["kind"], "old_location": t["location"],
                             "date_added": t["date_added"], "old_kbps": old_kbps, "new_kbps": new_kbps}
            uaf.write_tsv(manifest_path, MANIFEST_COLS, manifest.values())
            log.info("      OK  MP3 %d kbps (was %s %s kbps), %.1fs: %s", new_kbps, old_codec or "none", old_kbps,
                     seconds, dest)
            continue
        src.unlink(missing_ok=True)     # our own temporary download in deemix_downloads

    log.info("MP3 UPGRADE SUMMARY: candidates=%d kept_new_mp3=%d current_is_as_good=%d deezer_has_flac=%d "
             "failed_or_rejected=%d  manifest=%s (%d row(s))",
             len(todo), n_ok, n_keep, n_flac, n_fail, manifest_path, len(manifest))
    return 1 if n_fail else 0


if __name__ == "__main__":
    sys.exit(main())
