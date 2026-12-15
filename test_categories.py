import unittest
from unittest.mock import Mock, patch

from playlist_sorter import core, similarity


class CategoryTests(unittest.TestCase):
    @unittest.skipUnless((similarity.MODEL_DIR / "model_quantized.onnx").is_file(),
                         "requires cached MiniLM")
    def test_local_similarity(self):
        examples = [{"id": "a", "title": "The greatest movie directors in Hollywood"},
                    {"id": "b", "title": "Solving quadratic equations with fractions"}]
        choices = similarity.nearest(examples, {"cinema": ["film", "screenplay"],
                                                "math": ["algebra", "calculus"]}, lambda: False)
        self.assertEqual(choices, {"a": "cinema", "b": "math"})

    def preview(self, n):
        videos = [{"id": str(i), "title": ["Film", "Movies", "Cinema"][i % 3] + f" review {i}"}
                  for i in range(n)]
        api = Mock()
        config = {"source_playlist_id": "WL", "topic_playlists": {"art": "dest"}}
        results = []
        with patch.object(core, "get_playlist_videos", return_value=videos):
            summary = core.sort_playlist(api, config, {"art": ["art"]}, dry_run=True,
                                         watch_ids=[v["id"] for v in videos],
                                         auto_create=core.DEFAULT_AUTO_CREATE,
                                         on_result=lambda v, t, a: results.append((t, a)))
        api.playlistItems.assert_not_called()
        api.playlists.assert_not_called()
        self.assertEqual(config["processed_videos"], [])
        return summary, results

    def test_nine(self):
        summary, results = self.preview(9)
        self.assertFalse(summary["new_topics"])
        self.assertEqual(results, [(["art"], "would copy (closest topic)")] * 9)

    def test_ten(self):
        summary, results = self.preview(10)
        self.assertEqual(summary["new_topics"][0]["title"], "Movies")
        self.assertEqual(results, [(["movies"], "would copy (new playlist)")] * 10)

    @patch("playlist_sorter.core.save_config")
    def test_fallback_insert(self, save):
        api = Mock()
        api.channels.return_value.list.return_value.execute.return_value = {"items": [{"id": "mine"}]}
        api.playlistItems.return_value.list.return_value.execute.return_value = {"items": []}
        api.playlistItems.return_value.insert.return_value.execute.return_value = {"id": "copy"}
        api.videos.return_value.list.return_value.execute.return_value = {
            "items": [{"id": "test", "snippet": {"title": "Cinema"}}]}
        config = {"source_playlist_id": "WL", "topic_playlists": {"art": "dest"}}
        core.sort_playlist(api, config, {"art": ["art"], "cinema": ["cinema"]},
                           watch_ids=["test"], delay=0)
        insert = api.playlistItems.return_value.insert
        self.assertEqual(insert.call_args.kwargs["body"]["snippet"]["playlistId"], "dest")
        self.assertEqual(config["processed_videos"], ["test"])
        api.playlistItems.return_value.delete.assert_not_called()
