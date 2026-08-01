from __future__ import annotations

import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path


@dataclass(slots=True)
class NamedCount:
    name: str
    count: int


@dataclass(slots=True)
class AdminOverview:
    generated_at: datetime
    active_downloads_now: int
    total_users: int
    new_users_24h: int
    new_users_7d: int
    active_users_24h: int
    active_users_7d: int
    total_starts: int
    total_link_requests: int
    link_requests_24h: int
    successful_extractions: int
    failed_extractions: int
    downloads_started: int
    successful_downloads: int
    failed_downloads: int
    successful_downloads_24h: int
    video_downloads: int
    audio_downloads: int
    document_uploads: int
    total_bytes_sent: int
    average_file_size: int | None
    top_request_services: list[NamedCount]
    top_download_services: list[NamedCount]
    top_recent_download_services: list[NamedCount]
    top_errors: list[NamedCount]

    @property
    def download_success_rate(self) -> float:
        if not self.downloads_started:
            return 0.0
        return self.successful_downloads / self.downloads_started * 100

    @property
    def extraction_success_rate(self) -> float:
        total = self.successful_extractions + self.failed_extractions
        if not total:
            return 0.0
        return self.successful_extractions / total * 100


class StatsStore:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path.resolve()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def touch_user(
        self,
        user_id: int,
        username: str | None,
        first_name: str | None,
        last_name: str | None,
        chat_type: str | None,
    ) -> None:
        now = int(time.time())
        with self._connect() as connection:
            existing = connection.execute(
                "SELECT user_id FROM users WHERE user_id = ?",
                (user_id,),
            ).fetchone()
            if existing is None:
                connection.execute(
                    """
                    INSERT INTO users (
                        user_id,
                        username,
                        first_name,
                        last_name,
                        first_seen_at,
                        last_seen_at,
                        last_chat_type
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (user_id, username, first_name, last_name, now, now, chat_type),
                )
            else:
                connection.execute(
                    """
                    UPDATE users
                    SET username = ?,
                        first_name = ?,
                        last_name = ?,
                        last_seen_at = ?,
                        last_chat_type = ?
                    WHERE user_id = ?
                    """,
                    (username, first_name, last_name, now, chat_type, user_id),
                )

    def record_start(self, user_id: int, chat_id: int, chat_type: str | None) -> None:
        now = int(time.time())
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO start_events (user_id, chat_id, chat_type, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (user_id, chat_id, chat_type, now),
            )

    def record_link_request(self, user_id: int, chat_id: int, chat_type: str | None, url: str) -> int:
        now = int(time.time())
        with self._connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO link_requests (
                    user_id,
                    chat_id,
                    chat_type,
                    url,
                    status,
                    created_at
                ) VALUES (?, ?, ?, ?, 'pending', ?)
                """,
                (user_id, chat_id, chat_type, url, now),
            )
            return int(cursor.lastrowid)

    def mark_link_request_success(self, request_id: int, source_name: str, title: str) -> None:
        now = int(time.time())
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE link_requests
                SET status = 'success',
                    source_name = ?,
                    title = ?,
                    resolved_at = ?
                WHERE id = ?
                """,
                (source_name, title, now, request_id),
            )

    def mark_link_request_failure(self, request_id: int, error_message: str) -> None:
        now = int(time.time())
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE link_requests
                SET status = 'failed',
                    error_message = ?,
                    resolved_at = ?
                WHERE id = ?
                """,
                (error_message, now, request_id),
            )

    def record_download_started(
        self,
        user_id: int,
        chat_id: int,
        chat_type: str | None,
        source_name: str,
        title: str,
        media_kind: str,
        option_label: str,
    ) -> int:
        now = int(time.time())
        with self._connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO downloads (
                    user_id,
                    chat_id,
                    chat_type,
                    source_name,
                    title,
                    media_kind,
                    option_label,
                    status,
                    created_at,
                    updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'started', ?, ?)
                """,
                (user_id, chat_id, chat_type, source_name, title, media_kind, option_label, now, now),
            )
            return int(cursor.lastrowid)

    def mark_download_success(
        self,
        download_id: int,
        file_size: int,
        duration: int | None,
        upload_mode: str,
    ) -> None:
        now = int(time.time())
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE downloads
                SET status = 'success',
                    file_size = ?,
                    duration = ?,
                    upload_mode = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (file_size, duration, upload_mode, now, download_id),
            )

    def mark_download_failure(self, download_id: int, error_message: str) -> None:
        now = int(time.time())
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE downloads
                SET status = 'failed',
                    error_message = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (error_message, now, download_id),
            )

    def build_overview(self, active_downloads_now: int) -> AdminOverview:
        now = int(time.time())
        day_ago = now - 24 * 60 * 60
        week_ago = now - 7 * 24 * 60 * 60

        with self._connect() as connection:
            total_users = self._count(connection, "SELECT COUNT(*) FROM users")
            new_users_24h = self._count(
                connection,
                "SELECT COUNT(*) FROM users WHERE first_seen_at >= ?",
                (day_ago,),
            )
            new_users_7d = self._count(
                connection,
                "SELECT COUNT(*) FROM users WHERE first_seen_at >= ?",
                (week_ago,),
            )
            active_users_24h = self._count(
                connection,
                "SELECT COUNT(*) FROM users WHERE last_seen_at >= ?",
                (day_ago,),
            )
            active_users_7d = self._count(
                connection,
                "SELECT COUNT(*) FROM users WHERE last_seen_at >= ?",
                (week_ago,),
            )
            total_starts = self._count(connection, "SELECT COUNT(*) FROM start_events")
            total_link_requests = self._count(connection, "SELECT COUNT(*) FROM link_requests")
            link_requests_24h = self._count(
                connection,
                "SELECT COUNT(*) FROM link_requests WHERE created_at >= ?",
                (day_ago,),
            )
            successful_extractions = self._count(
                connection,
                "SELECT COUNT(*) FROM link_requests WHERE status = 'success'",
            )
            failed_extractions = self._count(
                connection,
                "SELECT COUNT(*) FROM link_requests WHERE status = 'failed'",
            )
            downloads_started = self._count(connection, "SELECT COUNT(*) FROM downloads")
            successful_downloads = self._count(
                connection,
                "SELECT COUNT(*) FROM downloads WHERE status = 'success'",
            )
            failed_downloads = self._count(
                connection,
                "SELECT COUNT(*) FROM downloads WHERE status = 'failed'",
            )
            successful_downloads_24h = self._count(
                connection,
                "SELECT COUNT(*) FROM downloads WHERE status = 'success' AND updated_at >= ?",
                (day_ago,),
            )
            video_downloads = self._count(
                connection,
                "SELECT COUNT(*) FROM downloads WHERE status = 'success' AND media_kind = 'video'",
            )
            audio_downloads = self._count(
                connection,
                "SELECT COUNT(*) FROM downloads WHERE status = 'success' AND media_kind = 'audio'",
            )
            document_uploads = self._count(
                connection,
                "SELECT COUNT(*) FROM downloads WHERE status = 'success' AND upload_mode = 'document'",
            )
            total_bytes_sent = self._count(
                connection,
                "SELECT COALESCE(SUM(file_size), 0) FROM downloads WHERE status = 'success'",
            )
            average_file_size = connection.execute(
                "SELECT AVG(file_size) FROM downloads WHERE status = 'success' AND file_size IS NOT NULL"
            ).fetchone()[0]
            top_request_services = self._top_named_counts(
                connection,
                """
                SELECT COALESCE(source_name, 'Unknown') AS name, COUNT(*) AS count
                FROM link_requests
                WHERE status = 'success'
                GROUP BY COALESCE(source_name, 'Unknown')
                ORDER BY count DESC, name ASC
                LIMIT 5
                """,
            )
            top_download_services = self._top_named_counts(
                connection,
                """
                SELECT COALESCE(source_name, 'Unknown') AS name, COUNT(*) AS count
                FROM downloads
                WHERE status = 'success'
                GROUP BY COALESCE(source_name, 'Unknown')
                ORDER BY count DESC, name ASC
                LIMIT 5
                """,
            )
            top_recent_download_services = self._top_named_counts(
                connection,
                """
                SELECT COALESCE(source_name, 'Unknown') AS name, COUNT(*) AS count
                FROM downloads
                WHERE status = 'success' AND updated_at >= ?
                GROUP BY COALESCE(source_name, 'Unknown')
                ORDER BY count DESC, name ASC
                LIMIT 5
                """,
                (day_ago,),
            )
            top_errors = self._top_named_counts(
                connection,
                """
                SELECT error_message AS name, COUNT(*) AS count
                FROM (
                    SELECT error_message FROM link_requests WHERE status = 'failed' AND error_message IS NOT NULL
                    UNION ALL
                    SELECT error_message FROM downloads WHERE status = 'failed' AND error_message IS NOT NULL
                )
                GROUP BY error_message
                ORDER BY count DESC, name ASC
                LIMIT 5
                """,
            )

        return AdminOverview(
            generated_at=datetime.now(),
            active_downloads_now=active_downloads_now,
            total_users=total_users,
            new_users_24h=new_users_24h,
            new_users_7d=new_users_7d,
            active_users_24h=active_users_24h,
            active_users_7d=active_users_7d,
            total_starts=total_starts,
            total_link_requests=total_link_requests,
            link_requests_24h=link_requests_24h,
            successful_extractions=successful_extractions,
            failed_extractions=failed_extractions,
            downloads_started=downloads_started,
            successful_downloads=successful_downloads,
            failed_downloads=failed_downloads,
            successful_downloads_24h=successful_downloads_24h,
            video_downloads=video_downloads,
            audio_downloads=audio_downloads,
            document_uploads=document_uploads,
            total_bytes_sent=total_bytes_sent,
            average_file_size=int(average_file_size) if average_file_size is not None else None,
            top_request_services=top_request_services,
            top_download_services=top_download_services,
            top_recent_download_services=top_recent_download_services,
            top_errors=top_errors,
        )

    def export_user_ids(self) -> str:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT user_id FROM users ORDER BY first_seen_at ASC, user_id ASC"
            ).fetchall()
        return "\n".join(str(row[0]) for row in rows) + ("\n" if rows else "")

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.db_path)
        connection.row_factory = sqlite3.Row
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    user_id INTEGER PRIMARY KEY,
                    username TEXT,
                    first_name TEXT,
                    last_name TEXT,
                    first_seen_at INTEGER NOT NULL,
                    last_seen_at INTEGER NOT NULL,
                    last_chat_type TEXT
                );

                CREATE TABLE IF NOT EXISTS start_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    chat_id INTEGER NOT NULL,
                    chat_type TEXT,
                    created_at INTEGER NOT NULL
                );

                CREATE TABLE IF NOT EXISTS link_requests (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    chat_id INTEGER NOT NULL,
                    chat_type TEXT,
                    url TEXT NOT NULL,
                    source_name TEXT,
                    title TEXT,
                    status TEXT NOT NULL,
                    error_message TEXT,
                    created_at INTEGER NOT NULL,
                    resolved_at INTEGER
                );

                CREATE TABLE IF NOT EXISTS downloads (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    chat_id INTEGER NOT NULL,
                    chat_type TEXT,
                    source_name TEXT,
                    title TEXT,
                    media_kind TEXT NOT NULL,
                    option_label TEXT,
                    status TEXT NOT NULL,
                    file_size INTEGER,
                    upload_mode TEXT,
                    duration INTEGER,
                    error_message TEXT,
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL
                );
                """
            )

    @staticmethod
    def _count(
        connection: sqlite3.Connection,
        query: str,
        params: tuple[object, ...] = (),
    ) -> int:
        value = connection.execute(query, params).fetchone()[0]
        return int(value or 0)

    @staticmethod
    def _top_named_counts(
        connection: sqlite3.Connection,
        query: str,
        params: tuple[object, ...] = (),
    ) -> list[NamedCount]:
        rows = connection.execute(query, params).fetchall()
        return [NamedCount(name=str(row["name"]), count=int(row["count"])) for row in rows]
