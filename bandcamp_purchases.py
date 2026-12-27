#!/usr/bin/env python3
"""Log in to Bandcamp and download every purchase of your fan account as AIFF.

One command does everything: open a visible Chromium window (Bandcamp blocks headless browsers and
shows a reCAPTCHA on the login form), log in, list the whole collection, then for each purchase
that has a download link fetch the "AIFF" ("aiff-lossless") version into

  /Users/$USER/Music/bandcamp_purchases/<Artist> - <Title>/<audio files>

Albums arrive as a zip from Bandcamp and are extracted (flat, no path tricks); single tracks arrive
as one file. Only your own purchases are touched; nothing is bought.

Login: credentials come from local_config.json (bandcamp_username / bandcamp_password, git-ignored)
and are never printed or logged. You solve the captcha (and a 2FA code, if your account has one) in the
window the FIRST time; the session is then kept in .bandcamp_profile/ (git-ignored), so later runs
log in by themselves.

Safe to re-run: an item whose folder has a ".complete" marker is skipped; existing files are never
overwritten without -f/--force. Progress is recorded in <out>/manifest.tsv.

Usage:
  python3 bandcamp_purchases.py --dry-run             # log in, list what would be downloaded; no downloads
  python3 bandcamp_purchases.py --limit 1             # try ONE purchase first
  python3 bandcamp_purchases.py                       # everything
  python3 bandcamp_purchases.py --only "Recondite"    # purchases whose artist or title contains the text
  python3 bandcamp_purchases.py -f --only "Sultry"    # redo one, overwriting existing files
Needs: python3 -m pip install playwright && python3 -m playwright install chromium; ffprobe (optional,
used to check that every downloaded file really is AIFF).
"""

import argparse
import csv
import json
import logging
import re
import shutil
import subprocess
import sys
import time
import urllib.parse
import urllib.request
import zipfile
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import apple_music_library_fix as amf   # noqa: E402  (MUSIC_ROOT)
import bandcamp_fetch_missing as bc   # noqa: E402  (credentials, browser profile, goto, collection query)

DEFAULT_OUT = amf.MUSIC_ROOT / "bandcamp_purchases"      # /Users/<current user>/Music/bandcamp_purchases
DEFAULT_FORMAT = "aiff-lossless"               # Bandcamp's key for AIFF
MANIFEST_NAME = "manifest.tsv"
MANIFEST_COLS = ["key", "artist", "title", "type", "purchased", "status", "folder", "files", "note"]
COMPLETE_MARKER = ".complete"
USER_AGENT = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/130.0 Safari/537.36")

log = logging.getLogger("bandcamp_purchases")


class NoFormat(Exception):
    """The purchase has no download in the wanted format."""


class Expired(Exception):
    """Bandcamp says the download link has expired (it then asks for the purchase e-mail address)."""


# --------------------------------------------------------------------------- #
# Small helpers
# --------------------------------------------------------------------------- #
def safe_name(text, limit=120):
    """File/folder name without characters macOS or the shell dislike."""
    name = re.sub(r'[/:\\?*"<>|\x00-\x1f]+', "_", str(text)).strip(" .")
    return (name[:limit].rstrip(" .")) or "untitled"


def safe_file_name(name, limit=200):
    """Like safe_name, but when the name is too long it shortens the STEM and keeps the extension
    (cutting the whole name used to chop off '.aiff'). 200 characters leaves room for macOS's 255-byte
    limit even with non-ASCII characters and the '.part' suffix."""
    p = Path(str(name))
    suffix = re.sub(r'[/:\\?*"<>|\x00-\x1f]+', "_", p.suffix)
    stem = safe_name(p.stem, limit=max(10, limit - len(suffix)))
    return stem + suffix


def filename_from_disposition(header):
    m = re.search(r"filename\*=UTF-8''([^;]+)", header or "", re.I)
    if m:
        return urllib.parse.unquote(m.group(1).strip().strip('"'))
    m = re.search(r'filename="?([^";]+)"?', header or "", re.I)
    return urllib.parse.unquote(m.group(1).strip()) if m else ""


def codec_of(path):
    res = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries",
                          "stream=codec_name", "-of", "default=nw=1:nk=1", str(path)],
                         capture_output=True, text=True)
    return res.stdout.strip()


def cookie_header(ctx):
    return "; ".join(f"{c['name']}={c['value']}" for c in ctx.cookies() if c["domain"].endswith("bandcamp.com"))


def read_manifest(path):
    if not path.is_file():
        return {}
    with path.open(encoding="utf-8", newline="") as fh:
        return {r["key"]: r for r in csv.DictReader(fh, delimiter="\t")}


def write_manifest(path, rows):
    tmp = path.with_name(path.name + ".part")
    with tmp.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, delimiter="\t", lineterminator="\n")
        w.writerow(MANIFEST_COLS)
        for r in rows.values():
            w.writerow([r.get(c, "") for c in MANIFEST_COLS])
    tmp.replace(path)


