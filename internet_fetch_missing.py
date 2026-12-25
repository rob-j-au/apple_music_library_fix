#!/usr/bin/env python3
"""Find still-missing Music.app tracks on the internet and download them.

Most "missing" tracks are DJ mixes / radio shows that were originally downloaded from
podcast feeds or SoundCloud. For each missing file track this script tries, in order:

  1. podcast   - the public iTunes Search API (podcast episodes, enclosure URL).
  2. soundcloud - yt-dlp search (scsearch), public uploads.
  3. mixcloud  - the public Mixcloud API search (cloudcasts); downloaded with yt-dlp.
  4. youtube   - yt-dlp search (ytsearch), public uploads.

A result is accepted only if its title is similar to the library track name AND its length
matches the library track's length (within max(15 s, 2 %)). The file is saved as
~/Music/internet_matches/<Artist> - <Name>.<ext> (named after the *library* track so
apple_music_library_fix.py can relink it by name), then its real duration is verified with
ffprobe and the file is deleted on mismatch.

No unnecessary transcoding: audio is downloaded in the best format Music.app can play
natively (mp3 / m4a-AAC / wav / aiff; highest bitrate wins) and saved as served. yt-dlp only
copies the stream into an .m4a/.mp3 container (ffmpeg "-c copy"), it does not re-encode.
Only when a site offers nothing Music.app can play (e.g. only webm/opus) is the audio
converted, and then losslessly (ALAC in .m4a) so no second lossy generation is added.
A direct URL to an original file (e.g. an mp3 on archive.org) is downloaded byte-for-byte.
There are no time limits: searches, downloads and conversions run until they finish.

Commercial releases are not fetched from rippers: tracks shorter than --min-seconds
(default 600) are skipped, because a mix/podcast cannot match them.

Afterwards relink with:
  python3 apple_music_library_fix.py --quit-music --search-root /Users/$USER/Music/internet_matches

Usage:
  python3 internet_fetch_missing.py --dry-run                      # search only
  python3 internet_fetch_missing.py                                # search + download
  python3 internet_fetch_missing.py --sources soundcloud,youtube   # skip the podcast search
  python3 internet_fetch_missing.py -f                             # re-download existing files
  python3 internet_fetch_missing.py --links-file links.tsv --links-only
        # use known URLs (TSV: library track name <TAB> URL, e.g. from mixesdb_search.py)
        # instead of searching; the length check below still decides whether a file is kept

Needs: Python 3 (standard library), ffmpeg/ffprobe, Music.app, internet access, and
yt-dlp (brew install yt-dlp) for the soundcloud/youtube sources.
"""

import argparse
import difflib
import json
import logging
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

import apple_music_library_fix as amf

HERE = Path(__file__).resolve().parent
DEFAULT_OUT = amf.MUSIC_ROOT / "internet_matches"
ITUNES_SEARCH = "https://itunes.apple.com/search"
USER_AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X) apple_music_library_fix/1.0"
TITLE_CUTOFF = 0.85          # difflib ratio between library name and result title
DURATION_TOL_FRAC = 0.02     # accepted length difference (fraction) ...
DURATION_TOL_MIN_S = 15      # ... but never tighter than this many seconds
REQUEST_DELAY_S = 3.2        # the iTunes API allows roughly 20 requests per minute
YTDLP_DELAY_S = 1.0
AUDIO_EXTS = {".mp3", ".m4a", ".aac", ".wav", ".aif", ".aiff"}   # playable by Music.app
YTDLP_TEMP_EXTS = {".webm", ".opus", ".ogg", ".mp4", ".mkv", ".flac"}
# yt-dlp format choice: among natively playable formats take the highest bitrate (-S abr);
# only if there is none fall back to any audio (which then needs a lossless wrap, see below).
YTDLP_FORMAT = "bestaudio[ext~='^(m4a|mp3|aac|wav|aiff)$']/bestaudio"
YTDLP_SORT = "abr"
ALL_SOURCES = ("podcast", "soundcloud", "mixcloud", "youtube")   # order tried
YTDLP_PREFIX = {"soundcloud": "scsearch", "youtube": "ytsearch"}   # yt-dlp has no Mixcloud search
MIXCLOUD_SEARCH = "https://api.mixcloud.com/search/"

