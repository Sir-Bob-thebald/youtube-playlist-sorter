"""Read Watch Later links supplied by the user, without browser credentials."""

import csv
import html
import re
import sys
from urllib.parse import parse_qs, urlsplit

URL = "https://www.youtube.com/playlist?list=WL"
VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")


def parse_links(text):
    """Prefer WL links over unrelated recommendations on a copied page."""
    links, watch_later = {}, {}
    for url in re.findall(r"""https?://[^\s<>"']+""", html.unescape(text)):
        try:
            parts = urlsplit(url)
        except ValueError:
            continue
        query = parse_qs(parts.query)
        if parts.hostname == "youtu.be":
            vid = parts.path.strip("/")
        elif parts.hostname in ("youtube.com", "www.youtube.com", "m.youtube.com"):
            if parts.path == "/watch":
                vid = query.get("v", [""])[0]
            elif parts.path.startswith("/shorts/"):
                vid = parts.path[8:].strip("/")
            else:
                continue
        else:
            continue
        if VIDEO_ID.fullmatch(vid):
            if "WL" in query.get("list", []):
                watch_later[vid] = None
            elif "list" not in query:
                links[vid] = None
    return list(watch_later or links)


def read_file(path):
    with open(path, encoding="utf-8-sig", newline="") as stream:
        if str(path).lower().endswith(".csv"):
            return list(dict.fromkeys(row[0].strip() for row in csv.reader(stream)
                                      if row and VIDEO_ID.fullmatch(row[0].strip())))
        return parse_links(stream.read())


def clipboard_ids(window):
    # Browser selections contain URLs in HTML even when the plain text has only titles.
    if sys.platform == "win32":
        ids = parse_links(_windows_html())
        if ids:
            return ids
    return parse_links(window.clipboard_get())


def _windows_html():
    import ctypes as ct
    user = ct.WinDLL("user32")
    kernel = ct.WinDLL("kernel32")
    user.GetClipboardData.restype = ct.c_void_p
    kernel.GlobalLock.restype = ct.c_void_p
    kernel.GlobalSize.restype = ct.c_size_t
    fmt = user.RegisterClipboardFormatW("HTML Format")
    if not fmt or not user.IsClipboardFormatAvailable(fmt) or not user.OpenClipboard(None):
        return ""
    try:
        handle = ct.c_void_p(user.GetClipboardData(fmt))
        if handle.value:
            ptr = kernel.GlobalLock(handle)
            if ptr:
                try:
                    return ct.string_at(ptr, kernel.GlobalSize(handle)).decode("utf-8", "replace")
                finally:
                    kernel.GlobalUnlock(handle)
    finally:
        user.CloseClipboard()
    return ""