# --------------------------------------------------------------------------- #
# Login and collection
# --------------------------------------------------------------------------- #
def ensure_login(page, wait_minutes):
    """Return the logged-in fan ({fan_id, username}); logs in (you solve the captcha) if needed."""
    summary = bc.fan_summary(page)
    if summary:
        log.info("Already logged in as %s (fan_id %s)", summary["username"], summary["fan_id"])
        return summary
    if bc.session_cookies():
        log.warning("The session cookie in local_config.json was not accepted (expired, or Bandcamp needs "
                    "another cookie too). Falling back to the login form.")

    user, password = bc.credentials()
    bc.goto(page, bc.LOGIN_URL)
    try:
        page.click("button:has-text('Accept necessary only')", timeout=3000)       # cookie banner
    except Exception:
        pass
    page.fill("#username-field", user)
    page.fill("#password-field", password)
    page.click("button[type=submit]:has-text('Log in')")
    log.info(">>> In the Chromium window: solve the captcha (and enter the 2FA code if asked). "
             "Waiting up to %d minutes ...", wait_minutes)
    deadline = time.time() + wait_minutes * 60
    while time.time() < deadline:
        page.wait_for_timeout(3000)
        summary = bc.fan_summary_here(page)         # Bandcamp itself says when the login worked
        if summary:
            log.info("LOGIN OK: %s (fan_id %s)", summary["username"], summary["fan_id"])
            return summary
    # Timed out: leave evidence of what the page showed (a captcha, a wrong-password message, 2FA ...).
    shot = HERE / "bandcamp_login_failed.png"
    try:
        page.screenshot(path=str(shot))
        text = " | ".join(page.inner_text("body").split())[:300]
        log.warning("Login did not complete. Screenshot: %s", shot)
        log.warning("Page text: %s", text)
    except Exception as e:
        log.warning("Login did not complete (could not capture the page: %s)", e)
    return None


def list_purchases(page, fan):
    """Whole fan collection -> [{key, artist, title, type, page, purchased, url}] (url '' = no download link)."""
    log.info("Reading the collection of %s ...", fan["username"])
    data = page.evaluate(bc.COLLECTION_JS, fan["fan_id"])
    (bc.STATE_DIR).mkdir(parents=True, exist_ok=True)
    (bc.STATE_DIR / "collection.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    redownload = data["redownload"]
    items = []
    for it in data["items"]:
        key = f"{it.get('sale_item_type', '')}{it.get('sale_item_id', '')}"
        items.append({"key": key, "artist": it.get("band_name") or "", "title": it.get("item_title") or "",
                      "type": it.get("item_type") or "", "page": it.get("item_url") or "",
                      "purchased": it.get("purchased") or "", "url": redownload.get(key, "")})
    taken = set()
    for it in items:                                   # one folder per purchase; clashes get the key appended
        folder = safe_name(f"{it['artist']} - {it['title']}" if it["artist"] else it["title"])
        if folder.casefold() in taken:
            folder = safe_name(f"{folder} [{it['key']}]")
        taken.add(folder.casefold())
        it["folder"] = folder
    return items


# --------------------------------------------------------------------------- #
# Downloading
# --------------------------------------------------------------------------- #
def download_page_items(page, url):
    """Open a Bandcamp download page; return its digital items ([{title, artist, downloads{fmt: {url}}}])."""
    bc.goto(page, url)
    page.wait_for_timeout(1500)
    raw = None
    el = page.query_selector("#pagedata")
    if el:
        raw = el.get_attribute("data-blob")
    if not raw:
        import html
        m = re.search(r'id="pagedata"[^>]*data-blob="([^"]+)"', page.content())
        raw = html.unescape(m.group(1)) if m else None
    if not raw:
        raise RuntimeError("download page has no data (session expired, or Bandcamp changed the page)")
    blob = json.loads(raw)
    items = blob.get("digital_items") or blob.get("download_items") or []
    if not items:
        raise RuntimeError("download page lists no digital items")
    return items


def resolve_download_url(ctx, url):
    """Bandcamp prepares the file on request: ask the 'statdownload' endpoint until it hands out the real URL."""
    stat = url.replace("/download/", "/statdownload/")
    stat += ("&" if "?" in stat else "?") + f".vrs=1&.rand={int(time.time() * 1000)}"
    def absolute(u):
        return u if u.startswith("http") else "https://" + u.lstrip("/")

    for attempt in range(1, 31):
        resp = ctx.request.get(stat, timeout=60000)
        text = resp.text()
        # The answer is JavaScript: "Downloads.statResult( {...} )"; plain JSON is accepted too.
        m = re.search(r"statResult\(\s*(\{.*\})\s*\)", text, re.S)
        try:
            data = json.loads(m.group(1) if m else text)
        except ValueError:
            data = {}
        if data.get("errortype") == "ExpirationError":
            raise Expired("download link expired")
        if data.get("download_url"):
            return absolute(data["download_url"])
        if data.get("retry_url"):
            stat = absolute(data["retry_url"])
            log.info("      Bandcamp is preparing the file (attempt %d) ...", attempt)
            time.sleep(4)
            continue
        if data.get("result") == "err" or data.get("errortype"):
            raise RuntimeError(f"Bandcamp refused the download: {data.get('message') or data.get('errortype')}")
        log.info("      unexpected statdownload answer (HTTP %s); using the original link", resp.status)
        return url
    raise RuntimeError("Bandcamp did not finish preparing the file")


def stream_download(url, part, cookies, label):
    """Stream url into part (a file), return the file name Bandcamp suggests. Retries on network errors."""
    part.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(1, 4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Cookie": cookies,
                                                       "Referer": "https://bandcamp.com/"})
            with urllib.request.urlopen(req, timeout=120) as resp, part.open("wb") as out:
                if "text/html" in (resp.headers.get("Content-Type") or ""):
                    raise RuntimeError("got a web page instead of a file (link expired, or not logged in)")
                total = int(resp.headers.get("Content-Length") or 0)
                got, last = 0, time.time()
                while True:
                    chunk = resp.read(1 << 20)
                    if not chunk:
                        break
                    out.write(chunk)
                    got += len(chunk)
                    if time.time() - last > 20:
                        log.info("      %s: %.0f MB%s", label, got / 1e6,
                                 f" of {total / 1e6:.0f} MB" if total else "")
                        last = time.time()
                if total and got != total:
                    raise OSError(f"incomplete download: {got} of {total} bytes")
                return filename_from_disposition(resp.headers.get("Content-Disposition"))
        except (OSError, urllib.error.URLError) as e:
            part.unlink(missing_ok=True)
            if attempt == 3:
                raise RuntimeError(f"download failed: {e}") from None
            log.info("      network problem (%s); retrying", e)
            time.sleep(5 * attempt)


