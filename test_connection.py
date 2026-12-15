import unittest
from unittest.mock import Mock, patch

from google.auth.exceptions import TransportError
from googleapiclient.http import HttpRequest

from playlist_sorter import core


@patch("playlist_sorter.core.time.sleep")
class ConnectionTests(unittest.TestCase):
    def request(self, method):
        return core.YouTubeRequest(Mock(), lambda *_: None, "https://example.invalid", method=method)

    def test_disconnect_then_success(self, sleep):
        request = self.request("GET")
        with patch.object(HttpRequest, "execute", side_effect=[
                ConnectionAbortedError(10053, "aborted"), ConnectionResetError(), {"items": []}]):
            self.assertEqual(request.execute(), {"items": []})
        self.assertEqual(request.http.close.call_count, 2)
        self.assertEqual(sleep.call_count, 2)

    def test_no_write_retries(self, sleep):
        for method in ("POST", "DELETE"):
            request = self.request(method)
            with patch.object(HttpRequest, "execute", side_effect=ConnectionAbortedError()) as send:
                with self.assertRaisesRegex(RuntimeError, "may have succeeded"):
                    request.execute()
                send.assert_called_once()
        sleep.assert_not_called()

    def test_network_failure_does_not_start_new_login(self, sleep):
        with patch.object(core.Credentials, "from_authorized_user_file") as load, \
                patch.object(core.google_auth_oauthlib.flow, "InstalledAppFlow") as login:
            load.return_value.refresh.side_effect = TransportError("offline")
            with self.assertRaisesRegex(RuntimeError, "three attempts"):
                core.get_authenticated_service("unused", token_file=__file__)
            self.assertEqual(load.return_value.refresh.call_count, 3)
            login.from_client_secrets_file.assert_not_called()
