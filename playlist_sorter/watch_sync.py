"""Load Watch Later from a dedicated browser profile controlled by the user."""

import os
import re
from contextlib import contextmanager
from pathlib import Path
import shutil
import subprocess
import sys
import time

from .watch_later import URL, VIDEO_ID


def profile_dir():
    return Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".local" / "share") / "PlaylistSorter" / "WatchLater"


def browser_path():
    if sys.platform == "win32":
        paths = [Path(os.environ[root]) / suffix
                 for suffix in ("Google/Chrome/Application/chrome.exe", "Microsoft/Edge/Application/msedge.exe")
                 for root in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA") if root in os.environ]
    elif sys.platform == "darwin":
        paths = [Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")]
    else:
        paths = [Path(path) for name in ("google-chrome", "chromium", "chromium-browser")
                 if (path := shutil.which(name))]
    for path in paths:
        if path.is_file():
            return str(path)
    raise RuntimeError("Install Chrome or use Import file to load Watch Later.")


def open_sign_in():
    # Let the user authenticate in a normal browser without an automation session.
    profile = profile_dir()
    profile.mkdir(mode=0o700, parents=True, exist_ok=True)
    subprocess.Popen([browser_path(), f"--user-data-dir={profile}", "--no-first-run",
                      "--no-default-browser-check", "--disable-background-mode", URL])


# Scope links to playlist rows. Sidebar, autoplay and recommendation links are unrelated.
_READ_ROWS = """() => {
    const list = document.querySelector('ytd-playlist-video-list-renderer');
    if (!list) return null;
    const rows = [...list.querySelectorAll('ytd-playlist-video-renderer')];
    const ids = rows.map(row => {
        for (const link of row.querySelectorAll('a[href]')) {
            const url = new URL(link.href, location.href);
            if (url.origin !== location.origin) continue;
            const playlist = url.searchParams.get('list');
            if (playlist && playlist !== 'WL') continue;
            if (url.pathname === '/watch' && url.searchParams.has('v'))
                return url.searchParams.get('v');
            if (url.pathname.startsWith('/shorts/')) return url.pathname.split('/')[2];
        }
    }).filter(Boolean);
    const more = list.querySelector('ytd-continuation-item-renderer');
    (more || rows[rows.length-1])?.scrollIntoView({block: 'center'});
    const empty = list.querySelector('ytd-message-renderer')?.innerText.trim();
    return {ids, rows: rows.length, more: !!more, empty};
}"""


def collect(page, stopped=lambda: False):
    ids = {}
    previous = None
    stable = 0
    deadline = time.monotonic() + 25
    while not stopped():
        if page.url.split("#")[0].split("&")[0] != URL:
            raise RuntimeError("Open Connect Watch Later and sign in to YouTube again.")
        data = page.evaluate(_READ_ROWS)
        if data and not data["rows"] and not ids and not data["more"] and data.get("empty") in (
                "No videos in this playlist yet", "No videos in this playlist yet."):
            return []
        if data and data["rows"]:
            ids.update(dict.fromkeys(v for v in data["ids"] if VIDEO_ID.fullmatch(v)))
            state = (data["rows"], len(ids), data["more"])
            if state != previous:
                previous, stable = state, 0
                deadline = time.monotonic() + 20
            else:
                stable += 1
            if ids and not data["more"] and stable >= 3:
                return list(ids)
        if time.monotonic() > deadline:
            if ids:
                raise RuntimeError("Watch Later stopped loading. Retry Sync to avoid a partial import.")
            raise RuntimeError("No Watch Later videos found. Check the list and sign-in via Connect Watch Later.")
        page.wait_for_timeout(600)
    return []


@contextmanager
def _browser():
    from playwright.sync_api import Error, sync_playwright

    if not profile_dir().is_dir():
        raise RuntimeError("Click Connect Watch Later in the desktop app first.")
    try:
        with sync_playwright() as pw:
            context = pw.chromium.launch_persistent_context(
                str(profile_dir()), executable_path=browser_path(), headless=True,
                args=["--disable-background-mode"], timeout=20000)
            try:
                page = context.pages[0] if context.pages else context.new_page()
                yield page
            finally:
                context.close()
    except Error as exc:
        raise RuntimeError("Could not load Watch Later. Close the separate Watch Later browser "
                           "window, check your connection and retry Sync.") from exc


def sync(stopped=lambda: False):
    with _browser() as page:
        page.goto(URL, wait_until="domcontentloaded", timeout=45000)
        return collect(page, stopped)


def _check_channel(page, channel):
    page.goto("https://www.youtube.com/account_advanced", wait_until="domcontentloaded", timeout=45000)
    if not page.url.startswith("https://www.youtube.com/account_advanced"):
        raise RuntimeError("Reconnect Watch Later to verify the YouTube channel.")
    if not channel or not re.fullmatch(r"UC[\w-]{22}", channel):
        raise RuntimeError("Could not verify the sorter channel.")
    try:
        page.wait_for_function(
            "id => Array.from(document.querySelectorAll('input')).some(i => i.value === id)",
            arg=channel, timeout=10000)
    except Exception as exc:
        raise RuntimeError("Could not confirm the same YouTube channel. Check Connect Watch Later.") from exc


def _remove_row(page, vid):
    """Act only on the unique row for this video and the explicit Watch Later action."""
    if not VIDEO_ID.fullmatch(vid) or page.url.split("&")[0] != URL:
        raise RuntimeError("Could not verify the Watch Later video.")
    link = page.locator(
        f'a[href^="/watch?v={vid}&"], a[href="/watch?v={vid}"], '
        f'a[href^="/shorts/{vid}?"], a[href="/shorts/{vid}"]')
    row = page.locator("ytd-playlist-video-list-renderer ytd-playlist-video-renderer").filter(has=link)
    if row.count() != 1 or page.locator("ytd-menu-popup-renderer:visible").count():
        raise RuntimeError("Could not identify a unique Watch Later row.")
    row.locator("ytd-menu-renderer button").click(timeout=5000)
    popup = page.locator("ytd-menu-popup-renderer:visible")
    popup.get_by_text(re.compile(r"^\s*Remove from Watch later\s*$", re.I)).click(timeout=5000)
    row.wait_for(state="detached", timeout=8000)
    popup.wait_for(state="hidden", timeout=5000)


def remove(ids, channel, stopped, log):
    """Remove confirmed copies only. Never replay a click after an uncertain result."""
    with _browser() as page:
        _check_channel(page, channel)
        page.goto(URL + "&hl=en", wait_until="domcontentloaded", timeout=45000)
        current = collect(page, stopped)
        wanted = set(ids)
        targets = [vid for vid in current if vid in wanted]
        clicked = []
        for vid in reversed(targets):
            if stopped():
                break
            _remove_row(page, vid)
            clicked.append(vid)
            log(f"Removing sorted videos from Watch Later ({len(clicked)}/{len(targets)})")
            page.wait_for_timeout(450)
        if not clicked:
            return []
        page.reload(wait_until="domcontentloaded", timeout=45000)
        remaining = set(collect(page))
        return [vid for vid in clicked if vid not in remaining]
