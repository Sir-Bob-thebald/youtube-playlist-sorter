import tempfile
import unittest
from unittest.mock import patch

from playlist_sorter import watch_sync


class BrowserSyncTests(unittest.TestCase):
    def test_browser_pagination(self):
        from playwright.sync_api import sync_playwright
        try:
            browser = watch_sync.browser_path()
        except RuntimeError as exc:
            self.skipTest(str(exc))
        with tempfile.TemporaryDirectory() as profile, sync_playwright() as pw:
            context = pw.chromium.launch_persistent_context(profile, executable_path=browser, headless=True)
            try:
                page = context.pages[0]
                page.route("**/*", lambda route: route.fulfill(content_type="text/html", body="""
                    <a href="/watch?v=unsorted000">Recommendation</a>
                    <ytd-playlist-video-list-renderer>
                      <ytd-playlist-video-renderer>
                        <a href="/watch?v=abcdefghijk&list=WL">First</a>
                      </ytd-playlist-video-renderer>
                      <ytd-continuation-item-renderer></ytd-continuation-item-renderer>
                    </ytd-playlist-video-list-renderer>
                    <script>
                      setTimeout(() => {
                        document.querySelector('ytd-continuation-item-renderer').outerHTML =
                          '<ytd-playlist-video-renderer><a href="/shorts/12345678901">Next</a></ytd-playlist-video-renderer>';
                      }, 2100);
                    </script>"""))
                page.goto(watch_sync.URL)
                self.assertEqual(watch_sync.collect(page), ["abcdefghijk", "12345678901"])
                self.assertEqual(watch_sync.collect(page, lambda: True), [])
                page.set_content("""
                    <ytd-playlist-video-list-renderer>
                      <ytd-playlist-video-renderer>
                        <a href="/watch?v=abcdefghijk&list=WL">Keep</a>
                      </ytd-playlist-video-renderer>
                      <ytd-playlist-video-renderer id="target">
                        <a href="/watch?v=12345678901&list=WL">Sorted</a>
                        <ytd-menu-renderer>
                          <button onclick="document.querySelector('#popup').hidden=false">Menu</button>
                        </ytd-menu-renderer>
                      </ytd-playlist-video-renderer>
                    </ytd-playlist-video-list-renderer>
                    <ytd-menu-popup-renderer id="popup" hidden>
                      <button onclick="document.body.innerHTML=''">Remove from another playlist</button>
                      <button onclick="document.querySelector('#target').remove();this.parentNode.hidden=true">
                        Remove from Watch later
                      </button>
                    </ytd-menu-popup-renderer>""")
                watch_sync._remove_row(page, "12345678901")
                self.assertEqual(page.locator("ytd-playlist-video-renderer").all_inner_texts(), ["Keep"])
                with self.assertRaises(RuntimeError):
                    watch_sync._remove_row(page, "12345678901")
                page.goto("https://accounts.google.com/")
                with self.assertRaises(RuntimeError):
                    watch_sync.collect(page)
            finally:
                context.close()

    def test_incomplete_import(self):
        from unittest.mock import Mock
        page = Mock(url=watch_sync.URL)
        page.evaluate.return_value = {"rows": 1, "ids": ["abcdefghijk"], "more": True}
        with patch.object(watch_sync.time, "monotonic", side_effect=[0, 0, 25]):
            with self.assertRaisesRegex(RuntimeError, "partial"):
                watch_sync.collect(page)
