#!/usr/bin/env python3
"""Find missing Music.app tracks on Deezer and download them as AIFF.

Input:  missing_tracks_<date>.tsv (columns persistent_id, artist, name, album, duration, ...).
Search: the running Deemix container's HTTP API (http://localhost:6595/api/search),
        using Deezer field filters (artist:"" track:"") and a duration check.
Download: the same container (POST /api/addToQueue, bitrate 9 = FLAC with the
        container's own fallback to 320/128 kbps MP3). The container is already
        logged in to Deezer; the script re-uses the ARL stored in the container
        (/config/login.json) for its API session and never prints it.
Output: <out>/deezer_matches.tsv  - every track with MATCH / NO MATCH + reason
        <out>/<Artist> - <Name>.aiff   - FLAC converted losslessly to AIFF
        <out>/<Artist> - <Name>.mp3    - only when Deezer has no FLAC (best MP3 kept as is)
Files are named after the *library* track (not Deezer's title) so that
apple_music_library_fix.py can match them to the missing tracks by name.

Deezer never serves AIFF: FLAC is its lossless format, so FLAC is downloaded and
converted to AIFF. Converting an MP3 to AIFF would only add size, not quality, so an MP3
(served only when Deezer has no FLAC) is kept as an MP3. Every FLAC is checked with
ffprobe (codec really is "flac") and every AIFF is checked against its FLAC: the decoded
PCM audio of both must have the same md5, i.e. the conversion is bit-exact.
There is no time limit: a download is awaited until the container reports a final status.

Usage:
  python3 deezer_fetch_missing.py --dry-run     # search + list matches only
  python3 deezer_fetch_missing.py               # search, then download + convert
  python3 deezer_fetch_missing.py -f            # redo tracks whose output file exists
  python3 deezer_fetch_missing.py --from-matches missing_deezer/deezer_matches_20261222.tsv --verify
        # re-check existing outputs without searching: re-download each MATCH row's track,
        # require real FLAC, compare the fresh FLAC's audio with the existing AIFF and
        # replace the AIFF if it differs (--from-matches may be repeated)
Needs: Deemix container running (docker compose up -d in your Deemix compose folder),
docker CLI, ffmpeg/ffprobe, and a local_config.json (git-ignored; copy
local_config.example.json) holding the machine-specific paths.
"""

import argparse
import csv
import difflib
import http.cookiejar
import json
import logging
import re
import subprocess
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_TSV = HERE / "missing_tracks_20261222.tsv"
DEFAULT_OUT = HERE / "missing_deezer"
BASE = "http://localhost:6595/api"
CONTAINER = "Deemix"
# Container path /downloads is bind-mounted from a host folder (docker-compose.yml); that
# host folder is read from local_config.json ("deemix_downloads_host"), not hardcoded.
DOWNLOADS_CONTAINER = "/downloads"
CONFIG_FILE = HERE / "local_config.json"   # git-ignored; see local_config.example.json
BITRATE_FLAC = 9          # deemix code; the container falls back to 320/128 if no FLAC

DURATION_TOLERANCE_S = 6
TITLE_CUTOFF = 0.85
AUDIO_EXTS = {".flac", ".mp3"}

log = logging.getLogger("deezer_fetch_missing")


def local_config():
    """Machine-specific settings (home paths) from the git-ignored local_config.json."""
    try:
        return json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        sys.exit(f"Missing {CONFIG_FILE}. Copy local_config.example.json to local_config.json "
                 "and fill in your own paths.")


# One cookie jar: the container ties its Deezer login to the HTTP session.
OPENER = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))


class LoginError(RuntimeError):
    """The container is not (or no longer) logged in to Deezer."""


# --------------------------------------------------------------------------- #
# Container API
# --------------------------------------------------------------------------- #
def api(path, payload=None, timeout=30):
    """GET (or POST JSON when payload is given) BASE/path -> parsed JSON."""
    url = f"{BASE}/{path}"
    if payload is None:
        req = urllib.request.Request(url)
    else:
        req = urllib.request.Request(url, data=json.dumps(payload).encode(),
                                     headers={"Content-Type": "application/json"})
    with OPENER.open(req, timeout=timeout) as r:
        return json.load(r)


