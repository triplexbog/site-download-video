from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

_CLOUD_BOT_API_UPLOAD_LIMIT_MB = 50
_LOCAL_BOT_API_UPLOAD_LIMIT_MB = 2000


def _read_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _read_int(name: str, default: int) -> int:
    value = os.getenv(name)
    if value is None:
        return default
    return int(value)


def _read_float(name: str, default: float) -> float:
    value = os.getenv(name)
    if value is None:
        return default
    return float(value)


def _read_int_set(name: str) -> frozenset[int]:
    value = os.getenv(name, "").strip()
    if not value:
        return frozenset()
    items = [item.strip() for item in value.split(",")]
    return frozenset(int(item) for item in items if item)


@dataclass(slots=True)
class Settings:
    bot_token: str
    download_dir: Path
    stats_db_path: Path
    max_upload_size_mb: int
    stream_as_video_mb: int
    bot_api_timeout_seconds: float
    concurrent_downloads: int
    session_ttl_minutes: int
    status_update_interval: float
    max_video_options: int
    use_local_bot_api: bool
    bot_api_server: str
    admin_user_ids: frozenset[int]
    yt_dlp_cookies_file: Path | None
    yt_dlp_proxy: str | None
    ffmpeg_location: Path | None

    @property
    def max_upload_size_bytes(self) -> int:
        return self.effective_max_upload_size_mb * 1024 * 1024

    @property
    def effective_max_upload_size_mb(self) -> int:
        hard_limit = (
            _LOCAL_BOT_API_UPLOAD_LIMIT_MB if self.use_local_bot_api else _CLOUD_BOT_API_UPLOAD_LIMIT_MB
        )
        return min(self.max_upload_size_mb, hard_limit)

    @property
    def local_bot_api_required_for_configured_limit(self) -> bool:
        return not self.use_local_bot_api and self.max_upload_size_mb > _CLOUD_BOT_API_UPLOAD_LIMIT_MB

    @property
    def stream_as_video_bytes(self) -> int:
        return self.stream_as_video_mb * 1024 * 1024

    @classmethod
    def from_env(cls) -> "Settings":
        bot_token = os.getenv("BOT_TOKEN", "").strip()
        if not bot_token:
            raise RuntimeError("BOT_TOKEN is required.")

        download_dir = Path(os.getenv("DOWNLOAD_DIR", "./downloads")).expanduser().resolve()

        cookies_value = os.getenv("YT_DLP_COOKIES_FILE", "").strip()
        ffmpeg_value = os.getenv("FFMPEG_LOCATION", "").strip()
        proxy_value = os.getenv("YT_DLP_PROXY", "").strip()

        return cls(
            bot_token=bot_token,
            download_dir=download_dir,
            stats_db_path=Path(os.getenv("STATS_DB_PATH", "./bot-stats.sqlite3")).expanduser().resolve(),
            max_upload_size_mb=_read_int("MAX_UPLOAD_SIZE_MB", 1900),
            stream_as_video_mb=_read_int("STREAM_AS_VIDEO_MB", 1400),
            bot_api_timeout_seconds=max(60.0, _read_float("BOT_API_TIMEOUT_SECONDS", 600.0)),
            concurrent_downloads=max(1, _read_int("CONCURRENT_DOWNLOADS", 2)),
            session_ttl_minutes=max(5, _read_int("SESSION_TTL_MINUTES", 20)),
            status_update_interval=max(0.5, _read_float("STATUS_UPDATE_INTERVAL", 1.5)),
            max_video_options=max(3, _read_int("MAX_VIDEO_OPTIONS", 6)),
            use_local_bot_api=_read_bool("USE_LOCAL_BOT_API", False),
            bot_api_server=os.getenv("BOT_API_SERVER", "http://127.0.0.1:8081").rstrip("/"),
            admin_user_ids=_read_int_set("ADMIN_USER_IDS"),
            yt_dlp_cookies_file=Path(cookies_value).expanduser().resolve() if cookies_value else None,
            yt_dlp_proxy=proxy_value or None,
            ffmpeg_location=Path(ffmpeg_value).expanduser().resolve() if ffmpeg_value else None,
        )
