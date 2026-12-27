#!/usr/bin/env python3
"""Build a buy list for the Apple Music cloud-only tracks in the Music.app library.

For every track whose iCloud status is "subscription" (an Apple Music catalogue track that
exists only in the cloud, with no file on this Mac) this looks the track up in the public iTunes
Store Search API and records its store link and price. It writes APPLE_MUSIC_LOCAL.md.

It is strictly read-only and downloads no audio: nothing is added to or changed in the Music.app
library, and no file is fetched. Matching is by title, artist, album and length, never by guess.

How it keeps the number of requests down (the API allows roughly 20 requests per minute):
  1. group the tracks by (artist, album);
  2. one album search per group, then ONE lookup of the best album(s), whose tracklist is matched
     against all of the group's tracks at once;
  3. a song search only for tracks the album route did not match.
Every API response is cached in ~/Music/apple-music-local/.itunes_cache.json, so an interrupted
run resumes where it stopped and a finished run can be re-reported without network access.

There is no overall time limit. A full run takes a few hours (progress is logged).

Usage:
  python3 apple_music_buy_list.py --dry-run          # scan Music.app, print the plan, no requests
  python3 apple_music_buy_list.py --sample 20        # try 20 random albums, report to a temp file
  python3 apple_music_buy_list.py                    # everything, then write APPLE_MUSIC_LOCAL.md
  python3 apple_music_buy_list.py --offline          # re-write the report from the cache only

Needs: Python 3 (standard library), Music.app, internet access (not for --offline).
"""

import argparse
import difflib
import json
import logging
import os
import random
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import apple_music_library_fix as amf

HERE = Path(__file__).resolve().parent
LOCAL_DIR = amf.MUSIC_ROOT / "apple-music-local"
DEFAULT_CACHE = LOCAL_DIR / ".itunes_cache.json"
DEFAULT_REPORT = HERE / "APPLE_MUSIC_LOCAL.md"
API = "https://itunes.apple.com"
COUNTRY = "AU"                      # storefront: prices are in AUD
USER_AGENT = "apple_music_library_fix/1.0 (personal library buy list; read-only iTunes Search API)"
CACHE_KEYS = ("wrapperType", "kind", "collectionId", "collectionName", "artistName", "trackId", "trackName",
              "trackTimeMillis", "trackPrice", "collectionPrice", "currency", "trackViewUrl",
              "collectionViewUrl", "trackNumber", "discNumber", "trackCount", "collectionType")
TITLE_MIN = 0.85                    # difflib similarity of track titles
ALBUM_MIN = 0.85                    # ... of album titles
ARTIST_MIN = 0.5                    # ... of artist names
EXACT_LEN_S, CLOSE_LEN_S = 3, 10    # length differences that count as "exact" / "close"

log = logging.getLogger("apple_music_buy_list")

# One line per shared (cloud-only) track: persistent ID, artist, name, album, duration, cloud status, track number.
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
		set pids to persistent ID of every shared track of lib
		set nms to name of every shared track of lib
		set arts to artist of every shared track of lib
		set albs to album of every shared track of lib
		set durs to duration of every shared track of lib
		set cs to cloud status of every shared track of lib
		set nums to track number of every shared track of lib
		set out to {}
		repeat with i from 1 to (count of pids)
			set end of out to (my safeText(item i of pids)) & tab & (my safeText(item i of arts)) & tab & (my safeText(item i of nms)) & tab & (my safeText(item i of albs)) & tab & (my safeText(item i of durs)) & tab & (my safeText(item i of cs)) & tab & (my safeText(item i of nums))
		end repeat
	end tell