def login():
    """Log this API session in with the ARL the container already holds."""
    res = subprocess.run(["docker", "exec", CONTAINER, "cat", "/config/login.json"],
                         capture_output=True, text=True)
    try:
        arl = json.loads(res.stdout)["arl"]
    except (ValueError, KeyError):
        raise LoginError("could not read the ARL from the container (/config/login.json)")
    api("connect")                       # create the session
    r = api("loginArl", {"arl": arl})    # status 1 = ok, 2 = already logged in
    if r.get("status") not in (1, 2):
        raise LoginError("Deezer rejected the ARL stored in the container; log in again in "
                         "the web UI at http://localhost:6595 (the ARL is the 'arl' cookie of deezer.com)")
    user = r.get("user") or {}
    log.info("Logged in to Deezer as %s (lossless: %s)", user.get("name"), user.get("can_stream_lossless"))
    if not user.get("can_stream_lossless"):
        log.warning("This Deezer account cannot stream lossless: FLAC will fall back to MP3")


# --------------------------------------------------------------------------- #
# Matching helpers
# --------------------------------------------------------------------------- #
def norm(s):
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = s.lower().replace("&", " and ")
    return re.sub(r"[\W_]+", " ", s).strip()


def core_title(s):
    """Drop '(Original Mix)', '[feat. x]', ' - Remastered' style suffixes."""
    s = re.sub(r"\s*[\(\[][^\)\]]*(original|mix|edit|feat|remaster|version|ft\.)[^\)\]]*[\)\]]",
               "", s or "", flags=re.I)
    s = re.sub(r"\s+-\s+.*(remaster|version|edit).*$", "", s, flags=re.I)
    s = re.sub(r"\s+(feat|ft)\.?\s+.*$", "", s, flags=re.I)
    return norm(s)


def parse_duration(s):
    m = re.match(r"^(\d+):(\d{2})$", s or "")
    return int(m.group(1)) * 60 + int(m.group(2)) if m else None


def search(term, nb=10):
    url = f"{BASE}/search?" + urllib.parse.urlencode({"term": term, "type": "track", "nb": nb})
    for attempt in range(3):
        try:
            return api(url[len(BASE) + 1:], timeout=20).get("data", []) or []
        except Exception as e:  # network hiccup / rate limit
            log.debug("search failed (%s), retry %d", e, attempt + 1)
            time.sleep(2 * (attempt + 1))
    return []


def fetch_track(deezer_id):
    """Track details from the public Deezer API (used for --manual matches)."""
    with urllib.request.urlopen(f"https://api.deezer.com/track/{deezer_id}", timeout=20) as r:
        return json.load(r)


def best_match(track):
    """Return (deezer_track_dict_or_None, reason)."""
    artist, name, album = track["artist"], track["name"], track["album"]
    dur = parse_duration(track["duration"])
    if not name:
        return None, "no track name"

    queries = []
    if artist:
        queries.append(f'artist:"{artist}" track:"{name}"')
        if core_title(name) != norm(name):
            short = re.sub(r"[(\[].*", "", name).strip()
            queries.append(f'artist:"{artist}" track:"{short}"')
        queries.append(f"{artist} {name}")
    else:
        queries.append(name)

    seen, cands = set(), []
    for q in queries:
        for d in search(q):
            if d["id"] not in seen:
                seen.add(d["id"])
                cands.append(d)
        if cands:
            break
    if not cands:
        return None, "no Deezer results"

    nart, ntitle, ctitle = norm(artist), norm(name), core_title(name)
    scored, near = [], []
    for d in cands:
        if not d.get("readable", True):
            continue
        dart = norm(d.get("artist", {}).get("name", ""))
        dtitle = norm(d.get("title", ""))
        tsim = max(difflib.SequenceMatcher(None, ntitle, dtitle).ratio(),
                   difflib.SequenceMatcher(None, ctitle, core_title(d.get("title", ""))).ratio())
        asim = 1.0 if not nart else max(
            difflib.SequenceMatcher(None, nart, dart).ratio(),
            1.0 if (nart in dart or dart in nart) and dart else 0.0)
        dd = abs((d.get("duration") or 0) - dur) if dur else 0
        if tsim >= TITLE_CUTOFF and asim >= 0.8:
            if dd <= DURATION_TOLERANCE_S:
                s = tsim + asim
                if norm(album) and norm(album) == norm(d.get("album", {}).get("title", "")):
                    s += 0.5
                scored.append((s, d))
            else:
                near.append(f"{d['artist']['name']} - {d['title']} ({d['duration']}s vs {dur}s)")
    if scored:
        scored.sort(key=lambda x: x[0], reverse=True)
        return scored[0][1], ""
    if near:
        return None, "duration differs: " + "; ".join(near[:2])
    return None, "no result with matching artist+title"