log = logging.getLogger("internet_fetch_missing")


def clean_query(name):
    """'RA.582 Steve Bicknell (1)' -> 'RA 582 Steve Bicknell' (search engines dislike punctuation)."""
    name = re.sub(r"\(\d+\)\s*$", "", name)
    name = re.sub(r"[^\w]+", " ", name, flags=re.UNICODE)
    return re.sub(r"\s+", " ", name).strip()


def query_variants(track):
    base = clean_query(track["name"])
    variants = [base]
    if track["artist"]:
        variants.append(clean_query(f"{track['artist']} {track['name']}"))
    words = base.split()
    if len(words) > 6:
        variants.append(" ".join(words[:6]))
    seen, out = set(), []
    for v in variants:
        if v and v.lower() not in seen:
            seen.add(v.lower())
            out.append(v)
    return out


def title_score(a, b):
    na, nb = amf.norm(a), amf.norm(b)
    if not na or not nb:
        return 0.0
    return 1.0 if na == nb else difflib.SequenceMatcher(None, na, nb).ratio()


def track_title_score(track, title):
    """Best similarity of a result title to the library name (with and without the artist)."""
    name = re.sub(r"\(\d+\)\s*$", "", track["name"]).strip()   # drop Music's "(1)" copy suffix
    scores = [title_score(name, title)]
    if track["artist"]:
        scores.append(title_score(f"{track['artist']} {name}", title))
    return max(scores)


def duration_ok(expected, actual):
    """True if the lengths (seconds) agree within max(15 s, 2 %)."""
    if not expected or not actual:
        return False
    return abs(expected - actual) <= max(DURATION_TOL_MIN_S, DURATION_TOL_FRAC * expected)


# --------------------------------------------------------------------------- #
# Source 1: podcast episodes (iTunes Search API)
# --------------------------------------------------------------------------- #
def itunes_episodes(term):
    params = urllib.parse.urlencode(
        {"term": term, "media": "podcast", "entity": "podcastEpisode", "limit": 25})
    req = urllib.request.Request(f"{ITUNES_SEARCH}?{params}", headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r).get("results", [])


def best_episode(track):
    """Return a match dict for the best title+length podcast episode, or None."""
    best = None
    for i, term in enumerate(query_variants(track)):
        if i:
            time.sleep(REQUEST_DELAY_S)
        try:
            results = itunes_episodes(term)
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
            log.warning("   podcast search failed for %r: %s", term, e)
            continue
        for ep in results:
            url = ep.get("episodeUrl")
            if not url:
                continue
            score = track_title_score(track, ep.get("trackName", ""))
            length = (ep.get("trackTimeMillis") or 0) / 1000.0
            if score >= TITLE_CUTOFF and duration_ok(track["duration"], length) \
                    and (best is None or score > best["score"]):
                best = {"source": "podcast", "url": url, "score": score,
                        "what": f"{ep.get('collectionName', '')} / {ep.get('trackName', '')}"}
        if best:
            break
    return best


# --------------------------------------------------------------------------- #
# Sources 2 and 3: SoundCloud / YouTube via yt-dlp
# --------------------------------------------------------------------------- #
def ytdlp_search(prefix, term, n=8):
    """Return [{'duration', 'title', 'url'}] for a yt-dlp search (no download)."""
    cmd = ["yt-dlp", "--flat-playlist", "--no-warnings", "--ignore-errors", "--socket-timeout", "20",
           "--print", "%(duration)s\t%(title)s\t%(webpage_url)s", f"{prefix}{n}:{term}"]
    res = subprocess.run(cmd, capture_output=True, text=True)   # no overall time limit
    out = []
    for line in res.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) != 3:
            continue
        try:
            out.append({"duration": float(parts[0]), "title": parts[1], "url": parts[2]})
        except ValueError:
            continue
    return out


