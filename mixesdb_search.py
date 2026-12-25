#!/usr/bin/env python3
"""Look up still-missing DJ mixes on MixesDB (read-only) and list the links it knows.

For each missing file track of at least --min-seconds (default 600 = DJ mixes / sets) this
queries the public MixesDB MediaWiki API:

  1. list=search     - full-text search for the mix title (and once with the artist),
  2. action=parse    - external links (SoundCloud / Mixcloud / YouTube / ...) of every
                       candidate page, so you can find a place to download the mix.

A page is a *candidate* when its **title** shares enough words with the library track name
(TITLE_MIN). A page whose words only appear inside its text (e.g. in a tracklist) is listed
as a weak mention and its links are not fetched. Candidates are only suggestions: check the
date and venue before trusting one.

It only reads; it never edits. Politeness: a descriptive User-Agent, a fixed delay between
requests (MixesDB's robots.txt asks for a 4 s crawl delay) and a hard cap on the number of
requests (--max-requests, default 100). Nothing is downloaded and no audio files change.

Output: a Markdown report (default mixesdb_links.md next to this script) and the log.

Usage:
  python3 mixesdb_search.py --dry-run     # scan Music.app and print the planned queries only
  python3 mixesdb_search.py               # run the searches
  python3 mixesdb_search.py --max-requests 60 --delay 5

Needs: Python 3 (standard library), Music.app, internet access.
"""

import argparse
import json
import logging
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

import apple_music_library_fix as amf

HERE = Path(__file__).resolve().parent
API = "https://www.mixesdb.com/w/api.php"
PAGE = "https://www.mixesdb.com/w/"
USER_AGENT = "apple_music_library_fix/1.0 (personal library repair; read-only MediaWiki API lookups)"
STOPWORDS = {"the", "and", "live", "mix", "set", "podcast", "radio", "dj", "at", "in", "of", "with",
             "part", "feat", "aiff", "mp3", "presents", "episode", "ep"}
# External links on a MixesDB page that are not listening links.
IGNORE_LINK = re.compile(r"mixesdb\.com|wikipedia\.org|discogs\.com|wikimedia|creativecommons|"
                         r"facebook\.com|twitter\.com|instagram\.com|bandcamp\.com/?$", re.I)
# Token-overlap thresholds (fraction of the library name's words found). A page whose *title*
# reaches TITLE_MIN is a candidate (its links are fetched); a page whose words appear only in
# its text (e.g. inside a tracklist) needs WEAK_MIN and is listed as a weak mention only.
TITLE_MIN, WEAK_MIN = 0.5, 0.75
MAX_CANDIDATES, MAX_WEAK = 3, 2

log = logging.getLogger("mixesdb_search")
_LINKS_CACHE = {}


class BudgetExceeded(Exception):
    pass


class Client:
    """MediaWiki API client with a request cap and a fixed delay between requests."""

    def __init__(self, max_requests, delay):
        self.max, self.delay, self.count, self._last = max_requests, delay, 0, 0.0

    def get(self, **params):
        if self.count >= self.max:
            raise BudgetExceeded(f"request cap of {self.max} reached")
        wait = self.delay - (time.monotonic() - self._last)
        if wait > 0 and self.count:
            time.sleep(wait)
        params["format"] = "json"
        req = urllib.request.Request(f"{API}?{urllib.parse.urlencode(params)}",
                                     headers={"User-Agent": USER_AGENT})
        self.count += 1
        self._last = time.monotonic()
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
            log.warning("   request failed (%s): %s", params.get("action"), e)
            return {}


def tokens(text):
    """Significant lowercase word tokens (accents stripped, stopwords/short words dropped)."""
    text = amf.norm(text.replace("_", " ").replace("-", " "))
    return [t for t in text.split() if len(t) >= 3 and t not in STOPWORDS]


def page_url(title):
    return PAGE + urllib.parse.quote(title.replace(" ", "_"), safe="_(),:@!'~*-.")


def overlap(query_tokens, text):
    if not query_tokens:
        return 0.0
    have = set(tokens(text))
    return sum(1 for t in query_tokens if t in have) / len(query_tokens)


def search(client, term):
    data = client.get(action="query", list="search", srsearch=term, srlimit=6, srnamespace=0)
    return data.get("query", {}).get("search", [])