# --------------------------------------------------------------------------- #
# Download + convert
# --------------------------------------------------------------------------- #
def safe_name(s):
    return re.sub(r'[/:\\?*"<>|]+', "_", s).strip() or "untitled"


def host_path(container_path):
    if container_path.startswith(DOWNLOADS_CONTAINER + "/"):
        return Path(local_config()["deemix_downloads_host"]) / container_path[len(DOWNLOADS_CONTAINER) + 1:]
    return Path(container_path)


def download(d):
    """Queue one Deezer track in the container and wait. Return (host Path, note) or (None, error)."""
    deezer_id = d["id"]
    try:
        api("removeFinishedDownloads", {})   # forget old finished items so a re-download really happens
    except Exception as e:
        log.debug("could not clear finished downloads: %s", e)
    res = api("addToQueue", {"url": f"https://www.deezer.com/track/{deezer_id}", "bitrate": BITRATE_FLAC})
    uuid = f"track_{deezer_id}_{BITRATE_FLAC}"
    if not res.get("result"):
        errid = res.get("errid")
        if errid == "NotLoggedIn":
            raise LoginError("the container's Deezer session was lost")
        if errid != "AlreadyInQueue":
            return None, f"addToQueue failed: {errid}"
    else:
        obj = res["data"].get("obj")
        if isinstance(obj, list):          # empty list when the track is already queued
            obj = obj[0] if obj else None
        uuid = (obj or {}).get("uuid", uuid)

    # No overall time limit: wait until the container reports a final status. Give up only if
    # the item disappears from the queue (otherwise this loop would wait forever).
    item, vanished = {}, 0
    while True:
        item = (api("getQueue").get("queue") or {}).get(uuid) or {}
        if item.get("status") in ("completed", "withErrors", "failed"):
            break
        vanished = vanished + 1 if not item else 0
        if vanished >= 15:
            return None, "download vanished from the container's queue"
        time.sleep(2)

    files = [host_path(f["path"]) for f in item.get("files", []) if f.get("path")]
    files = [p for p in files if p.suffix.lower() in AUDIO_EXTS and p.is_file() and p.stat().st_size > 0]
    if not files:
        errs = [e.get("message", "") if isinstance(e, dict) else str(e) for e in item.get("errors", [])]
        return None, f"status {item.get('status')}: {'; '.join(errs)[:200] or 'no file produced'}"
    return files[0], ""


def mp3_kbps(path):
    p = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=bit_rate", "-of",
                        "default=nw=1:nk=1", str(path)], capture_output=True, text=True)
    try:
        return round(int(p.stdout.strip()) / 1000)
    except ValueError:
        return "?"


def ffprobe_value(path, entries):
    p = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", entries,
                        "-of", "default=nw=1:nk=1", str(path)], capture_output=True, text=True)
    return p.stdout.strip().splitlines()[0] if p.stdout.strip() else ""


def audio_codec(path):
    """Real codec of the first audio stream ('flac', 'mp3', 'pcm_s16be', ...), whatever the extension."""
    return ffprobe_value(path, "stream=codec_name")


def audio_bits(path):
    """24 for 24-bit audio, else 16."""
    return 24 if (ffprobe_value(path, "stream=bits_per_raw_sample") == "24"
                  or ffprobe_value(path, "stream=bits_per_sample") == "24") else 16


def pcm_md5(path, bits):
    """md5 of the decoded PCM audio (same sample format for any input), or None on error."""
    codec = "pcm_s24le" if bits == 24 else "pcm_s16le"
    p = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(path), "-map", "0:a:0",
                        "-c:a", codec, "-f", "md5", "-"], capture_output=True, text=True)
    m = re.search(r"MD5=([0-9a-f]{32})", p.stdout)
    return m.group(1) if m else None


