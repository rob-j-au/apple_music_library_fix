#!/usr/bin/env python3
"""Log in to Bandcamp and download every purchase in your collection.

Bandcamp has no public API for this. The script drives a real Chromium browser (Playwright) with a
persistent profile, so it works like you in a browser:

  login     Open a visible browser window on the Bandcamp login page, type your username and password
            from local_config.json (never printed or logged), and wait while YOU finish anything
            Bandcamp asks for (reCAPTCHA, the e-mail verification code). The session cookies are
            kept in the browser profile, so this is only needed once (until the session expires).
  download  List your collection through Bandcamp's own collection endpoints, keep the items that have
            a download link (purchases and gifts; wishlist and followed items do not), open each
            item's download page, pick the best available format and download it. Albums arrive as a
            zip and are extracted. If you are not logged in, it runs the login step first.

Output (default /Users/$USER/Music/bandcamp_purchases):
  <Artist>/<Album>/...audio files...          albums (the zip is removed after extracting; --keep-zip)
  <Artist>/<Track>.<ext>                      single-track purchases
  purchases.tsv                               every collection item and whether it has a download link
  .bandcamp_state.json                        what is already downloaded (re-runs skip those items)

Format: Bandcamp lets you pick the format per purchase. The default preference order is
aiff-lossless, flac, alac, wav, mp3-320, mp3-v0, aac-hi, vorbis (Music.app plays AIFF/ALAC/WAV/MP3/AAC,
not FLAC or Ogg). Change it with --format, e.g. --format flac,mp3-320.

Usage:
  python3 bandcamp_download.py login
  python3 bandcamp_download.py download --dry-run --limit 5     # list + chosen format, download nothing
  python3 bandcamp_download.py download                         # everything
  python3 bandcamp_download.py download -f                      # also redo items already downloaded
Credentials: bandcamp_username / bandcamp_password in the git-ignored local_config.json, or the
BANDCAMP_USERNAME / BANDCAMP_PASSWORD environment variables. If neither is set you type them in the window.
The browser profile (with your session cookies) is in
/Users/$USER/Library/Application Support/bandcamp_download/ - it is never inside a git repository.
Needs: pip3 install playwright && python3 -m playwright install chromium
Only one run at a time can use the browser profile.
"""

import argparse
import csv
import html
import json
import logging
import os
import random
import re
import sys
import time
import urllib.parse
import urllib.request
import zipfile
from datetime import datetime
from pathlib import Path

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sys.exit("playwright is not installed. Run: pip3 install playwright && python3 -m playwright install chromium")

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import apple_music_library_fix as amf  # noqa: E402  (MUSIC_ROOT only)

CONFIG_FILE = HERE / "local_config.json"          # git-ignored; see local_config.example.json
DEFAULT_OUT = amf.MUSIC_ROOT / "bandcamp_purchases"
PROFILE_DIR = amf.MUSIC_ROOT.parent / "Library" / "Application Support" / "bandcamp_download" / "profile"
STATE_NAME = ".bandcamp_state.json"
LOGIN_URL = "https://bandcamp.com/login"
SUMMARY_URL = "https://bandcamp.com/api/fancollection/1/collection_summary"
ITEMS_URL = "https://bandcamp.com/api/fancollection/1/collection_items"
DEFAULT_FORMATS = ["aiff-lossless", "flac", "alac", "wav", "mp3-320", "mp3-v0", "aac-hi", "vorbis"]
EXT = {"aiff-lossless": ".aiff", "flac": ".flac", "alac": ".m4a", "wav": ".wav", "mp3-320": ".mp3",
       "mp3-v0": ".mp3", "aac-hi": ".m4a", "vorbis": ".ogg"}
USER_AGENT = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
REQUEST_DELAY_S = 1.0        # between download-page requests, to be polite to Bandcamp

log = logging.getLogger("bandcamp_download")


