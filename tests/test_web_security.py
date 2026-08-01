from __future__ import annotations

import unittest

from bot.models import ExtractedMedia
from webapp.security import UnsafeUrlError, normalize_supported_url
from webapp.stores import SessionStore, TicketStore


class UrlPolicyTests(unittest.TestCase):
    def test_accepts_supported_https_url_and_strips_fragment(self) -> None:
        value = normalize_supported_url(
            "https://www.youtube.com/watch?v=abc#comments",
            ("youtube.com",),
        )
        self.assertEqual(value, "https://www.youtube.com/watch?v=abc")

    def test_rejects_lookalike_domain(self) -> None:
        with self.assertRaises(UnsafeUrlError):
            normalize_supported_url("https://youtube.com.example.test/video", ("youtube.com",))

    def test_rejects_credentials_ip_and_nonstandard_port(self) -> None:
        invalid = (
            "https://user:pass@youtube.com/watch?v=abc",
            "http://127.0.0.1/video",
            "https://youtube.com:8443/watch?v=abc",
        )
        for value in invalid:
            with self.subTest(value=value), self.assertRaises(UnsafeUrlError):
                normalize_supported_url(value, ("youtube.com", "127.0.0.1"))


class OneTimeStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.media = ExtractedMedia(
            source_url="https://youtube.com/watch?v=abc",
            webpage_url="https://youtube.com/watch?v=abc",
            source_name="YouTube",
            title="Test",
            duration=1,
            uploader=None,
            thumbnail_url=None,
            options=[],
        )

    def test_session_round_trip(self) -> None:
        store = SessionStore(ttl_seconds=60, max_entries=10)
        token = store.put(self.media)
        self.assertIs(store.get(token), self.media)

    def test_ticket_is_consumed_once(self) -> None:
        store = TicketStore(ttl_seconds=60, max_entries=10)
        token = store.issue("session-token-value", "v1080")
        self.assertIsNotNone(store.consume(token))
        self.assertIsNone(store.consume(token))


if __name__ == "__main__":
    unittest.main()
