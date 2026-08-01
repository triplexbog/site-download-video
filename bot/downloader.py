from __future__ import annotations

import html
import json
import os
import re
import shutil
import subprocess
import urllib.error
import urllib.request
import uuid
from collections import defaultdict
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

import yt_dlp

from bot.config import Settings
from bot.models import DownloadResult, ExtractedMedia, FormatOption

ProgressHook = Callable[[dict[str, Any]], None]

_VIDEO_EXT_ORDER = {"mp4": 4, "mov": 3, "mkv": 2, "webm": 1}
_AUDIO_EXT_ORDER = {"m4a": 4, "aac": 3, "mp3": 2, "webm": 1, "opus": 1}
_IGNORE_SUFFIXES = {
    ".part",
    ".ytdl",
    ".jpg",
    ".jpeg",
    ".png",
    ".webp",
    ".json",
    ".info.json",
    ".description",
    ".vtt",
    ".srt",
    ".ass",
}


class ExtractionError(RuntimeError):
    pass


class DownloadError(RuntimeError):
    pass


class OversizeError(RuntimeError):
    pass


class YtDlpService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.settings.download_dir.mkdir(parents=True, exist_ok=True)

    def extract(self, url: str) -> ExtractedMedia:
        instagram_fallback = None
        if self._is_instagram_url(url):
            instagram_fallback = self._extract_instagram_fallback(url, None)
            if instagram_fallback is not None:
                return instagram_fallback

        try:
            info = self._extract_info(url)
        except ExtractionError:
            if self._is_instagram_url(url):
                instagram_fallback = self._extract_instagram_fallback(url, None)
            if instagram_fallback is not None:
                return instagram_fallback
            raise

        title = (info.get("title") or "Untitled").strip()
        formats = info.get("formats") or []
        duration = self._normalize_duration(info.get("duration"))
        playlist_empty = info.get("_type") == "playlist" and not (info.get("entries") or [])

        if not formats and self._is_instagram_url(url):
            instagram_fallback = self._extract_instagram_fallback(url, info)
            if instagram_fallback is not None:
                return instagram_fallback

        audio_candidate = self._pick_best_audio(formats)
        audio_source = audio_candidate or self._pick_best_muxed_audio_source(formats)
        video_options, hidden_oversize_count = self._build_video_options(formats, audio_candidate)

        options = video_options
        options.extend(self._build_audio_options(audio_source, audio_candidate, duration))

        if not options:
            if self._is_instagram_url(url):
                instagram_fallback = self._extract_instagram_fallback(url, info)
            if instagram_fallback is not None:
                return instagram_fallback
            if playlist_empty:
                raise ExtractionError("В этом плейлисте нет доступных элементов для скачивания.")
            raise ExtractionError("Для этой ссылки не нашлось доступных форматов для скачивания.")

        return ExtractedMedia(
            source_url=url,
            webpage_url=info.get("webpage_url") or url,
            source_name=self._display_source_name(info, url),
            title=title,
            duration=duration,
            uploader=info.get("uploader") or info.get("channel"),
            thumbnail_url=info.get("thumbnail"),
            options=options,
            hidden_oversize_count=hidden_oversize_count,
        )

    def download(
        self,
        media: ExtractedMedia,
        option: FormatOption,
        progress_hook: ProgressHook | None = None,
    ) -> DownloadResult:
        slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", option.key).strip("-") or "item"
        workdir = (self.settings.download_dir / f"{slug}-{uuid.uuid4().hex}").resolve()
        workdir.mkdir(parents=True, exist_ok=True)

        try:
            if option.download_url:
                download_url = option.download_url or option.selector
                if not download_url:
                    raise DownloadError("Не удалось определить прямую ссылку на изображение.")
                ext = option.output_ext or self._guess_file_extension(download_url)
                filename = f"{slug}-{uuid.uuid4().hex}.{ext.lstrip('.')}"
                final_file = self._download_direct_file(
                    download_url,
                    workdir,
                    filename,
                    referer=media.webpage_url,
                    media_kind=option.media_kind,
                )
                if progress_hook:
                    progress_hook({"status": "finished"})
            elif option.media_kind == "image":
                download_url = option.selector
                if not download_url:
                    raise DownloadError("Не удалось определить прямую ссылку на изображение.")
                ext = option.output_ext or self._guess_file_extension(download_url)
                filename = f"{slug}-{uuid.uuid4().hex}.{ext.lstrip('.')}"
                final_file = self._download_direct_file(
                    download_url,
                    workdir,
                    filename,
                    referer=media.webpage_url,
                    media_kind=option.media_kind,
                )
                if progress_hook:
                    progress_hook({"status": "finished"})
            else:
                ydl_opts = self._base_options()
                ydl_opts.update(
                    {
                        "format": option.selector,
                        "paths": {"home": str(workdir)},
                        "outtmpl": {"default": "%(title).180B [%(id)s].%(ext)s"},
                        "progress_hooks": [progress_hook] if progress_hook else [],
                        "noplaylist": True,
                        "writethumbnail": False,
                        "writeinfojson": False,
                        "writesubtitles": False,
                        "keepvideo": False,
                    }
                )

                if option.media_kind == "video" and option.preferred_container:
                    ydl_opts["merge_output_format"] = option.preferred_container
                if option.media_kind == "audio" and option.postprocessors:
                    ydl_opts["postprocessors"] = option.postprocessors

                with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                    ydl.extract_info(media.source_url, download=True)

                final_file = self._find_final_file(workdir)
        except yt_dlp.utils.DownloadError as exc:
            shutil.rmtree(workdir, ignore_errors=True)
            raise DownloadError(self._clean_error(str(exc))) from exc
        except OversizeError:
            shutil.rmtree(workdir, ignore_errors=True)
            raise
        except DownloadError:
            shutil.rmtree(workdir, ignore_errors=True)
            raise
        except Exception:
            shutil.rmtree(workdir, ignore_errors=True)
            raise
        file_size = final_file.stat().st_size
        if file_size > self.settings.max_upload_size_bytes:
            shutil.rmtree(workdir, ignore_errors=True)
            raise OversizeError(self._build_oversize_error(file_size))

        upload_as_video = option.upload_as_video and file_size <= self.settings.stream_as_video_bytes
        thumbnail_path = None
        if option.media_kind == "video" and upload_as_video:
            thumbnail_path = self._create_video_thumbnail(final_file, workdir)

        return DownloadResult(
            file_path=final_file,
            file_size=file_size,
            title=media.title,
            media_kind=option.media_kind,
            upload_as_video=upload_as_video,
            duration=self._normalize_duration(media.duration),
            workdir=workdir,
            thumbnail_path=thumbnail_path,
        )

    def _extract_info(self, url: str) -> dict[str, Any]:
        ydl_opts = self._base_options()
        ydl_opts["skip_download"] = True

        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(url, download=False)
        except yt_dlp.utils.DownloadError as exc:
            raise ExtractionError(self._clean_error(str(exc))) from exc

        if info is None:
            raise ExtractionError("Нету метаданных для этой ссылки.")

        if info.get("_type") == "playlist":
            if self._is_instagram_url(url):
                return info
            entries = info.get("entries") or []
            first_entry = next((entry for entry in entries if entry), None)
            if first_entry is None:
                return info
            if first_entry.get("formats"):
                return first_entry
            nested_url = first_entry.get("webpage_url") or first_entry.get("url")
            if not nested_url:
                return info
            return self._extract_info(nested_url)

        return info

    def _base_options(self) -> dict[str, Any]:
        options: dict[str, Any] = {
            "quiet": True,
            "no_warnings": True,
            "noprogress": True,
            "restrictfilenames": False,
            "windowsfilenames": False,
            "retries": 3,
            "fragment_retries": 3,
            "socket_timeout": 30,
            "ignoreerrors": False,
            "noplaylist": True,
        }
        if self.settings.yt_dlp_cookies_file:
            options["cookiefile"] = str(self.settings.yt_dlp_cookies_file)
        if self.settings.yt_dlp_proxy:
            options["proxy"] = self.settings.yt_dlp_proxy
        if self.settings.ffmpeg_location:
            options["ffmpeg_location"] = str(self.settings.ffmpeg_location)
        return options

    def _build_video_options(
        self,
        formats: list[dict[str, Any]],
        audio_candidate: dict[str, Any] | None,
    ) -> tuple[list[FormatOption], int]:
        grouped: dict[int, list[dict[str, Any]]] = defaultdict(list)
        for item in formats:
            if item.get("vcodec") in (None, "none"):
                continue
            height = item.get("height")
            if not height:
                continue
            grouped[int(height)].append(item)

        hidden_oversize_count = 0
        options: list[FormatOption] = []
        for height in sorted(grouped.keys(), reverse=True)[: self.settings.max_video_options * 2]:
            best = max(grouped[height], key=self._video_rank)
            selector = str(best.get("format_id") or "best")
            size = self._file_size(best)
            ext = str(best.get("ext") or "mp4")
            preferred_container = ext

            if best.get("acodec") in (None, "none") and audio_candidate:
                selector = f"{best['format_id']}+{audio_candidate['format_id']}"
                audio_size = self._file_size(audio_candidate)
                if size is not None and audio_size is not None:
                    size += audio_size
                elif audio_size is not None and size is None:
                    size = audio_size
                preferred_container = self._container_for_pair(ext, str(audio_candidate.get("ext") or "m4a"))

            if size is not None and size > self.settings.max_upload_size_bytes:
                hidden_oversize_count += 1
                continue

            options.append(
                FormatOption(
                    key=f"v{height}",
                    label=f"{height}p",
                    selector=selector,
                    media_kind="video",
                    output_ext=preferred_container,
                    preferred_container=preferred_container,
                    estimated_size=size,
                    height=height,
                    upload_as_video=preferred_container in {"mp4", "mov", "webm"},
                    is_best=len(options) == 0,
                )
            )

            if len(options) >= self.settings.max_video_options:
                break

        if not options:
            options.append(
                FormatOption(
                    key="vbest",
                    label="BEST",
                    selector="bestvideo*+bestaudio/best",
                    media_kind="video",
                    output_ext="mp4",
                    preferred_container="mp4",
                    estimated_size=None,
                    upload_as_video=True,
                    is_best=True,
                )
            )

        return options, hidden_oversize_count

    def _build_audio_options(
        self,
        audio_source: dict[str, Any] | None,
        direct_audio_candidate: dict[str, Any] | None,
        duration: int | None,
    ) -> list[FormatOption]:
        if audio_source is None:
            return []

        selector = str(audio_source.get("format_id") or "bestaudio/best")
        options: list[FormatOption] = []

        for bitrate in (320, 192):
            estimated_size = self._estimate_audio_size(duration, bitrate)
            if estimated_size is not None and estimated_size > self.settings.max_upload_size_bytes:
                continue
            options.append(
                FormatOption(
                    key=f"amp3_{bitrate}",
                    label=f"MP3 {bitrate}",
                    selector=selector,
                    media_kind="audio",
                    output_ext="mp3",
                    preferred_container="mp3",
                    estimated_size=estimated_size,
                    quality_note=f"{bitrate} kbps",
                    upload_as_video=False,
                    audio_bitrate_kbps=bitrate,
                    postprocessors=[
                        {
                            "key": "FFmpegExtractAudio",
                            "preferredcodec": "mp3",
                            "preferredquality": str(bitrate),
                        }
                    ],
                )
            )

        if direct_audio_candidate is not None:
            direct_ext = str(direct_audio_candidate.get("ext") or "").lower()
            if direct_ext in {"m4a", "aac", "mp4"}:
                estimated_size = self._file_size(direct_audio_candidate)
                if estimated_size is None:
                    bitrate = int(float(direct_audio_candidate.get("abr") or 128))
                    estimated_size = self._estimate_audio_size(duration, bitrate)
                if estimated_size is None or estimated_size <= self.settings.max_upload_size_bytes:
                    options.append(
                        FormatOption(
                            key="am4a",
                            label="M4A",
                            selector=str(direct_audio_candidate.get("format_id") or selector),
                            media_kind="audio",
                            output_ext="m4a",
                            preferred_container="m4a",
                            estimated_size=estimated_size,
                            upload_as_video=False,
                        )
                    )

        return options

    @staticmethod
    def _pick_best_audio(formats: list[dict[str, Any]]) -> dict[str, Any] | None:
        candidates = [
            item
            for item in formats
            if item.get("vcodec") == "none" and item.get("acodec") not in (None, "none")
        ]
        if not candidates:
            return None
        return max(candidates, key=YtDlpService._audio_rank)

    @staticmethod
    def _pick_best_muxed_audio_source(formats: list[dict[str, Any]]) -> dict[str, Any] | None:
        candidates = [
            item
            for item in formats
            if item.get("acodec") not in (None, "none")
        ]
        if not candidates:
            return None
        return max(candidates, key=YtDlpService._muxed_audio_rank)

    @staticmethod
    def _video_rank(item: dict[str, Any]) -> tuple[Any, ...]:
        ext_score = _VIDEO_EXT_ORDER.get(str(item.get("ext") or "").lower(), 0)
        fps = int(item.get("fps") or 0)
        tbr = float(item.get("tbr") or 0.0)
        filesize = int(item.get("filesize") or item.get("filesize_approx") or 0)
        audio_score = 1 if item.get("acodec") not in (None, "none") else 0
        return (ext_score, fps, tbr, filesize, audio_score)

    @staticmethod
    def _audio_rank(item: dict[str, Any]) -> tuple[Any, ...]:
        ext_score = _AUDIO_EXT_ORDER.get(str(item.get("ext") or "").lower(), 0)
        abr = float(item.get("abr") or 0.0)
        filesize = int(item.get("filesize") or item.get("filesize_approx") or 0)
        return (ext_score, abr, filesize)

    @staticmethod
    def _muxed_audio_rank(item: dict[str, Any]) -> tuple[Any, ...]:
        ext_score = _AUDIO_EXT_ORDER.get(str(item.get("ext") or "").lower(), 0)
        abr = float(item.get("abr") or item.get("tbr") or 0.0)
        height = int(item.get("height") or 0)
        filesize = int(item.get("filesize") or item.get("filesize_approx") or 0)
        return (ext_score, abr, height, filesize)

    @staticmethod
    def _container_for_pair(video_ext: str, audio_ext: str) -> str:
        if video_ext == "mp4" and audio_ext in {"m4a", "mp4", "aac"}:
            return "mp4"
        if video_ext == "webm" and audio_ext in {"webm", "opus"}:
            return "webm"
        return "mkv"

    @staticmethod
    def _file_size(item: dict[str, Any]) -> int | None:
        size = item.get("filesize") or item.get("filesize_approx")
        return int(size) if size else None

    @staticmethod
    def _estimate_audio_size(duration: int | None, bitrate_kbps: int) -> int | None:
        if not duration:
            return None
        return int(duration * bitrate_kbps * 1000 / 8)

    @staticmethod
    def _normalize_duration(value: Any) -> int | None:
        if value in (None, "", False):
            return None
        try:
            return int(float(value))
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _display_source_name(info: dict[str, Any], original_url: str) -> str:
        extractor = str(info.get("extractor_key") or info.get("extractor") or "").strip()
        mapping = {
            "youtube": "YouTube",
            "instagram": "Instagram",
            "tiktok": "TikTok",
            "vk": "VK",
            "vkontakte": "VK",
        }
        if extractor:
            lower = extractor.lower()
            if lower in mapping:
                return mapping[lower]
            return extractor.replace("_", " ").title()

        hostname = urlparse(info.get("webpage_url") or original_url).hostname or "Unknown source"
        return hostname.removeprefix("www.").title()

    @staticmethod
    def _is_instagram_url(url: str) -> bool:
        hostname = (urlparse(url).hostname or "").lower()
        return hostname == "instagram.com" or hostname.endswith(".instagram.com")

    @staticmethod
    def _is_instagram_reel_url(url: str) -> bool:
        return urlparse(url).path.strip("/").startswith("reel/")

    def _extract_instagram_fallback(self, url: str, info: dict[str, Any] | None) -> ExtractedMedia | None:
        page_url = str((info or {}).get("webpage_url") or url)
        if not self._is_instagram_url(page_url):
            return None

        webpage = self._fetch_webpage_text(page_url, referer=page_url)
        if not webpage:
            return None

        title = (
            str((info or {}).get("title") or "").strip()
            or self._search_meta_content(webpage, ("og:title", "twitter:title"))
            or "Untitled"
        ).strip()
        description = (
            str((info or {}).get("description") or "").strip()
            or self._search_meta_content(webpage, ("og:description", "description", "twitter:description"))
        )
        instagram_title = self._search_meta_content(webpage, ("twitter:title", "og:title"))
        uploader = self._extract_instagram_uploader(instagram_title or description)
        if not uploader and info:
            uploader = str(info.get("uploader") or info.get("channel") or "").strip() or None
        thumbnail_url = self._extract_instagram_thumbnail_url(webpage)

        video_options = self._extract_instagram_video_options(webpage, page_url)
        if video_options:
            return ExtractedMedia(
                source_url=url,
                webpage_url=page_url,
                source_name="Instagram",
                title=title,
                duration=None,
                uploader=uploader,
                thumbnail_url=thumbnail_url,
                options=video_options,
                hidden_oversize_count=0,
            )

        if self._is_instagram_reel_url(page_url):
            for _ in range(2):
                retry_webpage = self._fetch_webpage_text(page_url, referer=page_url)
                if not retry_webpage:
                    continue
                video_options = self._extract_instagram_video_options(retry_webpage, page_url)
                if not video_options:
                    continue
                title = (
                    str((info or {}).get("title") or "").strip()
                    or self._search_meta_content(retry_webpage, ("og:title", "twitter:title"))
                    or title
                ).strip()
                description = (
                    str((info or {}).get("description") or "").strip()
                    or self._search_meta_content(retry_webpage, ("og:description", "description", "twitter:description"))
                )
                instagram_title = self._search_meta_content(retry_webpage, ("twitter:title", "og:title"))
                uploader = self._extract_instagram_uploader(instagram_title or description) or uploader
                thumbnail_url = self._extract_instagram_thumbnail_url(retry_webpage) or thumbnail_url
                return ExtractedMedia(
                    source_url=url,
                    webpage_url=page_url,
                    source_name="Instagram",
                    title=title,
                    duration=None,
                    uploader=uploader,
                    thumbnail_url=thumbnail_url,
                    options=video_options,
                    hidden_oversize_count=0,
                )
            return None

        medium = self._search_meta_content(webpage, ("medium",))
        if medium and medium.lower() != "image":
            return None
        if self._search_meta_content(webpage, ("og:video", "twitter:player:stream")):
            return None

        image_urls = self._extract_instagram_carousel_image_urls(webpage, page_url)
        if not image_urls:
            image_urls = self._extract_instagram_info_image_urls(info)
        if not image_urls and self._extract_instagram_shortcode(page_url):
            for _ in range(2):
                retry_webpage = self._fetch_webpage_text(page_url, referer=page_url)
                if not retry_webpage:
                    continue
                image_urls = self._extract_instagram_carousel_image_urls(retry_webpage, page_url)
                if image_urls:
                    webpage = retry_webpage
                    break
        if not image_urls:
            image_url = self._search_meta_content(webpage, ("og:image", "twitter:image", "twitter:image:src"))
            if image_url:
                image_urls = [image_url]
        if not image_urls:
            return None

        title = (
            str((info or {}).get("title") or "").strip()
            or self._search_meta_content(webpage, ("og:title", "twitter:title"))
            or "Untitled"
        ).strip()
        description = (
            str((info or {}).get("description") or "").strip()
            or self._search_meta_content(webpage, ("og:description", "description", "twitter:description"))
        )
        instagram_title = self._search_meta_content(webpage, ("twitter:title", "og:title"))
        uploader = self._extract_instagram_uploader(instagram_title or description)
        if not uploader and info:
            uploader = str(info.get("uploader") or info.get("channel") or "").strip() or None

        options = [
            FormatOption(
                key="image" if len(image_urls) == 1 else f"image_{index}",
                label="Фото" if len(image_urls) == 1 else f"Фото {index}",
                selector=image_url,
                media_kind="image",
                output_ext=self._guess_file_extension(image_url),
                estimated_size=None,
                preferred_container="jpg",
                upload_as_video=False,
                download_url=image_url,
                is_best=index == 1,
            )
            for index, image_url in enumerate(image_urls, start=1)
        ]
        return ExtractedMedia(
            source_url=url,
            webpage_url=page_url,
            source_name="Instagram",
            title=title,
            duration=None,
            uploader=uploader,
            thumbnail_url=image_urls[0],
            options=options,
            hidden_oversize_count=0,
        )

    @classmethod
    def _extract_instagram_carousel_image_urls(cls, webpage: str, page_url: str | None = None) -> list[str]:
        urls: list[str] = []
        shortcode = cls._extract_instagram_shortcode(page_url) if page_url else None
        if shortcode:
            best_urls: list[str] = []
            for carousel_media in cls._extract_instagram_carousel_media_for_shortcode(webpage, shortcode):
                candidate_urls = cls._extract_instagram_image_urls_from_media_item({"carousel_media": carousel_media})
                if len(candidate_urls) > len(best_urls):
                    best_urls = candidate_urls
            if best_urls:
                return cls._dedupe_instagram_image_urls(best_urls)
            for item in cls._extract_instagram_shortcode_media_items(webpage, shortcode):
                candidate_urls = cls._extract_instagram_image_urls_from_media_item(item)
                if len(candidate_urls) > len(best_urls):
                    best_urls = candidate_urls
            if best_urls:
                return cls._dedupe_instagram_image_urls(best_urls)
            return []

        for carousel_media in cls._extract_json_values_for_key(webpage, "carousel_media"):
            if isinstance(carousel_media, list):
                urls.extend(cls._extract_instagram_image_urls_from_media_item({"carousel_media": carousel_media}))

        if not urls:
            urls.extend(cls._extract_instagram_embedded_image_urls(webpage))

        return cls._dedupe_instagram_image_urls(urls)

    @classmethod
    def _extract_instagram_carousel_media_for_shortcode(cls, webpage: str, shortcode: str) -> list[list[dict[str, Any]]]:
        carousel_items: list[list[dict[str, Any]]] = []
        pattern = re.compile(rf'"(?:code|shortcode)"\s*:\s*"{re.escape(shortcode)}"')
        for match in pattern.finditer(webpage):
            search_end = min(len(webpage), match.end() + 500_000)
            carousel_match = re.search(
                r'"carousel_media"\s*:',
                webpage[match.end() : search_end],
                flags=re.IGNORECASE,
            )
            if carousel_match is None:
                continue
            value_start = match.end() + carousel_match.end()
            while value_start < len(webpage) and webpage[value_start].isspace():
                value_start += 1
            raw_json = cls._extract_json_value(webpage, value_start)
            if raw_json is None:
                continue
            try:
                carousel_media = json.loads(raw_json)
            except json.JSONDecodeError:
                continue
            if isinstance(carousel_media, list):
                carousel_items.append(
                    [item for item in carousel_media if isinstance(item, dict)]
                )
        return carousel_items

    @staticmethod
    def _extract_instagram_shortcode(url: str | None) -> str | None:
        if not url:
            return None
        match = re.search(r"/(?:p|reel|tv)/([^/?#]+)", urlparse(url).path)
        return match.group(1) if match else None

    @classmethod
    def _extract_instagram_video_options(cls, webpage: str, page_url: str | None = None) -> list[FormatOption]:
        videos: list[dict[str, Any]] = []
        shortcode = cls._extract_instagram_shortcode(page_url) if page_url else None
        if shortcode:
            for item in cls._extract_instagram_shortcode_media_items(webpage, shortcode):
                videos.extend(cls._extract_instagram_video_candidates_from_media_item(item))

        if not videos:
            videos.extend(cls._extract_instagram_embedded_video_candidates(webpage))

        videos = cls._dedupe_instagram_video_candidates(videos)
        options: list[FormatOption] = []
        for index, video in enumerate(videos, start=1):
            video_url = str(video["url"])
            height = int(video.get("height") or 0) or None
            label = "Видео" if len(videos) == 1 else f"Видео {index}"
            if height:
                label = f"{label} {height}p"
            options.append(
                FormatOption(
                    key="vbest" if len(videos) == 1 else f"v{index}",
                    label=label,
                    selector=video_url,
                    media_kind="video",
                    output_ext="mp4",
                    estimated_size=None,
                    preferred_container="mp4",
                    height=height,
                    upload_as_video=True,
                    download_url=video_url,
                    is_best=index == 1,
                )
            )
        return options

    @classmethod
    def _extract_instagram_thumbnail_url(cls, webpage: str) -> str | None:
        image_url = cls._search_meta_content(webpage, ("og:image", "twitter:image", "twitter:image:src"))
        if not image_url:
            return None
        return cls._normalize_instagram_image_url(image_url)

    @classmethod
    def _extract_instagram_video_candidates_from_media_item(cls, item: dict[str, Any]) -> list[dict[str, Any]]:
        media_items = item.get("carousel_media")
        if not isinstance(media_items, list):
            media_items = [item]

        videos: list[dict[str, Any]] = []
        for media_item in media_items:
            if not isinstance(media_item, dict):
                continue
            versions = media_item.get("video_versions")
            if not isinstance(versions, list):
                continue
            valid_versions = [
                version
                for version in versions
                if isinstance(version, dict) and version.get("url")
            ]
            if not valid_versions:
                continue
            best = max(valid_versions, key=cls._instagram_video_candidate_rank)
            videos.append(
                {
                    "url": cls._normalize_instagram_media_url(str(best.get("url"))),
                    "width": int(best.get("width") or 0),
                    "height": int(best.get("height") or 0),
                }
            )
        return videos

    @staticmethod
    def _instagram_video_candidate_rank(candidate: dict[str, Any]) -> tuple[int, int, int]:
        width = int(candidate.get("width") or 0)
        height = int(candidate.get("height") or 0)
        return (width * height, width, height)

    @classmethod
    def _extract_instagram_embedded_video_candidates(cls, webpage: str) -> list[dict[str, Any]]:
        pattern = r"https:(?:\\?/\\?/)[^\"'<>]+?\.mp4[^\"'<>]*"
        videos: list[dict[str, Any]] = []
        for match in re.finditer(pattern, webpage, flags=re.IGNORECASE):
            videos.append({"url": cls._normalize_instagram_media_url(match.group(0))})
        return videos

    @staticmethod
    def _dedupe_instagram_video_candidates(videos: list[dict[str, Any]]) -> list[dict[str, Any]]:
        unique: list[dict[str, Any]] = []
        seen: set[str] = set()
        for video in videos:
            video_url = str(video.get("url") or "")
            if not video_url or video_url in seen:
                continue
            seen.add(video_url)
            unique.append(video)
        return unique

    @classmethod
    def _extract_instagram_shortcode_media_items(cls, webpage: str, shortcode: str) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        pattern = re.compile(rf'"(?:code|shortcode)"\s*:\s*"{re.escape(shortcode)}"')
        for match in pattern.finditer(webpage):
            object_start = webpage.rfind("{", 0, match.start())
            if object_start < 0:
                continue
            raw_json = cls._extract_json_value(webpage, object_start)
            if raw_json is None:
                continue
            try:
                item = json.loads(raw_json)
            except json.JSONDecodeError:
                continue
            if isinstance(item, dict) and (
                "carousel_media" in item or "image_versions2" in item or "video_versions" in item
            ):
                items.append(item)
        return items

    @classmethod
    def _extract_instagram_image_urls_from_media_item(cls, item: dict[str, Any]) -> list[str]:
        media_items = item.get("carousel_media")
        if not isinstance(media_items, list):
            media_items = [item]

        urls: list[str] = []
        for media_item in media_items:
            if not isinstance(media_item, dict):
                continue
            if media_item.get("media_type") == 2 or media_item.get("video_versions"):
                continue
            image_url = cls._pick_instagram_image_candidate(media_item)
            if image_url:
                urls.append(image_url)
        return urls

    @classmethod
    def _extract_instagram_info_image_urls(cls, info: dict[str, Any] | None) -> list[str]:
        if not info:
            return []

        urls: list[str] = []
        entries = info.get("entries") or []
        if isinstance(entries, list):
            for entry in entries:
                if not isinstance(entry, dict):
                    continue
                if entry.get("formats"):
                    continue
                for key in ("url", "thumbnail"):
                    value = entry.get(key)
                    if value:
                        urls.append(str(value))

        for key in ("url", "thumbnail"):
            value = info.get(key)
            if value:
                urls.append(str(value))

        return cls._dedupe_instagram_image_urls(urls)

    @classmethod
    def _pick_instagram_image_candidate(cls, item: dict[str, Any]) -> str | None:
        image_versions = item.get("image_versions2")
        if not isinstance(image_versions, dict):
            return None
        candidates = image_versions.get("candidates")
        if not isinstance(candidates, list):
            return None

        valid_candidates = [candidate for candidate in candidates if isinstance(candidate, dict) and candidate.get("url")]
        if not valid_candidates:
            return None

        best = max(valid_candidates, key=cls._instagram_image_candidate_rank)
        return cls._normalize_instagram_image_url(str(best.get("url")))

    @staticmethod
    def _instagram_image_candidate_rank(candidate: dict[str, Any]) -> tuple[int, int, int]:
        width = int(candidate.get("width") or 0)
        height = int(candidate.get("height") or 0)
        return (width * height, width, height)

    @classmethod
    def _extract_instagram_embedded_image_urls(cls, webpage: str) -> list[str]:
        pattern = r"https:(?:\\?/\\?/)[^\"'<>]+?\.(?:jpg|jpeg|png|webp)[^\"'<>]*"
        urls: list[str] = []
        for match in re.finditer(pattern, webpage, flags=re.IGNORECASE):
            image_url = cls._normalize_instagram_image_url(match.group(0))
            if cls._looks_like_instagram_post_image(image_url):
                urls.append(image_url)
        return urls

    @staticmethod
    def _normalize_instagram_image_url(url: str) -> str:
        return YtDlpService._normalize_instagram_media_url(url)

    @staticmethod
    def _normalize_instagram_media_url(url: str) -> str:
        return html.unescape(url).replace("\\/", "/")

    @staticmethod
    def _looks_like_instagram_post_image(url: str) -> bool:
        parsed = urlparse(url)
        hostname = (parsed.hostname or "").lower()
        if "cdninstagram.com" not in hostname and "fbcdn.net" not in hostname:
            return False
        path = parsed.path.lower()
        if "profile_pic" in url or "/t51.2885-19/" in path or "/t51.82787-19/" in path:
            return False
        return "/t51." in path and "-15/" in path

    @classmethod
    def _dedupe_instagram_image_urls(cls, urls: list[str]) -> list[str]:
        unique: list[str] = []
        seen: set[str] = set()
        for url in urls:
            image_url = cls._normalize_instagram_image_url(url)
            parsed = urlparse(image_url)
            dedupe_key = Path(parsed.path).name or image_url
            if dedupe_key in seen:
                continue
            seen.add(dedupe_key)
            unique.append(image_url)
        return unique

    @classmethod
    def _extract_json_values_for_key(cls, text: str, key: str) -> list[Any]:
        values: list[Any] = []
        pattern = re.compile(rf'"{re.escape(key)}"\s*:', flags=re.IGNORECASE)
        for match in pattern.finditer(text):
            value_start = match.end()
            while value_start < len(text) and text[value_start].isspace():
                value_start += 1
            raw_json = cls._extract_json_value(text, value_start)
            if raw_json is None:
                continue
            try:
                values.append(json.loads(raw_json))
            except json.JSONDecodeError:
                continue
        return values

    @staticmethod
    def _extract_json_value(text: str, start: int) -> str | None:
        if start >= len(text) or text[start] not in "[{":
            return None

        pairs = {"[": "]", "{": "}"}
        stack = [pairs[text[start]]]
        in_string = False
        escaped = False

        for index in range(start + 1, len(text)):
            char = text[index]
            if in_string:
                if escaped:
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == '"':
                    in_string = False
                continue

            if char == '"':
                in_string = True
            elif char in pairs:
                stack.append(pairs[char])
            elif stack and char == stack[-1]:
                stack.pop()
                if not stack:
                    return text[start : index + 1]

        return None

    @staticmethod
    def _extract_instagram_uploader(text: str | None) -> str | None:
        if not text:
            return None
        match = re.search(r"\(@([^)]+)\)", text)
        if match:
            return match.group(1)
        match = re.search(r"-\s*([A-Za-z0-9._]+)\s+on\s+", text)
        if match:
            return match.group(1)
        return None

    def _fetch_webpage_text(self, url: str, referer: str | None = None) -> str | None:
        headers = {
            "User-Agent": "Mozilla/5.0",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        }
        if referer:
            headers["Referer"] = referer
        request = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                charset = response.headers.get_content_charset() or "utf-8"
                return response.read().decode(charset, "replace")
        except (urllib.error.HTTPError, urllib.error.URLError, OSError):
            return None

    @staticmethod
    def _search_meta_content(webpage: str, names: tuple[str, ...]) -> str | None:
        for name in names:
            pattern = rf'<meta[^>]+(?:property|name)=["\']{re.escape(name)}["\'][^>]+content=["\']([^"\']+)["\']'
            match = re.search(pattern, webpage, flags=re.IGNORECASE | re.DOTALL)
            if match:
                return html.unescape(match.group(1)).strip()
            pattern = rf'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name)=["\']{re.escape(name)}["\']'
            match = re.search(pattern, webpage, flags=re.IGNORECASE | re.DOTALL)
            if match:
                return html.unescape(match.group(1)).strip()
        return None

    @staticmethod
    def _guess_file_extension(url: str) -> str:
        suffix = Path(urlparse(url).path).suffix.lower().lstrip(".")
        if suffix in {"jpg", "jpeg", "png", "webp", "gif", "bmp", "mp4", "mov", "m4a", "mp3", "webm"}:
            return suffix
        return "jpg"

    def _download_direct_file(
        self,
        url: str,
        workdir: Path,
        filename: str,
        *,
        referer: str | None = None,
        media_kind: str = "image",
    ) -> Path:
        headers = {
            "User-Agent": "Mozilla/5.0",
            "Accept": "*/*",
        }
        if referer:
            headers["Referer"] = referer
        request = urllib.request.Request(url, headers=headers)

        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                content_type = (response.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
                if content_type and not self._is_expected_direct_content_type(content_type, media_kind):
                    raise DownloadError(f"unexpected content type: {content_type}")
                dest = workdir / filename
                with dest.open("wb") as handle:
                    shutil.copyfileobj(response, handle)
        except (urllib.error.HTTPError, urllib.error.URLError, OSError) as exc:
            raise DownloadError(self._clean_error(str(exc))) from exc

        return dest

    def _create_video_thumbnail(self, video_file: Path, workdir: Path) -> Path | None:
        output = workdir / "telegram-video-thumbnail.jpg"
        ffmpeg = self._ffmpeg_executable()
        for seek in ("1", "0"):
            for quality in ("6", "10", "14"):
                output.unlink(missing_ok=True)
                command = [
                    ffmpeg,
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-y",
                    "-ss",
                    seek,
                    "-i",
                    str(video_file),
                    "-map",
                    "0:v:0",
                    "-frames:v",
                    "1",
                    "-vf",
                    "scale=320:320:force_original_aspect_ratio=decrease",
                    "-q:v",
                    quality,
                    str(output),
                ]
                try:
                    subprocess.run(
                        command,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        check=True,
                        timeout=20,
                    )
                except (OSError, subprocess.SubprocessError):
                    continue
                if output.exists() and 0 < output.stat().st_size <= 200 * 1024:
                    return output
        output.unlink(missing_ok=True)
        return None

    def _ffmpeg_executable(self) -> str:
        location = self.settings.ffmpeg_location
        if location is None:
            return "ffmpeg"
        if location.is_dir():
            executable = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
            return str(location / executable)
        return str(location)

    @staticmethod
    def _is_expected_direct_content_type(content_type: str, media_kind: str) -> bool:
        if media_kind == "image":
            return content_type.startswith("image/")
        if media_kind == "video":
            return content_type.startswith("video/") or content_type == "application/octet-stream"
        if media_kind == "audio":
            return content_type.startswith("audio/") or content_type == "application/octet-stream"
        return True

    @staticmethod
    def _clean_error(message: str) -> str:
        cleaned = re.sub(r"^ERROR:\s*", "", message, flags=re.IGNORECASE).strip()
        if not cleaned:
            return "Неизвестная ошибка"

        replacements = (
            ("Video unavailable", "Видео недоступно"),
            ("This video is unavailable", "Видео недоступно"),
            ("Private video", "Это приватное видео"),
            ("Unsupported URL", "Эта ссылка не поддерживается"),
            ("Requested format is not available", "Выбранный формат недоступен"),
            ("Sign in to confirm your age", "Нужна авторизация для подтверждения возраста"),
            ("Login required", "Нужна авторизация"),
            ("HTTP Error 403", "Источник вернул ошибку 403"),
            ("HTTP Error 404", "Страница или файл не найдены (404)"),
            ("ffmpeg not found", "ffmpeg не найден"),
            ("Requested format is not available. Use --list-formats for a list of available formats", "Выбранный формат недоступен"),
        )
        translated = cleaned
        for source, target in replacements:
            translated = translated.replace(source, target)
        return translated

    def _build_oversize_error(self, file_size: int) -> str:
        file_size_mb = file_size / (1024 * 1024)
        limit_mb = self.settings.effective_max_upload_size_mb
        if self.settings.local_bot_api_required_for_configured_limit:
            return (
                f"\u0424\u0430\u0439\u043b {file_size_mb:.1f} MB. "
                f"\u041e\u0431\u043b\u0430\u0447\u043d\u044b\u0439 Bot API \u043f\u0440\u0438\u043d\u0438\u043c\u0430\u0435\u0442 \u0434\u043e {limit_mb} MB. "
                "\u0414\u043b\u044f \u0431\u043e\u043b\u044c\u0448\u0438\u0445 \u0444\u0430\u0439\u043b\u043e\u0432 \u0432\u043a\u043b\u044e\u0447\u0438 \u043b\u043e\u043a\u0430\u043b\u044c\u043d\u044b\u0439 telegram-bot-api server (USE_LOCAL_BOT_API=true)."
            )
        return (
            f"\u0424\u0430\u0439\u043b {file_size_mb:.1f} MB. "
            f"\u042d\u0442\u043e \u0431\u043e\u043b\u044c\u0448\u0435 \u0442\u0435\u043a\u0443\u0449\u0435\u0433\u043e \u043b\u0438\u043c\u0438\u0442\u0430 {limit_mb} MB."
        )
    @staticmethod
    def _find_final_file(workdir: Path) -> Path:
        candidates = [
            path
            for path in workdir.rglob("*")
            if path.is_file() and path.suffix.lower() not in _IGNORE_SUFFIXES
        ]
        if not candidates:
            raise DownloadError("Файл был скачан, но итоговый медиафайл не найден.")
        return max(candidates, key=lambda item: item.stat().st_size)