end timeout
set AppleScript's text item delimiters to linefeed
return out as text
'''


# --------------------------------------------------------------------------- #
# Library scan
# --------------------------------------------------------------------------- #
def scan_cloud_tracks(status):
    res = subprocess.run(["osascript", "-e", SCAN_SCRIPT], capture_output=True, text=True)   # no time limit
    if res.returncode != 0:
        sys.exit("osascript scan failed (is Music.app responding? is Automation allowed?):\n" + res.stderr.strip())
    tracks = []
    for line in res.stdout.split("\n"):
        p = line.rstrip("\r").split("\t")
        if len(p) != 7 or p[5] != status:
            continue
        try:
            dur = float(p[4].replace(",", "."))
        except ValueError:
            dur = 0.0
        try:
            num = int(float(p[6]))
        except ValueError:
            num = 0
        tracks.append({"pid": p[0], "artist": p[1], "name": p[2], "album": p[3], "duration": dur, "num": num})
    return tracks


# --------------------------------------------------------------------------- #
# iTunes Search API client (rate limited, cached, resumable)
# --------------------------------------------------------------------------- #
class Itunes:
    def __init__(self, cache_path, delay, offline):
        self.path, self.delay, self.offline = cache_path, delay, offline
        self.requests = self.unsaved = 0
        self._last = 0.0
        self.cache = {}
        if cache_path.is_file():
            try:
                self.cache = json.loads(cache_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                log.warning("cache %s unreadable, starting empty", cache_path)

    def save(self):
        if not self.unsaved:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(json.dumps(self.cache, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.path)       # atomic: a crash never leaves a half-written cache
        self.unsaved = 0

    def get(self, path, **params):
        """Cached GET. Returns a list of trimmed result dicts, or None when the request failed."""
        params.setdefault("country", COUNTRY)
        key = path + "?" + urllib.parse.urlencode(sorted(params.items()))
        if key in self.cache:
            return self.cache[key]
        if self.offline:
            return None
        url = f"{API}/{path}?{urllib.parse.urlencode(params)}"
        attempt = 0
        while True:
            wait = self.delay - (time.monotonic() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()
            self.requests += 1
            try:
                req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
                with urllib.request.urlopen(req, timeout=30) as r:
                    data = json.load(r)
                break
            except urllib.error.HTTPError as e:
                attempt += 1
                if e.code in (403, 429, 503) and attempt < 12:
                    pause = min(600, 30 * attempt)       # rate limited: back off and retry
                    log.warning("HTTP %s from iTunes; pausing %ds (attempt %d)", e.code, pause, attempt)
                    time.sleep(pause)
                    continue
                log.warning("request failed: HTTP %s for %s", e.code, key)
                return None
            except (urllib.error.URLError, TimeoutError, ValueError) as e:
                attempt += 1
                if attempt < 6:
                    time.sleep(10 * attempt)
                    continue
                log.warning("request failed (%s) for %s", e, key)
                return None
        results = [{k: r[k] for k in CACHE_KEYS if k in r} for r in data.get("results", [])]
        self.cache[key] = results
        self.unsaved += 1
        if self.unsaved >= 25:
            self.save()
        return results


# --------------------------------------------------------------------------- #
# Matching
# --------------------------------------------------------------------------- #
def strip_brackets(s):
    return re.sub(r"\s*[\(\[][^\)\]]*[\)\]]", "", s or "")


def sim(a, b):
    """Title similarity 0..1, also compared with '(...)' / '[...]' parts removed."""
    best = 0.0
    for x, y in ((amf.norm(a or ""), amf.norm(b or "")),
                 (amf.norm(strip_brackets(a)), amf.norm(strip_brackets(b)))):
        if x and y:
            best = max(best, difflib.SequenceMatcher(None, x, y).ratio())
    return best


def sim_full(a, b):
    """Title similarity 0..1 on the full titles, brackets included."""
    x, y = amf.norm(a or ""), amf.norm(b or "")
    return difflib.SequenceMatcher(None, x, y).ratio() if x and y else 0.0


def album_link(url):
    """Album page URL: drop the '?i=<trackId>' part song results carry so the link opens the album."""
    if not url:
        return ""
    parts = urllib.parse.urlsplit(url)
    q = [(k, v) for k, v in urllib.parse.parse_qsl(parts.query) if k != "i"]
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path, urllib.parse.urlencode(q), ""))


def album_sim(a, b):
    clean = lambda s: re.sub(r"\s+-\s+(ep|single|remixes)$", "", s or "", flags=re.I)
    return sim(clean(a), clean(b))


def artist_sim(ours, theirs):
    """Best match of any credited artist in `ours` ('A;B', 'A & B', 'A, B') against the store artist."""
    nt = amf.norm(theirs or "")
    if not nt:
        return 0.0
    best = 0.0
    for part in [ours] + re.split(r"\s*(?:;|,|&|\bfeat\.?|\bft\.?|\band\b|\bx\b)\s*", ours or "", flags=re.I):
        np_ = amf.norm(part)
        if not np_:
            continue
        if np_ in nt or nt in np_:
            return 1.0
        best = max(best, difflib.SequenceMatcher(None, np_, nt).ratio())
    return best


def best_track(track, songs, need_artist):
    """Best store song for a library track: (score, song, title_sim, artist_sim, length_diff) or None."""
    best = None
    for s in songs:
        if s.get("wrapperType") != "track" or s.get("kind", "song") != "song":
            continue
        ts = sim(track["name"], s.get("trackName", ""))
        if ts < TITLE_MIN:
            continue
        a = artist_sim(track["artist"], s.get("artistName", "")) if track["artist"] else 1.0
        if need_artist and a < ARTIST_MIN:
            continue
        dd = None
        if track["duration"] and s.get("trackTimeMillis"):
            dd = abs(track["duration"] - s["trackTimeMillis"] / 1000.0)
        # Titles that only match once their "(...)" parts are ignored are different versions
        # (e.g. "(DJ Mix)" vs "(Dub Mix)"): accept them only if the length agrees.
        if sim_full(track["name"], s.get("trackName", "")) < TITLE_MIN and not (dd is not None and dd <= CLOSE_LEN_S):
            continue
        score = 2 * ts + a + (0.5 if dd is not None and dd <= EXACT_LEN_S else 0.25 if dd is not None and dd <= CLOSE_LEN_S else 0)
        if best is None or score > best[0]:
            best = (score, s, ts, a, dd)
    return best


def quality(ts, dd):
    if dd is None:
        return "title only"
    if ts >= 0.95 and dd <= EXACT_LEN_S:
        return "exact"
    if dd <= CLOSE_LEN_S:
        return "close"
    return "different length"


def process_group(api, artist, album, tracks):
    """Return {pid: match dict} for the group's tracks (missing pid = not found on the store)."""
    found = {}

    def keep(t, hit, via, coll):
        score, s, ts, a, dd = hit
        old = found.get(t["pid"])
        if old and old["score"] >= score:
            return
        found[t["pid"]] = {
            "score": score, "via": via, "title_sim": ts, "artist_sim": a, "length_diff": dd,
            "quality": quality(ts, dd), "store_title": s.get("trackName", ""), "store_artist": s.get("artistName", ""),
            "store_album": s.get("collectionName", ""), "track_id": s.get("trackId"),
            "length": (s.get("trackTimeMillis") or 0) / 1000.0,
            "price": s.get("trackPrice"), "currency": s.get("currency", "AUD"),
            "url": s.get("trackViewUrl", ""), "album_url": album_link((coll or s).get("collectionViewUrl", "")),
            "album_price": (coll or s).get("collectionPrice"), "collection_id": s.get("collectionId"),
        }

    if album:
        res = api.get("search", term=f"{artist} {album}".strip(), entity="album", limit=10)
        cands = []
        for c in res or []:
            s = album_sim(album, c.get("collectionName", ""))
            if s >= ALBUM_MIN:
                cands.append((s + 0.3 * artist_sim(artist, c.get("artistName", "")), c))
        cands.sort(key=lambda x: -x[0])
        for _score, c in cands[:3]:
            if len(found) == len(tracks):
                break
            lk = api.get("lookup", id=c["collectionId"], entity="song")
            songs = [r for r in (lk or []) if r.get("wrapperType") == "track"]
            same_artist = artist_sim(artist, c.get("artistName", "")) >= ARTIST_MIN or "various" in c.get("artistName", "").lower()
            for t in tracks:
                hit = best_track(t, songs, need_artist=not same_artist)
                if hit:
                    keep(t, hit, "album", c)
    for t in tracks:                      # song search only for what the album route missed
        if t["pid"] in found or not t["name"]:
            continue
        res = api.get("search", term=f"{t['artist']} {t['name']}".strip(), entity="song", limit=10)
        hit = best_track(t, res or [], need_artist=bool(t["artist"]))
        if hit:
            keep(t, hit, "song", None)
    return found


# --------------------------------------------------------------------------- #
# Report
# --------------------------------------------------------------------------- #
def esc(s):
    return (s or "").replace("|", "\\|").replace("\n", " ").strip()


def mmss(sec):
    sec = int(round(sec or 0))
    h, r = divmod(sec, 3600)
    m, s = divmod(r, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def money(v, cur):
    return f"{v:.2f} {cur}" if isinstance(v, (int, float)) and v >= 0 else ""


def write_report(path, tracks, results, requests, status):
    matched = [t for t in tracks if t["pid"] in results]
    missing = [t for t in tracks if t["pid"] not in results]
    order = lambda t: (t["artist"].lower(), t["album"].lower(), t["num"], t["name"].lower())
    matched.sort(key=order)
    missing.sort(key=order)
    cur = next((r["currency"] for r in results.values() if r.get("currency")), "AUD")
    by_q = defaultdict(int)
    for t in matched:
        by_q[results[t["pid"]]["quality"]] += 1
    priced = [results[t["pid"]]["price"] for t in matched if isinstance(results[t["pid"]]["price"], (int, float)) and results[t["pid"]]["price"] >= 0]
    album_only = len(matched) - len(priced)
    L = ["# Apple Music cloud-only tracks: iTunes Store buy list", "",
         f"Generated {datetime.now():%Y-%m-%d} from the live Music.app library and the public iTunes Store Search API "
         f"({COUNTRY} storefront, prices in {cur}, {requests} API requests this run, cached otherwise).", "",
         f"**Nothing was downloaded and nothing was added to the library.** `~/Music/apple-music-local` is empty and reserved for later.", "",
         "## Summary", "",
         f"- Apple Music cloud-only tracks (iCloud status \"{status}\", no file on this Mac): **{len(tracks)}**",
         f"- Found in the iTunes Store: **{len(matched)}**"]
    for k in ("exact", "close", "different length", "title only"):
        if by_q[k]:
            L.append(f"  - {k}: {by_q[k]}")
    L += [f"- Not found in the iTunes Store: **{len(missing)}**",
          f"- Sum of the per-track prices of the found tracks: **{sum(priced):.2f} {cur}** "
          f"({len(priced)} priced individually, {album_only} sold only as part of an album)", "",
          "Match quality: **exact** = same title and a length within 3 s; **close** = within 10 s; "
          "**different length** = same title but a different edit/length, so check it is the version you want; "
          "**title only** = the library has no length to compare.", "",
          "**Format warning.** iTunes Store purchases are DRM-free **256 kbps AAC**, not lossless. For AIFF/WAV use "
          "Beatport or Bandcamp; the \"Not found\" table has search links for both, and you can build the same search "
          "URL for any track below.", "",
          f"## Found in the iTunes Store ({len(matched)})", "",
          "| # | Artist | Song | Album | Length | Match | Price | Link |", "|---|---|---|---|---|---|---|---|"]
    for i, t in enumerate(matched, 1):
        r = results[t["pid"]]
        note = r["quality"]
        if amf.norm(r["store_title"]) != amf.norm(t["name"]):
            note += f"; store title: {r['store_title']}"
        if r["length_diff"] is not None and r["length_diff"] > EXACT_LEN_S:
            note += f"; store length {mmss(r['length'])}"
        price = money(r["price"], r["currency"])
        link = f"[Buy]({r['url']})" if r["url"] and price else (f"[Album]({r['album_url']})" if r["album_url"] else "")
        if not price:
            price = "album only"
        L.append(f"| {i} | {esc(t['artist']) or '(none)'} | {esc(t['name'])} | {esc(t['album'])} | {mmss(t['duration'])} | "
                 f"{esc(note)} | {price} | {link} |")
    # Album view: where buying the whole album is worth considering.
    albums = defaultdict(list)
    for t in matched:
        r = results[t["pid"]]
        if r.get("collection_id") and r.get("album_url"):
            albums[r["collection_id"]].append((t, r))
    rows = []
    for cid, items in albums.items():
        if len(items) < 2:
            continue
        r0 = items[0][1]
        track_sum = sum(r["price"] for _t, r in items if isinstance(r["price"], (int, float)) and r["price"] >= 0)
        ap = r0.get("album_price")
        rows.append((items[0][0]["artist"].lower(), items[0][0]["album"].lower(), items, track_sum, ap, r0))
    rows.sort(key=lambda x: (x[0], x[1]))
    if rows:
        L += ["", f"## Albums with 2 or more of your tracks ({len(rows)})", "",
              "Buying the album can be cheaper than buying the tracks one by one.", "",
              "| Artist | Album | Your tracks | Sum of track prices | Album price | Cheaper | Link |", "|---|---|---|---|---|---|---|"]
        for _a, _b, items, track_sum, ap, r0 in rows:
            cheaper = "album" if isinstance(ap, (int, float)) and ap >= 0 and track_sum and ap < track_sum else ""
            L.append(f"| {esc(items[0][0]['artist']) or '(none)'} | {esc(items[0][0]['album'])} | {len(items)} | "
                     f"{track_sum:.2f} {r0['currency']} | {money(ap, r0['currency'])} | {cheaper} | [Album]({r0['album_url']}) |")
    L += ["", f"## Not found in the iTunes Store ({len(missing)})", "",
          "| # | Artist | Song | Album | Length | Bandcamp | Beatport |", "|---|---|---|---|---|---|---|"]
    for i, t in enumerate(missing, 1):
        q = urllib.parse.quote_plus(f"{t['artist']} {t['name']}".strip())
        L.append(f"| {i} | {esc(t['artist']) or '(none)'} | {esc(t['name'])} | {esc(t['album'])} | {mmss(t['duration'])} | "
                 f"[search](https://bandcamp.com/search?q={q}&item_type=t) | [search](https://www.beatport.com/search?q={q}) |")
    path.write_text("\n".join(L) + "\n", encoding="utf-8")
    return len(matched), len(missing)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--status", default="subscription", help="iCloud status to list (default: subscription = Apple Music).")
    ap.add_argument("--cache", type=Path, default=DEFAULT_CACHE, help="API response cache (default %(default)s).")
    ap.add_argument("--report", type=Path, default=DEFAULT_REPORT, help="Markdown report (default %(default)s).")
    ap.add_argument("--delay", type=float, default=3.2, help="Seconds between API requests (default 3.2, about 19 per minute).")
    ap.add_argument("--sample", type=int, default=0, help="Only N random (artist, album) groups, for testing.")
    ap.add_argument("--offline", action="store_true", help="No network: use the cache only.")
    ap.add_argument("--dry-run", action="store_true", help="Scan Music.app and print the plan; no API requests, no report.")
    ap.add_argument("--log-file", type=Path, help="Log file (default: apple_music_buy_list_<timestamp>.log next to the script).")
    args = ap.parse_args()

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_file = args.log_file or HERE / f"apple_music_buy_list_{stamp}.log"
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s",
                        handlers=[logging.StreamHandler(sys.stdout), logging.FileHandler(log_file)])
    log.info("Log file: %s%s", log_file, "  (DRY RUN)" if args.dry_run else "")

    LOCAL_DIR.mkdir(parents=True, exist_ok=True)
    tracks = scan_cloud_tracks(args.status)
    groups = defaultdict(list)
    for t in tracks:
        groups[(amf.norm(t["artist"]), amf.norm(t["album"]))].append(t)
    keys = sorted(groups)
    if args.sample:
        random.seed(1)
        keys = sorted(random.sample(keys, min(args.sample, len(keys))))
        tracks = [t for k in keys for t in groups[k]]
    log.info("%d cloud-only track(s) with status %r in %d (artist, album) group(s)", len(tracks), args.status, len(keys))
    if args.dry_run:
        log.info("Plan: about %d album searches + %d album lookups + a song search for each track the album route misses, "
                 "one request every %.1f s (cached responses cost nothing)", len(keys), len(keys), args.delay)
        return

    api = Itunes(args.cache, args.delay, args.offline)
    results = {}
    t0 = time.time()
    try:
        for n, k in enumerate(keys, 1):
            tr = groups[k]
            found = process_group(api, tr[0]["artist"], tr[0]["album"], tr)
            results.update(found)
            log.info("[%d/%d] %s - %s: %d/%d matched  (requests so far %d)", n, len(keys),
                     tr[0]["artist"] or "(none)", tr[0]["album"] or "(no album)", len(found), len(tr), api.requests)
    finally:
        api.save()
    report = args.report if not args.sample else Path("/tmp/APPLE_MUSIC_LOCAL_sample.md")
    got, missing = write_report(report, tracks, results, api.requests, args.status)
    log.info("Report: %s", report)
    log.info("SUMMARY: tracks=%d found=%d not_found=%d requests=%d minutes=%.1f", len(tracks), got, missing,
             api.requests, (time.time() - t0) / 60)


if __name__ == "__main__":
    main()
