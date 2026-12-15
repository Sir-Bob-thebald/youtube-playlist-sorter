import unittest
from unittest.mock import Mock, patch

from playlist_sorter import core, similarity


class CategoryTests(unittest.TestCase):
    @unittest.skipUnless((similarity.MODEL_DIR / "model_quantized.onnx").is_file(),
                         "requires cached MiniLM")
    def test_local_similarity(self):
        examples = [{"id": "a", "title": "The greatest movie directors in Hollywood"},
                    {"id": "b", "title": "Advanced mathematics and differential equations"},
                    {"id": "c", "title": "Baking sourdough bread"}]
        choices = similarity.nearest(examples, {"cinema": ["film", "screenplay"],
                                                "math": ["algebra", "calculus"]}, lambda: False)
        self.assertEqual(choices, {"a": "cinema", "b": "math"})
        self.assertEqual(similarity.nearest(examples[2:], {"math": ["algebra"]}, lambda: False), {})

    def test_tied_topics_deferred(self):
        import numpy as np
        with patch.object(similarity, "_embed", side_effect=[np.eye(2), np.array([[.66, .64]])]):
            self.assertEqual(similarity.nearest([{"id": "a", "title": "Ambiguous"}],
                                               {"one": [], "two": []}, lambda: False), {})

    def test_incidental_description(self):
        video = {"title": "Bread recipes", "description": "Use code SAVE. https://example.com/code"}
        self.assertFalse(core.categorize_video(video, {"programming": ["code"]}))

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

    @patch.object(similarity, "nearest", return_value={})
    def test_nine(self, nearest):
        summary, results = self.preview(9)
        self.assertFalse(summary["new_topics"])
        self.assertEqual(results, [([], "no match")] * 9)
        self.assertEqual(summary["unmatched"], 9)

    def test_ten(self):
        summary, results = self.preview(10)
        self.assertEqual(summary["new_topics"][0]["title"], "Movies")
        self.assertEqual(results, [(["movies"], "would copy (new playlist)")] * 10)

    @patch.object(similarity, "nearest", return_value={"test": "art"})
    @patch("playlist_sorter.core.save_config")
    def test_fallback_insert(self, save, nearest):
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