def place_files(part, suggested, dest, force, fallback_name):
    """Zip -> extract flat into dest; anything else -> one file. Returns the list of written paths."""
    dest.mkdir(parents=True, exist_ok=True)
    written = []

    def put(name, opener):
        target = dest / safe_file_name(Path(name).name)
        if target.exists() and not force:
            log.info("      EXISTS (not overwritten, use -f): %s", target.name)
            return
        tmp = target.with_name(target.name + ".part")
        with opener() as src, tmp.open("wb") as out:
            shutil.copyfileobj(src, out)
        tmp.replace(target)
        written.append(target)

    if zipfile.is_zipfile(part):
        with zipfile.ZipFile(part) as z:
            bad = z.testzip()
            if bad:
                raise RuntimeError(f"zip is damaged (first bad member: {bad})")
            for info in z.infolist():
                name = Path(info.filename).name        # flatten: no directory components can escape dest
                if info.is_dir() or not name or name.startswith("."):
                    continue
                put(name, lambda info=info: z.open(info))
    else:
        put(suggested or fallback_name, lambda: part.open("rb"))
    return written


def check_aiff(files):
    """Names of audio files that are not really AIFF (needs ffprobe; [] if unavailable)."""
    if not shutil.which("ffprobe"):
        return []
    wrong = []
    for f in files:
        if f.suffix.lower() in (".jpg", ".jpeg", ".png", ".pdf", ".txt", ".gif"):
            continue
        if f.suffix.lower() not in (".aiff", ".aif") or not codec_of(f).startswith("pcm_"):
            wrong.append(f.name)
    return wrong


def process(page, ctx, it, args):
    """Download one purchase. Returns (status, files written, note)."""
    dest = args.out / it["folder"]
    if (dest / COMPLETE_MARKER).exists() and not args.force:
        return "DONE", [], "already downloaded"
    written = []
    for n, di in enumerate(download_page_items(page, it["url"]), 1):
        dl = (di.get("downloads") or {}).get(args.format)
        if not dl or not dl.get("url"):
            raise NoFormat("no %s download; Bandcamp offers: %s" % (args.format, ", ".join(sorted(di.get("downloads") or {})) or "nothing"))
        final = resolve_download_url(ctx, dl["url"])
        part = args.out / ".tmp" / f"{it['key']}_{n}.part"
        try:
            suggested = stream_download(final, part, cookie_header(ctx), it["folder"][:40])
            written += place_files(part, suggested, dest, args.force, f"{it['folder']}.aiff")
        finally:
            part.unlink(missing_ok=True)
    wrong = check_aiff(written)
    (dest / COMPLETE_MARKER).write_text(datetime.now().isoformat(timespec="seconds") + "\n", encoding="utf-8")
    if wrong:
        return "NOT AIFF", written, "not AIFF: " + "; ".join(wrong[:5])
    return "OK", written, ""


