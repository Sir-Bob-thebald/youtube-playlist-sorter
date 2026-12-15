"""Exercise successive sorts against a fake YouTube account with distinct item IDs."""
from copy import deepcopy
import json
import unittest
from unittest.mock import Mock, patch

from googleapiclient.errors import HttpError
from httplib2 import Response

from playlist_sorter import core


class ProvisionalTests(unittest.TestCase):
    def setUp(self):
        self.items = {}
        self.counter = 0
        self.api = Mock()
        self.channel = {"id": "mine"}
        self.api.channels.return_value.list.return_value.execute.return_value = {"items": [self.channel]}
        self.api.videos.return_value.list.side_effect = lambda id, part: Mock(execute=lambda: {"items": [
            {"id": v, "snippet": {"title": ["Film", "Cinema", "Movies"][int(v) % 3] + " review " + v}}
            for v in id.split(",")]})
        api = self.api.playlistItems.return_value
        api.list.side_effect = self.lookup
        api.insert.side_effect = self.insert
        api.delete.side_effect = lambda id: Mock(execute=lambda: self.items.pop(id))
        self.config = {"source_playlist_id": "WL", "topic_playlists": {"art": "art-id"}}
        self.topics = {"art": ["art"]}
        # Simulate a genuinely related provisional destination in the ownership tests.
        matcher = patch("playlist_sorter.similarity.nearest",
                        side_effect=lambda videos, *_: {v["id"]: "art" for v in videos})
        self.matcher = matcher.start()
        self.addCleanup(matcher.stop)
        self.fail_insert = False
        for name, effect in [("save_config", lambda c: json.dumps(c)),
                             ("save_topics", lambda t: self.topics.update(t)),
                             ("list_my_playlists", lambda api: []),
                             ("create_playlist", lambda api, title, description: title)]:
            p = patch.object(core, name, side_effect=effect)
            p.start()
            self.addCleanup(p.stop)

    def lookup(self, part, **kw):
        def execute():
            result = []
            for key, (pl, vid) in self.items.items():
                if key == kw.get("id") or (pl, vid) == (kw.get("playlistId"), kw.get("videoId")):
                    result.append({"id": key, "snippet": {"playlistId": pl, "resourceId": {"videoId": vid}}})
            return {"items": result}
        return Mock(execute=execute)

    def insert(self, part, body):
        def execute():
            if self.fail_insert:
                raise HttpError(Response({"status": "500"}), b"{}")
            self.counter += 1
            key = "app-" + str(self.counter)
            s = body["snippet"]
            self.items[key] = (s["playlistId"], s["resourceId"]["videoId"])
            return {"id": key}
        return Mock(execute=execute)

    def sort(self, ids, **kwargs):
        return core.sort_playlist(self.api, self.config, self.topics, delay=0,
                                  watch_ids=list(map(str, ids)), auto_create=core.DEFAULT_AUTO_CREATE, **kwargs)

    def test_nine_then_tenth(self):
        self.items["existing"] = ("art-id", "0")
        self.items["elsewhere"] = ("personal", "1")
        self.assertEqual(self.sort(range(9))["provisional"], 9)
        self.assertEqual(self.counter, 8)
        self.items["duplicate"] = ("art-id", "1")
        self.items.pop("app-2")
        self.items["replacement"] = ("art-id", "2")
        self.items["already-final"] = ("Movies", "3")
        self.config = json.loads(json.dumps(self.config))
        before = deepcopy((self.config, self.items))
        self.assertEqual(self.sort(range(9))["sorted"], 0)
        preview = self.sort([9], dry_run=True)
        self.assertEqual(preview["promoted"], 9)
        self.assertEqual((self.config, self.items), before)
        result = self.sort([9])
        self.assertEqual(result["sorted"], 10)
        self.assertEqual(result["promoted"], 9)
        self.assertEqual(self.config["provisional"]["mine"], {})
        self.assertEqual(sorted(v for pl, v in self.items.values() if pl == "Movies"), list("0123456789"))
        self.assertEqual({k for k, (p, _) in self.items.items() if p != "Movies"},
                         {"existing", "duplicate", "replacement", "elsewhere"})
        self.assertEqual(self.sort(range(10))["sorted"], 0)

    def test_retry_after_errors(self):
        self.sort(range(9))
        before = self.items.copy()
        self.fail_insert = True
        self.assertEqual(self.sort([9])["errors"], 10)
        self.assertEqual(before, self.items)
        self.fail_insert = False
        delete = self.api.playlistItems.return_value.delete
        saved = delete.side_effect
        delete.side_effect = HttpError(Response({"status": "500"}), b"{}")
        self.assertEqual(self.sort([9], max_videos=1)["errors"], 1)
        self.assertEqual(len(self.items), 10)
        delete.side_effect = saved
        self.assertEqual(self.sort([9])["promoted"], 9)
        self.assertEqual(len(self.items), 10)
        self.assertEqual(self.counter, 19)

    def test_other_channel_and_legacy_entries(self):
        self.config["processed_videos"] = ["100"]
        self.items["legacy"] = ("art-id", "100")
        self.sort(range(9))
        self.channel["id"] = "other"
        self.assertEqual(self.sort([9, 100])["promoted"], 0)
        self.assertEqual(len(self.config["provisional"]["mine"]), 9)
        self.assertIn("legacy", self.items)
        self.api.playlistItems.return_value.delete.assert_not_called()

    def test_fixed_threshold(self):
        self.assertEqual(core.new_playlist_threshold(500, 15), 10)

    def test_deferred_until_ten(self):
        self.matcher.side_effect = lambda *_: {}
        self.assertEqual(self.sort(range(9))["unmatched"], 9)
        self.assertFalse(self.config["processed_videos"])
        self.assertNotIn("provisional", self.config)
        self.api.playlistItems.assert_not_called()
        result = self.sort(range(10))
        self.assertEqual(result["sorted"], 10)
        self.assertEqual({pl for pl, vid in self.items.values()}, {"Movies"})
        self.api.playlistItems.return_value.delete.assert_not_called()

    def test_deferred_does_not_consume_limit(self):
        self.matcher.side_effect = lambda *_: {}
        with patch.object(core, "get_playlist_videos", return_value=[
                {"id": "0", "title": "Baking bread"}, {"id": "1", "title": "Art"}]):
            result = self.sort(range(2), max_videos=1)
        self.assertEqual((result["sorted"], result["unmatched"]), (1, 1))
        self.assertEqual(self.config["processed_videos"], ["1"])
        self.api.playlistItems.return_value.delete.assert_not_called()
