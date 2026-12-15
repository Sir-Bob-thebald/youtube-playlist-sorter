import unittest
from unittest.mock import Mock, patch
from playlist_sorter import core, watch_sync


class CleanupTests(unittest.TestCase):
    def setUp(self):
        self.api = Mock()
        self.api.channels.return_value.list.return_value.execute.return_value = {"items": [{"id": "mine"}]}
        self.api.playlistItems.return_value.insert.return_value.execute.return_value = {"id": "new"}
        self.members = {"dest": ["old", "new"], "other": []}
        def lookup(part, playlistId, **kwargs):
            items = [{"contentDetails": {"videoId": v}} for v in self.members[playlistId]]
            return Mock(execute=lambda: {"items": items if "contentDetails" in part else []})
        self.api.playlistItems.return_value.list.side_effect = lookup
        self.config = {"source_playlist_id": "WL", "processed_videos": ["old", "missing", "outside"],
                       "topic_playlists": {"art": "dest", "math": "other"}}
        self.clean = Mock(side_effect=lambda vids, *_: vids)
        self.videos = [{"id": "new", "title": "Art"}, {"id": "left", "title": "Unknown"}]
        for target, result in [("playlist_sorter.core.get_playlist_videos", self.videos),
                               ("playlist_sorter.core.save_config", None),
                               ("playlist_sorter.similarity.nearest", {})]:
            p = patch(target, return_value=result)
            p.start()
            self.addCleanup(p.stop)

    def sort(self, **kw):
        return core.sort_playlist(self.api, self.config, {"art": ["art"], "math": ["math"]},
                                  watch_ids=["new", "left", "old", "missing"], delay=0,
                                  watch_cleanup=self.clean, **kw)

    def test_only_verified_and_imported(self):
        preview = self.sort(dry_run=True)
        self.assertEqual(preview["watch_planned"], 2)
        self.clean.assert_not_called()
        self.api.playlistItems.return_value.insert.assert_not_called()
        result = self.sort()
        self.assertEqual(set(result["watch_removed"]), {"new", "old"})
        self.assertEqual(self.clean.call_args.args[1], "mine")
        self.assertNotIn("left", self.config["processed_videos"])
        self.api.playlistItems.return_value.delete.assert_not_called()

    def test_all_destinations_required(self):
        self.videos[0]["title"] = "Art and math"
        result = self.sort()
        self.assertEqual(result["watch_removed"], ["old"])
        self.assertTrue(result["watch_error"])

    def test_copy_only(self):
        self.sort(remove_from_source=False)
        self.clean.assert_not_called()

    def test_retry_after_browser_failure(self):
        self.clean.side_effect = RuntimeError("offline")
        self.assertTrue(self.sort()["watch_error"])
        self.videos.clear()
        self.clean.side_effect = lambda vids, *_: vids
        self.assertEqual(set(self.sort()["watch_removed"]), {"old", "new"})
        self.api.playlistItems.return_value.insert.assert_called_once()

    @patch.object(watch_sync, "_browser")
    def test_wrong_channel(self, browser):
        page = browser.return_value.__enter__.return_value
        page.url = "https://www.youtube.com/account_advanced"
        page.wait_for_function.side_effect = TimeoutError()
        with self.assertRaises(RuntimeError):
            watch_sync.remove(["abcdefghijk"], "UC" + "1"*22, lambda: False, print)
        page.locator.assert_not_called()
