from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from bot.config import Settings as DownloaderSettings


DEFAULT_SUPPORTED_HOSTS = (
    "youtube.com",
    "youtu.be",
    "youtube-nocookie.com",
    "instagram.com",
    "tiktok.com",
    "vk.com",
    "vkvideo.ru",
    "x.com",
    "twitter.com",
    "rutube.ru",
    "twitch.tv",
    "vimeo.com",
    "dailymotion.com",
    "pinterest.com",
    "pin.it",
    "ok.ru",
    "reddit.com",
    "redd.it",
    "streamable.com",
    "soundcloud.com",
    "bandcamp.com",
)


def _as_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _as_int(name: str, default: int, minimum: int, maximum: int) -> int:
    raw = os.getenv(name)
    value = int(raw) if raw else default
    return max(minimum, min(value, maximum))


def _as_list(name: str, default: tuple[str, ...]) -> tuple[str, ...]:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    return tuple(item.strip().lower() for item in raw.split(",") if item.strip())


@dataclass(frozen=True, slots=True)
class WebSettings:
    environment: str
    host: str
    port: int
    download_dir: Path
    max_file_size_mb: int
    concurrent_downloads: int
    session_ttl_minutes: int
    ticket_ttl_seconds: int
    max_sessions: int
    extraction_timeout_seconds: int
    allowed_origins: tuple[str, ...]
    supported_hosts: tuple[str, ...]
    shared_secret: str | None
    trust_proxy_headers: bool
    cookies_file: Path | None
    proxy: str | None
    ffmpeg_location: Path | None

    @classmethod
    def from_env(cls) -> "WebSettings":
        cookies_raw = os.getenv("YT_DLP_COOKIES_FILE", "").strip()
        ffmpeg_raw = os.getenv("FFMPEG_LOCATION", "").strip()
        proxy_raw = os.getenv("YT_DLP_PROXY", "").strip()
        origins = _as_list(
            "WEB_ALLOWED_ORIGINS",
            ("http://localhost:3000", "http://127.0.0.1:3000"),
        )
        return cls(
            environment=os.getenv("WEB_ENV", "development").strip().lower(),
            host=os.getenv("WEB_HOST", "127.0.0.1").strip(),
            port=_as_int("WEB_PORT", 8000, 1, 65535),
            download_dir=Path(os.getenv("WEB_DOWNLOAD_DIR", "./downloads/web")).expanduser().resolve(),
            max_file_size_mb=_as_int("WEB_MAX_FILE_SIZE_MB", 500, 10, 2000),
            concurrent_downloads=_as_int("WEB_CONCURRENT_DOWNLOADS", 2, 1, 8),
            session_ttl_minutes=_as_int("WEB_SESSION_TTL_MINUTES", 15, 5, 60),
            ticket_ttl_seconds=_as_int("WEB_TICKET_TTL_SECONDS", 120, 30, 600),
            max_sessions=_as_int("WEB_MAX_SESSIONS", 1000, 50, 10000),
            extraction_timeout_seconds=_as_int("WEB_EXTRACTION_TIMEOUT_SECONDS", 45, 10, 180),
            allowed_origins=origins,
            supported_hosts=_as_list("WEB_SUPPORTED_HOSTS", DEFAULT_SUPPORTED_HOSTS),
            shared_secret=os.getenv("WEB_SHARED_SECRET", "").strip() or None,
            trust_proxy_headers=_as_bool("WEB_TRUST_PROXY_HEADERS", False),
            cookies_file=Path(cookies_raw).expanduser().resolve() if cookies_raw else None,
            proxy=proxy_raw or None,
            ffmpeg_location=Path(ffmpeg_raw).expanduser().resolve() if ffmpeg_raw else None,
        )

    def as_downloader_settings(self) -> DownloaderSettings:
        return DownloaderSettings(
            bot_token="web-api",
            download_dir=self.download_dir,
            stats_db_path=self.download_dir / "unused-stats.sqlite3",
            max_upload_size_mb=self.max_file_size_mb,
            stream_as_video_mb=self.max_file_size_mb,
            bot_api_timeout_seconds=600.0,
            concurrent_downloads=self.concurrent_downloads,
            session_ttl_minutes=self.session_ttl_minutes,
            status_update_interval=1.5,
            max_video_options=6,
            use_local_bot_api=True,
            bot_api_server="http://127.0.0.1:8081",
            admin_user_ids=frozenset(),
            yt_dlp_cookies_file=self.cookies_file,
            yt_dlp_proxy=self.proxy,
            ffmpeg_location=self.ffmpeg_location,
        )
