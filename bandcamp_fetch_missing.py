#!/usr/bin/env python3
"""Find missing Music.app tracks among YOUR Bandcamp purchases and download them as AIFF.

Only your own purchased music is searched (the fan collection of the logged-in account);
nothing is bought and nothing is downloaded from other artists' pages. Bandcamp lets buyers
re-download purchases in several formats; this script asks for "aiff-lossless".

Bandcamp sits behind a browser check ("Client Challenge") and a reCAPTCHA on the login form,
so the script drives a real, visible Chromium window (Playwright) with a persistent profile
in .bandcamp_profile/ (git-ignored; it holds your session cookies). You solve the captcha
(and a 2FA code, if your account has one) ONCE in the `login` step; later steps reuse the
session. Credentials are read from local_config.json (keys bandcamp_username and
bandcamp_password, git-ignored) and are never printed or logged.

Steps (subcommands):
  login        open the window, fill in the credentials, wait for you to finish the captcha/2FA
  collection   list everything you have purchased -> <state dir>/collection.tsv (+ .json)

Usage:
  python3 bandcamp_fetch_missing.py login
  python3 bandcamp_fetch_missing.py collection
Needs: python3 -m pip install playwright && python3 -m playwright install chromium
"""

import argparse
import csv
import json
import logging
import sys
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
CONFIG_FILE = HERE / "local_config.json"          # git-ignored; see local_config.example.json
PROFILE_DIR = HERE / ".bandcamp_profile"          # git-ignored browser profile (session cookies)
STATE_DIR = PROFILE_DIR                            # collection cache lives with the session
LOGIN_URL = "https://bandcamp.com/login"
CHALLENGE_TITLE = "Client Challenge"               # Bandcamp's browser check page

log = logging.getLogger("bandcamp_fetch_missing")


def credentials():
    """(username, password) from the git-ignored local_config.json."""
    try:
        cfg = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        sys.exit(f"Missing {CONFIG_FILE}. Copy local_config.example.json to local_config.json "
                 "and fill in your own values.")
    user, pw = cfg.get("bandcamp_username"), cfg.get("bandcamp_password")
    if not user or not pw or user.startswith("YOUR_"):
        sys.exit("bandcamp_username / bandcamp_password are not set in local_config.json")
    return user, pw


def session_cookies():
    """Cookies from local_config.json that carry an existing browser login, so no captcha is needed.

    Keys (all optional, git-ignored file): bandcamp_identity_cookie (the value of the 'identity' cookie of
    bandcamp.com in your own browser) and bandcamp_extra_cookies (a {name: value} object for any other
    cookie Bandcamp needs, e.g. client_id or session). Values are never printed or logged.
    """
    try:
        cfg = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    cookies = {}
    if cfg.get("bandcamp_identity_cookie"):
        cookies["identity"] = cfg["bandcamp_identity_cookie"]
    cookies.update(cfg.get("bandcamp_extra_cookies") or {})
    return [{"name": k, "value": v, "domain": ".bandcamp.com", "path": "/", "secure": True, "httpOnly": k == "identity",
             "sameSite": "Lax"} for k, v in cookies.items() if v]


def open_context(pw, headless=False):
    """Persistent Chromium context. Headless is blocked by Bandcamp's client challenge."""
    ctx = pw.chromium.launch_persistent_context(str(PROFILE_DIR), headless=headless,
                                                viewport={"width": 1280, "height": 900})
    cookies = session_cookies()
    if cookies:
        ctx.add_cookies(cookies)
        log.info("Using %d session cookie(s) from local_config.json: %s", len(cookies),
                 ", ".join(c["name"] for c in cookies))
    return ctx


def wait_past_challenge(page, seconds=60):
    """Bandcamp shows a 'Client Challenge' interstitial first; a real browser passes it by itself."""
    deadline = time.time() + seconds
    while time.time() < deadline:
        if CHALLENGE_TITLE not in page.title():
            return True
        page.wait_for_timeout(2000)
    return False


def goto(page, url, attempts=4):
    """Open url. Bandcamp's browser check can redirect mid-load (net::ERR_ABORTED): wait and retry."""
    for attempt in range(1, attempts + 1):
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=60000)
        except Exception as e:                      # playwright Error / TimeoutError
            if attempt == attempts:
                raise
            log.info("Navigation to %s interrupted (%s); retrying", url, str(e).splitlines()[0][:80])
            page.wait_for_timeout(4000 * attempt)
            continue
        break
    if not wait_past_challenge(page):
        sys.exit(f"Stuck on Bandcamp's client challenge at {url}")


def fan_summary_here(page):
    """Ask Bandcamp (from the page that is open, no navigation) who is logged in: dict or None."""
    try:
        res = page.evaluate("""async () => {
            const r = await fetch('/api/fan/2/collection_summary', {credentials: 'include'});
            if (!r.ok) return null;
            return await r.json();
        }""")
    except Exception:          # page is mid-navigation
        return None
    if not res or not res.get("fan_id"):
        return None
    return {"fan_id": res["fan_id"], "username": (res.get("collection_summary") or {}).get("username", "")}