# --------------------------------------------------------------------------- #
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT, help="download folder (default %(default)s)")
    ap.add_argument("--format", default=DEFAULT_FORMAT, help="Bandcamp format key (default %(default)s)")
    ap.add_argument("--only", default="", help="only purchases whose artist or title contains this text")
    ap.add_argument("--limit", type=int, default=0, help="only the first N purchases that still need downloading")
    ap.add_argument("--dry-run", action="store_true", help="log in and list; download and write nothing")
    ap.add_argument("-f", "--force", action="store_true", help="download again and overwrite existing files")
    ap.add_argument("--delay", type=float, default=4.0, help="seconds between purchases (default %(default)s)")
    ap.add_argument("--wait-minutes", type=int, default=10, help="how long to wait for the captcha/2FA")
    ap.add_argument("--log-file", type=Path, default=None, help="log file (default: next to this script)")
    args = ap.parse_args()

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_file = args.log_file or HERE / f"bandcamp_purchases_{stamp}.log"
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s",
                        handlers=[logging.StreamHandler(sys.stdout), logging.FileHandler(log_file)])
    log.info("Log file: %s%s", log_file, "  (DRY RUN)" if args.dry_run else "")

    from playwright.sync_api import sync_playwright
    manifest_path = args.out / MANIFEST_NAME
    manifest = read_manifest(manifest_path)
    counts = {"OK": 0, "DONE": 0, "NOT AIFF": 0, "NO AIFF": 0, "FAILED": 0, "NO LINK": 0, "EXPIRED": 0}

    with sync_playwright() as pw:
        ctx = bc.open_context(pw)
        try:
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            fan = ensure_login(page, args.wait_minutes)
            if not fan:
                sys.exit("Not logged in (captcha/2FA not completed in time). Run again and solve it in the window.")
            items = list_purchases(page, fan)
            needle = args.only.casefold()
            if needle:
                items = [i for i in items if needle in i["artist"].casefold() or needle in i["title"].casefold()]
            n_link = sum(1 for i in items if i["url"])
            log.info("%d purchase(s)%s, %d with a download link, %d without (e.g. physical items)",
                     len(items), f" matching {args.only!r}" if needle else "", n_link, len(items) - n_link)

            todo = []
            for it in items:
                if not it["url"]:
                    counts["NO LINK"] += 1
                    manifest[it["key"]] = {**it, "status": "NO LINK", "files": "", "note": "no download link"}
                    continue
                if (args.out / it["folder"] / COMPLETE_MARKER).exists() and not args.force:
                    counts["DONE"] += 1
                    continue
                todo.append(it)
            if args.limit:
                todo = todo[: args.limit]
            log.info("%d to download, %d already complete", len(todo), counts["DONE"])

            if args.dry_run:
                for it in todo:
                    log.info("WOULD DOWNLOAD: %s - %s (%s, bought %s) -> %s", it["artist"], it["title"], it["type"],
                             it["purchased"], args.out / it["folder"])
                log.info("DRY RUN: nothing downloaded or written")
                return 0

            args.out.mkdir(parents=True, exist_ok=True)
            for n, it in enumerate(todo, 1):
                label = f"{it['artist']} - {it['title']}"
                log.info("[%d/%d] %s", n, len(todo), label)
                try:
                    status, files, note = process(page, ctx, it, args)
                except NoFormat as e:
                    status, files, note = "NO AIFF", [], str(e)
                except Expired:
                    status, files, note = "EXPIRED", [], "download link expired; skipped"
                except Exception as e:                      # one bad purchase must not stop the run
                    status, files, note = "FAILED", [], f"{type(e).__name__}: {e}"
                counts[status] = counts.get(status, 0) + 1
                log.info("      %s%s", status, f": {note}" if note else (f" ({len(files)} file(s))" if files else ""))
                manifest[it["key"]] = {**it, "status": status, "files": len(files), "note": note}
                write_manifest(manifest_path, manifest)
                time.sleep(args.delay)
            write_manifest(manifest_path, manifest)
        finally:
            ctx.close()

    shutil.rmtree(args.out / ".tmp", ignore_errors=True)
    log.info("SUMMARY: ok=%d already_done=%d expired_skipped=%d not_aiff=%d no_aiff_offered=%d failed=%d "
             "no_download_link=%d  (%s)", counts["OK"], counts["DONE"], counts["EXPIRED"], counts["NOT AIFF"],
             counts["NO AIFF"], counts["FAILED"], counts["NO LINK"], manifest_path)
    return 1 if (counts["FAILED"] or counts["NOT AIFF"]) else 0


if __name__ == "__main__":
    sys.exit(main())
