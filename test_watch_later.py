import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from playlist_sorter import core, watch_later


class WatchLaterTests(unittest.TestCase):
    def test_links(self):
        page = """https://www.youtube.com/watch?v=other000000
        <a href="https://www.youtube.com/watch?v=abcdefghijk&amp;list=WL">video</a>
        https://www.youtube.com/watch?v=abcdefghijk&list=WL"""
        self.assertEqual(watch_later.parse_links(page), ["abcdefghijk"])
        self.assertEqual(watch_later.parse_links("https://youtu.be/12345678901"), ["12345678901"])

    def test_csv(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "Watch later.csv"
            path.write_text("Video ID,Time Added\nabcdefghijk,date\nabcdefghijk,date", encoding="utf-8-sig")
            self.assertEqual(watch_later.read_file(path), ["abcdefghijk"])

    @patch.object(core, "save_config")
    def test_sort(self, save):
        api = Mock()
        config = {"source_playlist_id": core.find_playlist([], "Watch Later"),
                  "topic_playlists": {"math": "dest"}}
        ids = [str(i).zfill(11) for i in range(52)]
        def batch(part, id):
            self.assertLessEqual(len(id.split(",")), 50)
            return Mock(execute=lambda: {"items": [{"id": vid, "snippet": {"title": "math"}}
                                                    for vid in reversed(id.split(","))]})
        api.videos.return_value.list.side_effect = batch
        api.playlistItems.return_value.list.return_value.execute.return_value = {"items": []}
        api.playlistItems.return_value.insert.return_value.execute.return_value = {"id": "copy"}
        def run(preview):
            return core.sort_playlist(api, config, {"math": ["math"]}, dry_run=preview,
                                      watch_ids=ids, delay=0, max_videos=1)
        self.assertEqual(run(True)["sorted"], 1)
        api.playlistItems.assert_not_called()
        save.assert_not_called()
        run(False)
        run(False)
        self.assertEqual(config["processed_videos"], ids[:2])
        self.assertEqual(api.playlistItems.return_value.insert.call_count, 2)
        api.playlistItems.return_value.delete.assert_not_called()
        self.assertEqual(api.playlistItems.return_value.list.call_count, 2)