# --------------------------------------------------------------------------- #
# Small helpers
# --------------------------------------------------------------------------- #
def credentials():
    """(username, password) from the environment or local_config.json; either may be ''. Never logged."""
    user, pw = os.environ.get("BANDCAMP_USERNAME", ""), os.environ.get("BANDCAMP_PASSWORD", "")
    if (not user or not pw) and CONFIG_FILE.is_file():
        try:
            cfg = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        except ValueError:
            cfg = {}
        user = user or cfg.get("bandcamp_username", "")
        pw = pw or cfg.get("bandcamp_password", "")
    placeholder = lambda v: (not v) or v.startswith("YOUR_")  # noqa: E731
    return ("" if placeholder(user) else user), ("" if placeholder(pw) else pw)


def safe_name(s):
    return re.sub(r'[/:\\?*"<>|]+', "_", s or "").strip(" .") or "untitled"


def data_blob(page_html):
    """The JSON Bandcamp embeds in <div id="pagedata" data-blob="...">, or {}."""
    m = re.search(r'id="pagedata"[^>]*?data-blob="([^"]*)"', page_html) or \
        re.search(r'data-blob="([^"]*)"[^>]*?id="pagedata"', page_html)
    if not m:
        return {}
    try:
        return json.loads(html.unescape(m.group(1)))
    except ValueError:
        return {}