def mixcloud_search(term, n=8):
    """Return [{'duration', 'title', 'url'}] from the public Mixcloud search API (no download)."""
    params = urllib.parse.urlencode({"q": term, "type": "cloudcast", "limit": n})
    req = urllib.request.Request(f"{MIXCLOUD_SEARCH}?{params}", headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            data = json.load(r).get("data", [])
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
        log.warning("   mixcloud search failed for %r: %s", term, e)
        return []
    return [{"duration": float(d.get("audio_length") or 0), "title": d.get("name", ""), "url": d.get("url", "")}
            for d in data if d.get("url")]


def best_ytdlp(track, sources):
    """Best title+length match from SoundCloud, Mixcloud, then YouTube (first source with a hit wins)."""
    for source in ("soundcloud", "mixcloud", "youtube"):
        if source not in sources:
            continue
        best = None
        for term in query_variants(track):
            results = mixcloud_search(term) if source == "mixcloud" else ytdlp_search(YTDLP_PREFIX[source], term)
            for r in results:
                score = track_title_score(track, r["title"])
                if score >= TITLE_CUTOFF and duration_ok(track["duration"], r["duration"]) \
                        and (best is None or score > best["score"]):
                    best = {"source": source, "url": r["url"], "score": score, "what": r["title"]}
            time.sleep(YTDLP_DELAY_S)
            if best:
                break
        if best:
            return best
    return None


# --------------------------------------------------------------------------- #
# Known URLs (--links-file)
# --------------------------------------------------------------------------- #
def load_links(path):
    """normalised library track name -> URL, from a TSV 'name<TAB>url' ('#' lines and blanks ignored)."""
    links = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        name, _, url = line.partition("\t")
        if name.strip() and url.strip():
            links[amf.norm(name)] = url.strip()
    return links


def link_match(url):
    """Match dict for a user-supplied URL; 'source' is the site name (soundcloud, youtube, ...)."""
    parsed = urllib.parse.urlparse(url)
    host = parsed.netloc.lower().split(":")[0]
    parts = host.split(".")
    return {"source": parts[-2] if len(parts) > 1 else host, "url": url, "score": 1.0,
            "what": "from links file", "direct": Path(parsed.path).suffix.lower() in AUDIO_EXTS}


# --------------------------------------------------------------------------- #
# Download + verify
# --------------------------------------------------------------------------- #
def safe_name(s):
    return re.sub(r'[\\/:*?"<>|]', "_", s).strip(" .") or "untitled"


def dest_stem(track):
    return safe_name(f"{track['artist']} - {track['name']}" if track["artist"] else track["name"])


def existing_file(out_dir, stem):
    """An already downloaded file for this stem (any audio extension), or None."""
    if not out_dir.is_dir():
        return None
    for p in out_dir.iterdir():
        if p.name.startswith(stem + ".") and p.suffix.lower() in AUDIO_EXTS:
            return p
    return None


def url_ext(url):
    ext = Path(urllib.parse.urlparse(url).path).suffix.lower()
    return ext if ext in AUDIO_EXTS else ".mp3"


def probe_duration(path):
    res = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        capture_output=True, text=True)
    try:
        return float(res.stdout.strip())
    except ValueError:
        return None


def download_direct(url, dest):
    """Stream url to dest via a .part file; returns dest on success, else None."""
    part = dest.with_name(dest.name + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=60) as r, part.open("wb") as f:
            while True:
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                f.write(chunk)
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        log.warning("   download failed: %s", e)
        part.unlink(missing_ok=True)
        return None
    part.replace(dest)
    return dest