def fan_summary(page):
    """The logged-in fan's collection summary (fan_id, username) or None if not logged in."""
    goto(page, "https://bandcamp.com/")
    return fan_summary_here(page)


# --------------------------------------------------------------------------- #
def cmd_login(args):
    from playwright.sync_api import sync_playwright
    user, password = credentials()
    with sync_playwright() as pw:
        ctx = open_context(pw)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        summary = fan_summary(page)
        if summary and not args.force:
            log.info("Already logged in (fan_id %s, user %s); session kept in %s",
                     summary["fan_id"], summary["username"], PROFILE_DIR)
            ctx.close()
            return 0

        goto(page, LOGIN_URL)
        try:
            page.click("button:has-text('Accept necessary only')", timeout=3000)   # cookie banner
        except Exception:
            pass
        page.fill("#username-field", user)
        page.fill("#password-field", password)
        page.click("button[type=submit]:has-text('Log in')")
        log.info("Credentials submitted. In the Chromium window: solve the captcha / enter the 2FA code "
                 "if asked. Waiting up to %d minutes ...", args.wait_minutes)

        # Leaving /login is not proof of success (a failed captcha also changes the page), so wait until
        # Bandcamp itself says which fan is logged in.
        deadline = time.time() + args.wait_minutes * 60
        summary = None
        while time.time() < deadline and not summary:
            page.wait_for_timeout(3000)
            summary = fan_summary_here(page)
        ctx.close()
        if not summary:
            sys.exit("Bandcamp does not report a logged-in fan (captcha/2FA not completed in time?). "
                     "Run `login` again.")
        log.info("LOGIN OK: fan_id %s, user %s. Session saved in %s", summary["fan_id"],
                 summary["username"], PROFILE_DIR)
    return 0


# In-page pagination of the fan collection (same JSON API the Bandcamp website uses).
COLLECTION_JS = """async (fanId) => {
    const items = [], redownload = {};
    let token = Math.floor(Date.now() / 1000) + '::a::';
    while (true) {
        const r = await fetch('/api/fancollection/1/collection_items', {
            method: 'POST', credentials: 'include',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({fan_id: fanId, older_than_token: token, count: 100})
        });
        if (!r.ok) throw new Error('collection_items HTTP ' + r.status);
        const d = await r.json();
        for (const it of d.items) items.push(it);
        Object.assign(redownload, d.redownload_urls || {});
        if (!d.more_available || !d.last_token) break;
        token = d.last_token;
    }
    return {items, redownload};
}"""

TSV_COLS = ["sale_item_type", "sale_item_id", "item_type", "item_id", "band_name", "item_title",
            "album_title", "item_url", "purchased", "has_redownload"]


def cmd_collection(args):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        ctx = open_context(pw)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        summary = fan_summary(page)
        if not summary:
            ctx.close()
            sys.exit("Not logged in. Run: python3 bandcamp_fetch_missing.py login")
        log.info("Fetching the collection of fan %s (%s) ...", summary["fan_id"], summary["username"])
        data = page.evaluate(COLLECTION_JS, summary["fan_id"])
        ctx.close()

    items, redownload = data["items"], data["redownload"]
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    (STATE_DIR / "collection.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    with (STATE_DIR / "collection.tsv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, delimiter="\t", lineterminator="\n")
        w.writerow(TSV_COLS)
        for it in items:
            key = f"{it.get('sale_item_type', '')}{it.get('sale_item_id', '')}"
            w.writerow([it.get("sale_item_type", ""), it.get("sale_item_id", ""), it.get("item_type", ""),
                        it.get("item_id", ""), it.get("band_name", ""), it.get("item_title", ""),
                        it.get("album_title", ""), it.get("item_url", ""), it.get("purchased", ""),
                        "yes" if key in redownload else "no"])
    kinds = {}
    for it in items:
        kinds[it.get("item_type", "?")] = kinds.get(it.get("item_type", "?"), 0) + 1
    log.info("COLLECTION: %d item(s) %s, %d with a re-download link  (%s)", len(items), kinds,
             len(redownload), STATE_DIR / "collection.tsv")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--log-file", type=Path, default=None,
                    help="log file (default: bandcamp_fetch_<timestamp>.log next to this script)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    lg = sub.add_parser("login", help="log in once (you solve the captcha / 2FA in the window)")
    lg.add_argument("--wait-minutes", type=int, default=10, help="how long to wait for the captcha/2FA")
    lg.add_argument("-f", "--force", action="store_true", help="log in again even if a session exists")
    sub.add_parser("collection", help="list your purchases")
    args = ap.parse_args()

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_file = args.log_file or HERE / f"bandcamp_fetch_{stamp}.log"
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s",
                        handlers=[logging.StreamHandler(sys.stdout), logging.FileHandler(log_file)])
    log.info("Log file: %s", log_file)
    return {"login": cmd_login, "collection": cmd_collection}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