def read_json(path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def write_json_atomic(path, obj):
    tmp = Path(str(path) + ".tmp")
    tmp.write_text(json.dumps(obj, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


# --------------------------------------------------------------------------- #
# Login
# --------------------------------------------------------------------------- #
def whoami(ctx):
    """The collection summary dict if this browser profile is logged in, else None."""
    try:
        r = ctx.request.get(SUMMARY_URL, timeout=30000)
        if r.status != 200:
            return None
        j = r.json()
    except Exception as e:  # noqa: BLE001  (network hiccup, not JSON, ...)
        log.debug("collection_summary failed: %s: %s", type(e).__name__, e)
        return None
    return j if isinstance(j, dict) and j.get("fan_id") else None


def interactive_login(ctx, timeout_s):
    """Fill the login form, then wait for the user to finish any captcha / e-mail code. Returns summary."""
    user, pw = credentials()
    page = ctx.new_page()
    page.goto(LOGIN_URL, wait_until="domcontentloaded", timeout=60000)
    page.wait_for_selector("#username-field", timeout=30000)
    if user and pw:
        page.fill("#username-field", user)
        page.fill("#password-field", pw)
        log.info("Credentials filled in from local_config.json; submitting the form ...")
        page.press("#password-field", "Enter")
    else:
        log.info("No bandcamp_username / bandcamp_password configured: type them into the browser window.")
    log.info("If Bandcamp shows a captcha or asks for an e-mail verification code, finish it in the "
             "browser window now. Waiting up to %d s for the login to complete ...", timeout_s)
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        info = whoami(ctx)
        if info:
            return info
        page.wait_for_timeout(3000)       # also lets the page and its scripts keep running
    return None


def open_session(pw, headless):
    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    return pw.chromium.launch_persistent_context(
        str(PROFILE_DIR), headless=headless, viewport={"width": 1100, "height": 800}, user_agent=USER_AGENT)


def ensure_login(pw, args):
    """Return a headless context that is logged in; open a visible window to log in first if needed."""
    ctx = open_session(pw, headless=True)
    info = whoami(ctx)
    if info:
        return ctx, info
    ctx.close()
    log.info("Not logged in to Bandcamp: opening a browser window to log in")
    ctx = open_session(pw, headless=False)
    info = interactive_login(ctx, args.login_timeout)
    ctx.close()
    if not info:
        sys.exit("Login did not complete in time. Run `bandcamp_download.py login` again (add --login-timeout N).")
    ctx = open_session(pw, headless=True)
    info = whoami(ctx)
    if not info:
        ctx.close()
        sys.exit("Logged in in the window, but the saved session is not valid in headless mode. "
                 "Run `bandcamp_download.py download --headed`.")
    return ctx, info


# --------------------------------------------------------------------------- #
# Collection
# --------------------------------------------------------------------------- #
def item_key(it):
    return f"{it.get('sale_item_type', '')}{it.get('sale_item_id', '')}"


def list_collection(ctx, summary):
    """Every collection item (dicts from Bandcamp) and {key: redownload url}."""
    fan_id = summary["fan_id"]
    cs = summary.get("collection_summary") or {}
    username = cs.get("username") or summary.get("username") or ""
    fan_url = cs.get("url") or (f"https://bandcamp.com/{username}" if username else "")
    items, redl, token, expected = {}, {}, None, None

    # First batch: embedded in the fan's collection page, which also gives the paging token.
    if fan_url:
        blob = data_blob(ctx.request.get(fan_url, timeout=60000).text())
        cd = blob.get("collection_data") or {}
        token, expected = cd.get("last_token"), cd.get("item_count")
        redl.update(cd.get("redownload_urls") or {})
        for it in ((blob.get("item_cache") or {}).get("collection") or {}).values():
            items[item_key(it)] = it
        log.info("Collection page: %s item(s) in total, first batch %d", expected, len(items))
    if not token:
        token = f"{int(time.time()) + 600}:0:a::"      # fallback: start from 'now'
        log.warning("No paging token on the collection page; starting from the newest item")

    more = True
    while more:
        r = ctx.request.post(ITEMS_URL, data={"fan_id": fan_id, "older_than_token": token, "count": 100},
                             timeout=60000)
        if r.status != 200:
            raise RuntimeError(f"collection_items HTTP {r.status}")
        j = r.json()
        for it in j.get("items") or []:
            items[item_key(it)] = it
        redl.update(j.get("redownload_urls") or {})
        token, more = j.get("last_token"), bool(j.get("more_available"))
        log.info("   ... %d item(s) so far", len(items))
        time.sleep(0.5)
    return list(items.values()), redl


def write_purchases_tsv(out, items, redl):
    cols = ["key", "artist", "title", "type", "purchased", "has_download", "item_url"]
    with (out / "purchases.tsv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, delimiter="\t", lineterminator="\n")
        w.writerow(cols)
        for it in items:
            k = item_key(it)
            w.writerow([k, it.get("band_name", ""), it.get("item_title", ""), it.get("item_type", ""),
                        it.get("purchased", ""), "yes" if k in redl else "no", it.get("item_url", "")])


# --------------------------------------------------------------------------- #
# Download
# --------------------------------------------------------------------------- #
def choose_format(downloads, preference):
    """The first format in `preference` that this item offers -> (name, info) or (None, None)."""
    for fmt in preference:
        if fmt in downloads and (downloads[fmt] or {}).get("url"):
            return fmt, downloads[fmt]
    return None, None


def resolve_download_url(ctx, url):
    """Bandcamp prepares the file on demand: /statdownload/ answers with the final URL (or a retry URL)."""
    stat = url.replace("/download/", "/statdownload/", 1)
    stat += ("&" if "?" in stat else "?") + f".vrs=1&.rand={random.randint(10**9, 10**10 - 1)}"
    for _ in range(60):                                  # up to ~3 minutes of "preparing your download"
        try:
            j = ctx.request.get(stat, timeout=60000).json()
        except Exception as e:  # noqa: BLE001
            log.debug("statdownload not JSON (%s); using the direct URL", type(e).__name__)
            return url
        if j.get("result") == "ok" and j.get("download_url"):
            return j["download_url"]
        if j.get("result") == "err":
            raise RuntimeError(f"Bandcamp refused the download: {j.get('errortype') or j}")
        if j.get("retry_url"):
            stat = j["retry_url"]
        time.sleep(3)
    raise RuntimeError("Bandcamp did not finish preparing the download in time")


def stream_to(url, part):
    """Download url to the file `part`; returns the file name the server suggests ('' if none)."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=120) as resp, open(part, "wb") as fh:
        cd = resp.headers.get("Content-Disposition", "")
        total = int(resp.headers.get("Content-Length") or 0)
        done, last = 0, time.time()
        while True:
            chunk = resp.read(1 << 20)
            if not chunk:
                break
            fh.write(chunk)
            done += len(chunk)
            if total and time.time() - last > 20:
                log.info("      %.0f%% of %.0f MB", 100 * done / total, total / 1e6)
                last = time.time()
        if total and done != total:
            raise RuntimeError(f"incomplete download: {done} of {total} bytes")
    m = re.search(r"filename\*?=(?:UTF-8'')?\"?([^\";]+)\"?", cd)
    return urllib.parse.unquote(m.group(1)) if m else ""


def download_item(ctx, it, redownload_url, args, out):
    """Download one item. Returns (format name, path) or raises."""
    page_html = ctx.request.get(redownload_url, timeout=60000).text()
    digital = (data_blob(page_html).get("digital_items")) or []
    if not digital:
        raise RuntimeError("download page has no digital_items (no digital download for this purchase?)")
    artist, title = safe_name(it.get("band_name")), safe_name(it.get("item_title"))
    results = []
    for d in digital:
        fmt, info = choose_format(d.get("downloads") or {}, args.formats)
        if not fmt:
            raise RuntimeError("none of the wanted formats is offered; offered: "
                               + ", ".join(sorted((d.get("downloads") or {}).keys())))
        size = info.get("size_mb", "?")
        is_album = (d.get("type") or it.get("item_type") or "a")[:1] in ("a", "p") and \
            d.get("download_type", "a") != "t"
        dest_dir = out / artist / title if is_album else out / artist
        if args.dry_run:
            log.info("   WOULD DOWNLOAD %s (%s MB) -> %s", fmt, size, dest_dir)
            results.append((fmt, dest_dir))
            continue
        dest_dir.mkdir(parents=True, exist_ok=True)
        log.info("   downloading %s (%s MB) ...", fmt, size)
        url = resolve_download_url(ctx, info["url"])
        part = dest_dir / f".{title}.{fmt}.part"
        try:
            name = stream_to(url, part)
            if zipfile.is_zipfile(part):
                with zipfile.ZipFile(part) as z:
                    bad = z.testzip()
                    if bad:
                        raise RuntimeError(f"corrupt zip member {bad}")
                    z.extractall(dest_dir)       # extractall strips absolute paths and '..'
                    n = len([m for m in z.namelist() if not m.endswith("/")])
                if args.keep_zip:
                    part.replace(dest_dir / (name or f"{title}.zip"))
                else:
                    part.unlink()
                log.info("   extracted %d file(s) into %s", n, dest_dir)
                results.append((fmt, dest_dir))
            else:
                target = dest_dir / safe_name(name or f"{artist} - {title}{EXT.get(fmt, '')}")
                if target.exists() and not args.force:
                    part.unlink()
                    log.info("   exists, kept: %s", target)
                else:
                    part.replace(target)
                    log.info("   saved %s", target)
                results.append((fmt, target))
        finally:
            part.unlink(missing_ok=True)
    return results[0]


def cmd_login(args):
    with sync_playwright() as pw:
        ctx = open_session(pw, headless=False)
        info = whoami(ctx) or interactive_login(ctx, args.login_timeout)
        ctx.close()
    if not info:
        sys.exit("Login did not complete in time.")
    log.info("Logged in to Bandcamp (fan id %s). The session is saved in %s", info["fan_id"], PROFILE_DIR)
    return 0


def cmd_download(args):
    out = args.out
    with sync_playwright() as pw:
        if args.headed:
            ctx = open_session(pw, headless=False)
            info = whoami(ctx) or interactive_login(ctx, args.login_timeout)
            if not info:
                sys.exit("Login did not complete in time.")
        else:
            ctx, info = ensure_login(pw, args)
        try:
            log.info("Logged in (fan id %s). Reading the collection ...", info["fan_id"])
            items, redl = list_collection(ctx, info)
            buyable = [it for it in items if item_key(it) in redl]
            log.info("%d collection item(s), %d with a download link (purchases/gifts); %d without "
                     "(not purchased on this account, or no digital download)",
                     len(items), len(buyable), len(items) - len(buyable))
            if not args.dry_run:
                out.mkdir(parents=True, exist_ok=True)
                write_purchases_tsv(out, items, redl)
            state_path = out / STATE_NAME
            state = read_json(state_path, {})
            todo = buyable[: args.limit] if args.limit else buyable

            n_ok = n_skip = n_fail = 0
            for i, it in enumerate(todo, 1):
                key, label = item_key(it), f"{it.get('band_name', '?')} - {it.get('item_title', '?')}"
                done = state.get(key)
                if done and Path(done.get("path", "")).exists() and not args.force and not args.dry_run:
                    n_skip += 1
                    log.info("[%d/%d] SKIP (already downloaded): %s", i, len(todo), label)
                    continue
                log.info("[%d/%d] %s", i, len(todo), label)
                try:
                    fmt, path = download_item(ctx, it, redl[key], args, out)
                except Exception as e:  # noqa: BLE001  (one bad item must not stop the run)
                    n_fail += 1
                    log.info("   FAILED: %s: %s", type(e).__name__, e)
                    time.sleep(REQUEST_DELAY_S)
                    continue
                n_ok += 1
                if not args.dry_run:
                    state[key] = {"artist": it.get("band_name", ""), "title": it.get("item_title", ""),
                                  "format": fmt, "path": str(path),
                                  "downloaded_at": datetime.now().isoformat(timespec="seconds")}
                    write_json_atomic(state_path, state)       # after every item: safe to interrupt
                time.sleep(REQUEST_DELAY_S)
            log.info("SUMMARY: purchases=%d %s=%d skipped_already_done=%d failed=%d  -> %s",
                     len(todo), "would_download" if args.dry_run else "downloaded", n_ok, n_skip, n_fail, out)
            return 1 if n_fail else 0
        finally:
            ctx.close()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--log-file", type=Path, default=None,
                    help="log file (default: bandcamp_download_<timestamp>.log next to this script)")
    ap.add_argument("-v", "--verbose", action="store_true", help="debug logging (never prints credentials)")
    ap.add_argument("--login-timeout", type=int, default=300,
                    help="seconds to wait for you to finish the captcha / e-mail code (default %(default)s)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("login", help="log in (visible window) and save the session")
    d = sub.add_parser("download", help="download every purchase")
    d.add_argument("--out", type=Path, default=DEFAULT_OUT, help="output folder (default %(default)s)")
    d.add_argument("--format", dest="formats", default=",".join(DEFAULT_FORMATS),
                   help="comma-separated format preference, best first (default %(default)s)")
    d.add_argument("--limit", type=int, default=0, help="only the first N purchases (newest first)")
    d.add_argument("--dry-run", action="store_true", help="list purchases and the chosen format; download nothing")
    d.add_argument("-f", "--force", action="store_true", help="redo items that are already downloaded")
    d.add_argument("--keep-zip", action="store_true", help="keep the album zip after extracting it")
    d.add_argument("--headed", action="store_true", help="use a visible browser window for the whole run")
    args = ap.parse_args()
    if args.cmd == "download":
        args.formats = [f.strip() for f in args.formats.split(",") if f.strip()]

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_file = args.log_file or HERE / f"bandcamp_download_{stamp}.log"
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(message)s",
                        handlers=[logging.StreamHandler(sys.stdout), logging.FileHandler(log_file)])
    logging.getLogger("asyncio").setLevel(logging.WARNING)
    log.info("Log file: %s%s", log_file, "  (DRY RUN)" if getattr(args, "dry_run", False) else "")
    return cmd_login(args) if args.cmd == "login" else cmd_download(args)


if __name__ == "__main__":
    sys.exit(main())
