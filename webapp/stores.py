from __future__ import annotations

import secrets
import threading
import time
from dataclasses import dataclass

from bot.models import ExtractedMedia


@dataclass(slots=True)
class MediaSession:
    media: ExtractedMedia
    expires_at: float


@dataclass(frozen=True, slots=True)
class DownloadTicket:
    session_token: str
    option_key: str
    expires_at: float


class SessionStore:
    def __init__(self, ttl_seconds: int, max_entries: int) -> None:
        self._ttl_seconds = ttl_seconds
        self._max_entries = max_entries
        self._items: dict[str, MediaSession] = {}
        self._lock = threading.Lock()

    def put(self, media: ExtractedMedia) -> str:
        with self._lock:
            self._cleanup_locked()
            while len(self._items) >= self._max_entries:
                oldest = min(self._items, key=lambda key: self._items[key].expires_at)
                self._items.pop(oldest, None)
            token = secrets.token_urlsafe(24)
            self._items[token] = MediaSession(media, time.monotonic() + self._ttl_seconds)
            return token

    def get(self, token: str) -> ExtractedMedia | None:
        with self._lock:
            self._cleanup_locked()
            session = self._items.get(token)
            if session is None:
                return None
            session.expires_at = time.monotonic() + self._ttl_seconds
            return session.media

    def _cleanup_locked(self) -> None:
        now = time.monotonic()
        expired = [key for key, value in self._items.items() if value.expires_at <= now]
        for key in expired:
            self._items.pop(key, None)


class TicketStore:
    def __init__(self, ttl_seconds: int, max_entries: int) -> None:
        self._ttl_seconds = ttl_seconds
        self._max_entries = max_entries
        self._items: dict[str, DownloadTicket] = {}
        self._lock = threading.Lock()

    def issue(self, session_token: str, option_key: str) -> str:
        with self._lock:
            self._cleanup_locked()
            while len(self._items) >= self._max_entries:
                oldest = min(self._items, key=lambda key: self._items[key].expires_at)
                self._items.pop(oldest, None)
            token = secrets.token_urlsafe(32)
            self._items[token] = DownloadTicket(
                session_token=session_token,
                option_key=option_key,
                expires_at=time.monotonic() + self._ttl_seconds,
            )
            return token

    def consume(self, token: str) -> DownloadTicket | None:
        with self._lock:
            self._cleanup_locked()
            return self._items.pop(token, None)

    def _cleanup_locked(self) -> None:
        now = time.monotonic()
        expired = [key for key, value in self._items.items() if value.expires_at <= now]
        for key in expired:
            self._items.pop(key, None)
