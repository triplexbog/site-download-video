from __future__ import annotations

import secrets
import time

from bot.models import ExtractedMedia, StoredSession


class SessionStore:
    def __init__(self, ttl_minutes: int) -> None:
        self._ttl_seconds = ttl_minutes * 60
        self._sessions: dict[str, StoredSession] = {}

    def put(self, media: ExtractedMedia) -> StoredSession:
        self.cleanup()
        token = secrets.token_urlsafe(6)
        session = StoredSession(token=token, media=media)
        self._sessions[token] = session
        return session

    def get(self, token: str) -> StoredSession | None:
        self.cleanup()
        session = self._sessions.get(token)
        if session is None:
            return None
        session.touch()
        return session

    def cleanup(self) -> None:
        now = time.monotonic()
        expired = [
            token
            for token, session in self._sessions.items()
            if now - session.last_seen_at > self._ttl_seconds
        ]
        for token in expired:
            self._sessions.pop(token, None)