def to_aiff(src, dest):
    """Lossless FLAC -> AIFF (big-endian PCM, source bit depth) and prove it is bit-exact.

    Returns the audio md5. Raises CalledProcessError (and removes dest) if the decoded audio
    of dest differs from the decoded audio of src.
    """
    bits = audio_bits(src)
    codec = "pcm_s24be" if bits == 24 else "pcm_s16be"
    # -map 0:a drops the embedded cover (AIFF has no attached-picture stream);
    # -map_metadata 0 + -write_id3v2 1 keep artist/title/album in the AIFF ID3 chunk.
    # -f aiff so dest may have any file name (e.g. a temporary one).
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-map", "0:a",
                    "-map_metadata", "0", "-write_id3v2", "1", "-c:a", codec, "-f", "aiff", str(dest)],
                   check=True)
    want, got = pcm_md5(src, bits), pcm_md5(dest, bits)
    if not want or want != got:
        Path(dest).unlink(missing_ok=True)
        raise subprocess.CalledProcessError(1, "pcm md5 check", output=f"FLAC {want} != AIFF {got}")
    return want


# --------------------------------------------------------------------------- #
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tsv", type=Path, default=DEFAULT_TSV, help="missing tracks TSV (default %(default)s)")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT, help="output folder (default %(default)s)")
    ap.add_argument("--manual", type=Path, default=None,
                    help="TSV with columns persistent_id, deezer_id: pin these library tracks to an exact "
                         "Deezer track instead of searching (for titles the matcher cannot pair)")
    ap.add_argument("--dry-run", action="store_true", help="search and list matches only; download nothing")
    ap.add_argument("-f", "--force", action="store_true", help="redo tracks whose output file exists")
    ap.add_argument("--from-matches", type=Path, action="append", default=None,
                    help="deezer_matches*.tsv from an earlier run (repeatable): use its MATCH rows and their "
                         "Deezer IDs directly, no searching")
    ap.add_argument("--verify", action="store_true",
                    help="re-check existing outputs: re-download each track, require real FLAC, and compare the "
                         "decoded audio of the fresh FLAC with the existing AIFF (replace the AIFF if it differs)")
    ap.add_argument("--log-file", type=Path, default=None,
                    help="log file (default: <out>/deezer_fetch_<timestamp>.log)")
    args = ap.parse_args()

    args.out.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_file = args.log_file or args.out / f"deezer_fetch_{stamp}.log"
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s",
                        handlers=[logging.StreamHandler(sys.stdout), logging.FileHandler(log_file)])
    log.info("Log file: %s%s", log_file, "  (DRY RUN)" if args.dry_run else "")

    try:
        api("search?term=test&type=track&nb=1", timeout=10)
    except Exception as e:
        compose_dir = local_config().get("deemix_compose_dir", "<your deemix compose folder>")
        sys.exit(f"Deemix API not reachable at {BASE} ({e}). Start it: "
                 f"cd {compose_dir} && docker compose up -d")

    manual = {}
    if args.from_matches:
        tracks = []
        for mf in args.from_matches:
            with mf.open(encoding="utf-8") as f:
                for r in csv.DictReader(f, delimiter="\t"):
                    if r.get("status") == "MATCH" and r.get("deezer_id") and r["persistent_id"] not in manual:
                        manual[r["persistent_id"]] = r["deezer_id"]
                        tracks.append(r)
        log.info("Using %d MATCH row(s) from %d matches file(s); no searching", len(tracks), len(args.from_matches))
    else:
        with args.tsv.open(encoding="utf-8") as f:
            tracks = list(csv.DictReader(f, delimiter="\t"))
        log.info("Searching Deezer for %d missing tracks ...", len(tracks))

    if args.manual:
        with args.manual.open(encoding="utf-8") as f:
            manual.update({r["persistent_id"]: r["deezer_id"] for r in csv.DictReader(f, delimiter="\t")})
        log.info("Manual matches loaded: %d", len(manual))

    matches_tsv = args.out / ("deezer_matches_verify.tsv" if args.from_matches else "deezer_matches.tsv")
    matched = []
    with matches_tsv.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(["persistent_id", "artist", "name", "album", "duration", "status",
                    "deezer_id", "deezer_artist", "deezer_title", "deezer_album", "deezer_duration", "reason"])
        for t in tracks:
            if t["persistent_id"] in manual:
                d, reason = fetch_track(manual[t["persistent_id"]]), ""
            else:
                d, reason = best_match(t)
            who = f"{t['artist'] or '(no artist)'} - {t['name']}"
            if d:
                matched.append((t, d))
                log.info("MATCH    %s  ->  %s - %s [%s] (%ds) %s", who, d["artist"]["name"], d["title"],
                         d["album"]["title"], d["duration"], d["link"])
                w.writerow([t["persistent_id"], t["artist"], t["name"], t["album"], t["duration"], "MATCH",
                            d["id"], d["artist"]["name"], d["title"], d["album"]["title"], d["duration"], ""])
            else:
                log.info("NO MATCH %s  (%s)", who, reason)
                w.writerow([t["persistent_id"], t["artist"], t["name"], t["album"], t["duration"], "NO MATCH",
                            "", "", "", "", "", reason])
            time.sleep(0.2)  # be gentle with the API
    log.info("SEARCH SUMMARY: tracks=%d matched=%d not_on_deezer=%d  (list: %s)",
             len(tracks), len(matched), len(tracks) - len(matched), matches_tsv)

    if args.dry_run or not matched:
        return 0

    try:
        login()
    except LoginError as e:
        sys.exit(f"ABORTED: {e}")

    n_aiff = n_mp3 = n_skip = n_fail = n_same = n_replaced = n_notflac = 0
    for i, (t, d) in enumerate(matched, 1):
        # Name the file after the library track so apple_music_library_fix.py can match it.
        base = safe_name(f"{t['artist']} - {t['name']}" if t["artist"] else t["name"])
        existing = [args.out / f"{base}{ext}" for ext in (".aiff", ".mp3")]
        if any(p.exists() for p in existing) and not args.force and not args.verify:
            n_skip += 1
            log.info("[%d/%d] SKIP (exists, use -f): %s", i, len(matched), base)
            continue
        log.info("[%d/%d] %s %s (deezer %s)", i, len(matched), "VERIFY" if args.verify else "DOWNLOAD", base, d["id"])
        try:
            src, err = download(d)
        except LoginError as e:
            sys.exit(f"ABORTED: {e}. Re-run (already-downloaded files are skipped).")
        except Exception as e:
            src, err = None, f"{type(e).__name__}: {e}"
        if src is None:
            n_fail += 1
            log.info("      FAILED: %s", err)
            continue
        try:
            codec = audio_codec(src)
            dest = args.out / f"{base}.aiff"
            if src.suffix.lower() == ".flac" and codec == "flac":
                if args.verify and dest.exists():
                    tmp = dest.with_name(dest.name + ".verify")
                    md5_new = to_aiff(src, tmp)           # raises if FLAC -> AIFF is not bit-exact
                    old_codec = audio_codec(dest)
                    md5_old = pcm_md5(dest, audio_bits(src))
                    if md5_old == md5_new:
                        tmp.unlink()
                        n_same += 1
                        log.info("      VERIFIED  Deezer served FLAC; existing AIFF (%s) has identical audio (md5 %s)",
                                 old_codec, md5_new)
                    else:
                        tmp.replace(dest)
                        n_replaced += 1
                        log.info("      REPLACED  existing AIFF (%s, md5 %s) differed from the fresh FLAC (md5 %s): %s",
                                 old_codec, md5_old, md5_new, dest)
                else:
                    md5 = to_aiff(src, dest)
                    n_aiff += 1
                    log.info("      OK  FLAC -> AIFF (bit-exact, pcm md5 %s): %s", md5, dest)
                src.unlink()          # our own temporary download in deemix_downloads
            elif src.suffix.lower() == ".flac":
                n_fail += 1
                log.info("      FAILED: %s has a .flac extension but its codec is %r", src.name, codec)
                src.unlink()
            elif args.verify and dest.exists():
                n_notflac += 1
                log.info("      NOT FLAC  Deezer served %s this time; the existing AIFF is left untouched", codec)
                src.unlink()
            else:
                # No FLAC from Deezer: keep the MP3 exactly as served (no AIFF conversion).
                mp3 = args.out / f"{base}{src.suffix.lower()}"
                kbps = mp3_kbps(src)
                src.replace(mp3)
                n_mp3 += 1
                log.info("      OK  %s kbps %s kept as served (FLAC not available): %s", kbps, codec, mp3)
        except (subprocess.CalledProcessError, OSError) as e:
            n_fail += 1
            log.info("      FAILED converting/moving %s: %s %s", src, e, getattr(e, "output", "") or "")

    log.info("DOWNLOAD SUMMARY: matched=%d aiff=%d mp3=%d skipped_existing=%d failed=%d "
             "verified_identical=%d replaced=%d not_flac=%d  -> %s",
             len(matched), n_aiff, n_mp3, n_skip, n_fail, n_same, n_replaced, n_notflac, args.out)
    return 1 if (n_fail or n_notflac) else 0


if __name__ == "__main__":
    sys.exit(main())