def external_links(client, title):
    """Listening links of a page (cached: the same page often matches several mixes)."""
    if title in _LINKS_CACHE:
        return _LINKS_CACHE[title]
    data = client.get(action="parse", page=title, prop="externallinks")
    out = []
    for u in data.get("parse", {}).get("externallinks", []):
        if u.startswith("//"):
            u = "https:" + u
        if not IGNORE_LINK.search(u) and u not in out:
            out.append(u)
    _LINKS_CACHE[title] = out
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--min-seconds", type=int, default=600, help="Only tracks at least this long (default 600).")
    ap.add_argument("--max-requests", type=int, default=100, help="Hard cap on API requests (default 100).")
    ap.add_argument("--delay", type=float, default=4.0, help="Seconds between requests (default 4).")
    ap.add_argument("--dry-run", action="store_true", help="Scan Music.app and print the planned queries; no requests.")
    ap.add_argument("--report", type=Path, default=HERE / "mixesdb_links.md", help="Markdown report to write.")
    ap.add_argument("--log-file", type=Path, help="Log file (default: mixesdb_search_<timestamp>.log next to the script).")
    args = ap.parse_args()

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_file = args.log_file or HERE / f"mixesdb_search_{stamp}.log"
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s",
                        handlers=[logging.StreamHandler(sys.stdout), logging.FileHandler(log_file)])
    log.info("Log file: %s%s", log_file, "  (DRY RUN)" if args.dry_run else "")

    mixes = [t for t in amf.scan_missing() if (t["duration"] or 0) >= args.min_seconds]
    mixes.sort(key=lambda t: (t["artist"].lower(), t["name"].lower()))
    log.info("%d missing mix(es) of at least %d s", len(mixes), args.min_seconds)

    client = Client(args.max_requests, args.delay)
    results = []
    try:
        for n, t in enumerate(mixes, 1):
            name_q = " ".join(tokens(re.sub(r"\(\d+\)\s*$", "", t["name"]))[:8])
            qtokens = tokens(name_q)
            if t["artist"]:
                qtokens = list(dict.fromkeys(tokens(t["artist"]) + qtokens))
            terms = [name_q] if name_q else []
            if t["artist"]:
                terms.append(f"{t['artist']} {name_q}".strip())
            log.info("[%d/%d] %s - %s (%d min)  queries=%s", n, len(mixes), t["artist"] or "(none)", t["name"],
                     (t["duration"] or 0) // 60, terms)
            if args.dry_run:
                continue
            hits = {}
            for term in terms:
                for h in search(client, term):
                    hits.setdefault(h["title"], h)
            strong, weak = [], []
            for title, h in hits.items():
                s_title = overlap(qtokens, title)
                s_text = overlap(qtokens, title + " " + re.sub(r"<[^>]+>", "", h.get("snippet", "")))
                if s_title >= TITLE_MIN:
                    strong.append((s_title, title))
                elif s_text >= WEAK_MIN:
                    weak.append((s_text, title))
            strong = sorted(strong, key=lambda x: (-x[0], x[1]))[:MAX_CANDIDATES]
            weak = sorted(weak, key=lambda x: (-x[0], x[1]))[:MAX_WEAK]
            cands = []
            for s, title in strong:
                cands.append((s, title, external_links(client, title)))
                log.info("   candidate %.2f %s  (%d link(s))", s, title, len(cands[-1][2]))
            for s, title in weak:
                log.info("   weak mention (tracklist text only) %.2f %s", s, title)
            if not cands and not weak:
                log.info("   no plausible MixesDB page")
            results.append((t, cands, weak))
    except BudgetExceeded as e:
        log.warning("Stopping: %s", e)

    if args.dry_run:
        log.info("Dry run: at most %d search requests plus up to %d page-link requests (cap %d)",
                 len(mixes) * 2, len(mixes) * MAX_CANDIDATES, args.max_requests)
        return

    esc = lambda s: s.replace("|", "\\|")
    lines = ["# MixesDB lookup for missing DJ mixes", "",
             f"Generated {datetime.now().strftime('%Y-%m-%d')} from the MixesDB MediaWiki API "
             f"({client.count} read-only requests). A candidate is a MixesDB page whose title matches the mix "
             "name (score = share of the name's words found in the title); it is only a suggestion: check the "
             "date and venue, and that the linked recording has the same length. \"Weak\" pages only mention "
             "the words inside their tracklist text.", "",
             "| # | Library mix | Length | MixesDB candidate pages and their listening links | Weak mentions |",
             "|---|---|---|---|---|"]
    with_cands = 0
    for i, (t, cands, weak) in enumerate(results, 1):
        who = f"{t['artist']} - {t['name']}" if t["artist"] else t["name"]
        d = int(t["duration"] or 0)
        length = f"{d // 3600}:{d % 3600 // 60:02d}:{d % 60:02d}" if d >= 3600 else f"{d // 60}:{d % 60:02d}"
        parts = []
        for s, title, links in cands:
            block = f"[{esc(title)}]({page_url(title)}) ({s:.2f})"
            if links:
                block += "<br>" + "<br>".join(f"&nbsp;&nbsp;{u}" for u in links[:6])
            else:
                block += "<br>&nbsp;&nbsp;(no listening links on the page)"
            parts.append(block)
        with_cands += bool(cands)
        weak_cell = "<br>".join(f"[{esc(title)}]({page_url(title)})" for s, title in weak)
        lines.append(f"| {i} | {esc(who)} | {length} | {'<br>'.join(parts) or 'none'} | {weak_cell} |")
    lines += ["", f"{with_cands} of {len(results)} mixes have at least one candidate MixesDB page."]
    args.report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    log.info("Report: %s", args.report)
    log.info("SUMMARY: mixes=%d with_candidates=%d requests=%d", len(results), with_cands, client.count)


if __name__ == "__main__":
    main()
