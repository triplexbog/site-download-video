from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

MediaKind = Literal["video", "audio", "image"]


@dataclass(slots=True)
class FormatOption:
    key: str
    label: str
    selector: str
    media_kind: MediaKind
    output_ext: str
    estimated_size: int | None
    preferred_container: str | None = None
    height: int | None = None
    quality_note: str | None = None
    upload_as_video: bool = False
    postprocessors: list[dict[str, Any]] | None = None
    download_url: str | None = None
    audio_bitrate_kbps: int | None = None
    is_best: bool = False


@dataclass(slots=True)
class ExtractedMedia:
    source_url: str
    webpage_url: str
    source_name: str
    title: str
    duration: int | None
    uploader: str | None
    thumbnail_url: str | None
    options: list[FormatOption]
    hidden_oversize_count: int = 0

    def option_by_key(self, key: str) -> FormatOption | None:
        for option in self.options:
            if option.key == key:
                return option
        return None

    @property
    def video_options_count(self) -> int:
        return sum(1 for option in self.options if option.media_kind == "video")

    @property
    def audio_options_count(self) -> int:
        return sum(1 for option in self.options if option.media_kind == "audio")

    @property
    def image_options_count(self) -> int:
        return sum(1 for option in self.options if option.media_kind == "image")


@dataclass(slots=True)
class StoredSession:
    token: str
    media: ExtractedMedia
    created_at: float = field(default_factory=time.monotonic)
    last_seen_at: float = field(default_factory=time.monotonic)

    def touch(self) -> None:
        self.last_seen_at = time.monotonic()


@dataclass(slots=True)
class DownloadResult:
    file_path: Path
    file_size: int
    title: str
    media_kind: MediaKind
    upload_as_video: bool
    duration: int | None
    workdir: Path
    thumbnail_path: Path | None = None