def download_ytdlp(url, out_dir, stem):
    """Download the best natively playable audio with yt-dlp as <stem>.<ext>, without re-encoding.

    Returns (path, how) or (None, None). `how` says what happened to the audio, for the log:
    "as served" (stream copied into its container) or "lossless ALAC wrap" (site had no format
    Music.app plays).
    """
    template = str(out_dir / (stem.replace("%", "%%") + ".%(ext)s"))
    cmd = ["yt-dlp", "--no-warnings", "--no-playlist", "--socket-timeout", "30",
           "-f", YTDLP_FORMAT, "-S", YTDLP_SORT, "-o", template, url]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        log.warning("   yt-dlp failed: %s", (res.stderr.strip().splitlines() or ["?"])[-1][:200])
        return None, None
    got = [p for p in out_dir.iterdir()
           if p.name.startswith(stem + ".") and p.suffix.lower() in AUDIO_EXTS | YTDLP_TEMP_EXTS]
    if not got:
        log.warning("   yt-dlp reported success but no file was found")
        return None, None
    path = got[0]
    if path.suffix.lower() in AUDIO_EXTS:
        return path, "as served"
    # Nothing playable was offered (e.g. only webm/opus). Wrap the decoded audio losslessly (ALAC)
    # instead of re-encoding it to another lossy codec.
    target = path.with_suffix(".m4a")
    conv = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(path), "-vn",
                           "-c:a", "alac", str(target)], capture_output=True, text=True)
    path.unlink(missing_ok=True)
    if conv.returncode != 0:
        log.warning("   ffmpeg ALAC wrap failed: %s", conv.stderr.strip()[-200:])
        target.unlink(missing_ok=True)
        return None, None
    return target, "lossless ALAC wrap"


def describe_audio(path):
    """'aac 160 kbps' style summary of the first audio stream, for the log."""
    res = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries",
                          "stream=codec_name,bit_rate", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True)
    parts = res.stdout.strip().split(",")
    try:
        return f"{parts[0]} {int(parts[1]) // 1000} kbps"
    except (IndexError, ValueError):
        return parts[0] if parts and parts[0] else "unknown codec"


def remove_stale_variants(out_dir, keep):
    """Delete other-extension files with the same stem as `keep` (a replaced earlier download)."""
    stem = keep.name[: -len(keep.suffix)] if keep.suffix else keep.name
    for p in out_dir.iterdir():
        if p != keep and p.suffix.lower() in AUDIO_EXTS and p.name[: -len(p.suffix)] == stem:
            log.info("   removing superseded earlier download %s", p.name)
            p.unlink()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT, help=f"Destination folder (default {DEFAULT_OUT}).")
    ap.add_argument("--dry-run", action="store_true", help="Search and report only; download nothing.")
    ap.add_argument("-f", "--force", action="store_true", help="Overwrite files that already exist.")
    ap.add_argument("--sources", default=",".join(ALL_SOURCES),
                    help="Comma-separated sources to try in order (default: %(default)s).")
    ap.add_argument("--min-seconds", type=int, default=600,
                    help="Skip tracks shorter than this (default 600): mixes/podcasts cannot match them.")
    ap.add_argument("--links-file", type=Path,
                    help="TSV 'library track name<TAB>URL': download these URLs instead of searching for those tracks.")
    ap.add_argument("--links-only", action="store_true",
                    help="With --links-file: process only the tracks listed there (no searching at all).")
    ap.add_argument("--log-file", type=Path, help="Log file (default: internet_fetch_<timestamp>.log next to the script).")
    args = ap.parse_args()

    sources = [s.strip() for s in args.sources.split(",") if s.strip()]
    bad = [s for s in sources if s not in ALL_SOURCES]
    if bad:
        sys.exit(f"Unknown source(s) {bad}; choose from {', '.join(ALL_SOURCES)}")
    if any(s != "podcast" for s in sources) and not shutil.which("yt-dlp"):
        sys.exit("yt-dlp not found (brew install yt-dlp), or use --sources podcast")

    if args.links_only and not args.links_file:
        sys.exit("--links-only needs --links-file")
    links = load_links(args.links_file) if args.links_file else {}

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_file = args.log_file or HERE / f"internet_fetch_{stamp}.log"
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s",
                        handlers=[logging.StreamHandler(sys.stdout), logging.FileHandler(log_file)])
    log.info("Log file: %s%s  sources=%s", log_file, "  (DRY RUN)" if args.dry_run else "", ",".join(sources))

    tracks = amf.scan_missing()
    log.info("%d track(s) with missing files", len(tracks))
    if not args.dry_run:
        args.out.mkdir(parents=True, exist_ok=True)

    counts = {"downloaded": 0, "would_download": 0, "no_match": 0, "too_short": 0,
              "skipped_existing": 0, "duplicate": 0, "failed": 0, "duration_mismatch": 0}
    rows, claimed = [], {}
    for n, t in enumerate(tracks, 1):
        lab = amf.label(t)
        dur = t["duration"] or 0
        stem = dest_stem(t)
        url_given = links.get(amf.norm(t["name"]))
        if args.links_only and not url_given:
            continue
        if dur < args.min_seconds:
            counts["too_short"] += 1
            rows.append((t, "TOO SHORT", "", "", f"{dur:.0f}s < --min-seconds"))
            continue
        log.info("[%d/%d] %s (%d:%02d)", n, len(tracks), lab, dur // 60, dur % 60)
        have = existing_file(args.out, stem)
        if have and not args.force:
            log.info("   SKIPPED: %s exists (use -f)", have.name)
            counts["skipped_existing"] += 1
            rows.append((t, "SKIPPED EXISTING", "", str(have), "already downloaded"))
            continue
        if stem in claimed:
            log.info("   DUPLICATE of %s (same file name already handled)", claimed[stem])
            counts["duplicate"] += 1
            rows.append((t, "DUPLICATE", "", "", "same library name as an earlier track"))
            continue

        if url_given:
            match = link_match(url_given)
        else:
            match = best_episode(t) if "podcast" in sources else None
            if not match:
                match = best_ytdlp(t, sources)
        if not match:
            log.info("   NO MATCH on %s", ",".join(sources))
            counts["no_match"] += 1
            rows.append((t, "NO MATCH", "", "", ",".join(sources)))
            continue
        note = f"{match['source']}: {match['what']}"
        log.info("   MATCH %.2f [%s]: %s -> %s", match["score"], match["source"], match["what"], match["url"])
        claimed[stem] = lab
        if args.dry_run:
            counts["would_download"] += 1
            rows.append((t, "WOULD DOWNLOAD", match["url"], stem, note))
            continue
        how = "as served"
        if match["source"] == "podcast" or match.get("direct"):
            path = download_direct(match["url"], args.out / (stem + url_ext(match["url"])))
        else:
            path, how = download_ytdlp(match["url"], args.out, stem)
        if not path:
            counts["failed"] += 1
            rows.append((t, "DOWNLOAD FAILED", match["url"], stem, note))
            continue
        actual = probe_duration(path)
        if not duration_ok(dur, actual):
            log.warning("   DURATION MISMATCH (library %.0fs, file %s s): removing %s", dur, actual, path.name)
            path.unlink(missing_ok=True)
            counts["duration_mismatch"] += 1
            rows.append((t, "DURATION MISMATCH", match["url"], str(path), f"file {actual}s vs library {dur:.0f}s"))
            continue
        remove_stale_variants(args.out, path)
        log.info("   DOWNLOADED %s  [%s, %s]", path, describe_audio(path), how)
        counts["downloaded"] += 1
        rows.append((t, "DOWNLOADED", match["url"], str(path), f"{note}; {describe_audio(path)}; {how}"))

    if not args.dry_run and rows:
        report = args.out / ("internet_matches_links.tsv" if args.links_only else "internet_matches.tsv")
        with report.open("w", encoding="utf-8") as f:
            f.write("persistent_id\tartist\tname\tstatus\turl\tfile\tnote\n")
            for t, status, url, dest, note in rows:
                f.write("\t".join([t["pid"], t["artist"], t["name"], status, url, dest, note]) + "\n")
        log.info("Report: %s", report)
    log.info("SUMMARY: missing=%d %s", len(tracks), " ".join(f"{k}={v}" for k, v in counts.items()))


if __name__ == "__main__":
    main()
