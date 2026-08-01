from __future__ import annotations

import asyncio
import hmac
import logging
import mimetypes
import re
import shutil
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import urlsplit

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.background import BackgroundTask
from dotenv import load_dotenv

from bot.downloader import DownloadError, ExtractionError, OversizeError, YtDlpService
from bot.models import ExtractedMedia, FormatOption
from webapp.config import WebSettings
from webapp.rate_limit import RateLimitExceeded, SlidingWindowLimiter
from webapp.security import (
    UnsafeUrlError,
    normalize_client_ip,
    normalize_supported_url,
    validate_public_destination,
)
from webapp.stores import SessionStore, TicketStore

LOGGER = logging.getLogger("keo.web")
TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{20,80}$")
load_dotenv()


class ExtractRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    url: str = Field(min_length=10, max_length=2048)


class TicketRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    session: str = Field(min_length=20, max_length=80)
    option_key: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9_-]+$")
    rights_confirmed: bool


def _format_option(option: FormatOption) -> dict[str, Any]:
    return {
        "key": option.key,
        "label": option.label,
        "kind": option.media_kind,
        "extension": option.output_ext.upper(),
        "estimated_size": option.estimated_size,
        "height": option.height,
        "quality_note": option.quality_note,
        "is_best": option.is_best,
    }


def _format_media(media: ExtractedMedia, session_token: str) -> dict[str, Any]:
    thumbnail = media.thumbnail_url
    if thumbnail:
        parsed = urlsplit(thumbnail)
        if parsed.scheme not in {"http", "https"}:
            thumbnail = None
    return {
        "session": session_token,
        "title": media.title,
        "source": media.source_name,
        "duration": media.duration,
        "uploader": media.uploader,
        "thumbnail_url": thumbnail,
        "hidden_oversize_count": media.hidden_oversize_count,
        "options": [_format_option(option) for option in media.options],
    }


def _safe_filename(title: str, extension: str) -> str:
    cleaned = "".join(character for character in title if character.isalnum() or character in " ._-()")
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" ._-")[:120] or "keo-saver"
    safe_extension = re.sub(r"[^A-Za-z0-9]", "", extension.lower())[:8] or "mp4"
    return f"{cleaned}.{safe_extension}"


def _rate_policy(path: str, method: str) -> tuple[int, int, str]:
    if method == "POST" and path == "/api/extract":
        return 12, 600, "extract"
    if method == "POST" and path == "/api/tickets":
        return 30, 600, "tickets"
    if method == "GET" and path.startswith("/api/download/"):
        return 12, 600, "download"
    return 120, 60, "general"


def create_app(settings: WebSettings | None = None) -> FastAPI:
    config = settings or WebSettings.from_env()
    config.download_dir.mkdir(parents=True, exist_ok=True)
    downloader = YtDlpService(config.as_downloader_settings())
    sessions = SessionStore(config.session_ttl_minutes * 60, config.max_sessions)
    tickets = TicketStore(config.ticket_ttl_seconds, config.max_sessions * 2)
    limiter = SlidingWindowLimiter()
    download_guard = asyncio.Semaphore(config.concurrent_downloads)

    app = FastAPI(
        title="KEO Saver API",
        version="1.0.0",
        docs_url="/docs" if config.environment != "production" else None,
        redoc_url=None,
        openapi_url="/openapi.json" if config.environment != "production" else None,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(config.allowed_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "Accept"],
        max_age=600,
    )

    @app.middleware("http")
    async def security_middleware(request: Request, call_next):
        if request.method in {"POST", "PUT", "PATCH"}:
            content_length = request.headers.get("content-length")
            if content_length:
                try:
                    request_size = int(content_length)
                except ValueError:
                    return JSONResponse({"detail": "Некорректный размер запроса."}, status_code=400)
                if request_size < 0 or request_size > 16_384:
                    return JSONResponse({"detail": "Запрос слишком большой."}, status_code=413)

        if request.url.path != "/health" and config.shared_secret:
            supplied = request.headers.get("x-downloader-key", "")
            if not hmac.compare_digest(supplied, config.shared_secret):
                return JSONResponse({"detail": "Доступ запрещён."}, status_code=403)

        origin = request.headers.get("origin")
        if request.method in {"POST", "PUT", "PATCH", "DELETE"} and origin:
            normalized_origin = origin.rstrip("/").lower()
            if normalized_origin not in {item.rstrip("/").lower() for item in config.allowed_origins}:
                return JSONResponse({"detail": "Источник запроса не разрешён."}, status_code=403)

        remote = request.client.host if request.client else "unknown"
        forwarded = request.headers.get("x-keo-client-ip") if config.trust_proxy_headers else None
        client_ip = normalize_client_ip(forwarded, remote)
        limit, window, bucket = _rate_policy(request.url.path, request.method)
        try:
            limiter.check(f"{bucket}:{client_ip}", limit, window)
        except RateLimitExceeded as exc:
            return JSONResponse(
                {"detail": str(exc)},
                status_code=429,
                headers={"Retry-After": str(exc.retry_after)},
            )

        response = await call_next(request)
        response.headers.setdefault("Cache-Control", "no-store")
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        return response

    @app.exception_handler(UnsafeUrlError)
    async def unsafe_url_handler(_request: Request, exc: UnsafeUrlError):
        return JSONResponse({"detail": str(exc)}, status_code=422)

    @app.exception_handler(ExtractionError)
    async def extraction_error_handler(_request: Request, exc: ExtractionError):
        return JSONResponse({"detail": str(exc) or "Не удалось обработать ссылку."}, status_code=422)

    @app.exception_handler(DownloadError)
    async def download_error_handler(_request: Request, exc: DownloadError):
        return JSONResponse({"detail": str(exc) or "Не удалось скачать файл."}, status_code=502)

    @app.exception_handler(OversizeError)
    async def oversize_error_handler(_request: Request, exc: OversizeError):
        return JSONResponse({"detail": str(exc)}, status_code=413)

    @app.get("/health", include_in_schema=False)
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/api/extract")
    async def extract_media(payload: ExtractRequest) -> dict[str, Any]:
        normalized = normalize_supported_url(payload.url, config.supported_hosts)
        await validate_public_destination(normalized)
        try:
            media = await asyncio.wait_for(
                asyncio.to_thread(downloader.extract, normalized),
                timeout=config.extraction_timeout_seconds,
            )
        except TimeoutError as exc:
            raise HTTPException(status_code=504, detail="Сервис отвечает слишком долго. Попробуйте ещё раз.") from exc
        token = sessions.put(media)
        return _format_media(media, token)

    @app.post("/api/tickets")
    async def create_ticket(payload: TicketRequest) -> dict[str, str | int]:
        if not payload.rights_confirmed:
            raise HTTPException(status_code=422, detail="Подтвердите право на скачивание контента.")
        if not TOKEN_RE.fullmatch(payload.session):
            raise HTTPException(status_code=404, detail="Сессия не найдена.")
        media = sessions.get(payload.session)
        if media is None or media.option_by_key(payload.option_key) is None:
            raise HTTPException(status_code=404, detail="Вариант скачивания устарел. Обработайте ссылку заново.")
        token = tickets.issue(payload.session, payload.option_key)
        return {"download_url": f"/api/download/{token}", "expires_in": config.ticket_ttl_seconds}

    @app.get("/api/download/{ticket_token}")
    async def download_media(
        ticket_token: str,
        range_header: Annotated[str | None, Header(alias="Range")] = None,
    ):
        if range_header:
            raise HTTPException(status_code=416, detail="Повторная загрузка по диапазонам не поддерживается.")
        if not TOKEN_RE.fullmatch(ticket_token):
            raise HTTPException(status_code=404, detail="Ссылка на скачивание недействительна.")
        ticket = tickets.consume(ticket_token)
        if ticket is None:
            raise HTTPException(status_code=410, detail="Ссылка на скачивание истекла или уже использована.")
        media = sessions.get(ticket.session_token)
        if media is None:
            raise HTTPException(status_code=410, detail="Сессия истекла. Обработайте ссылку заново.")
        option = media.option_by_key(ticket.option_key)
        if option is None:
            raise HTTPException(status_code=404, detail="Формат больше недоступен.")

        def progress_guard(progress: dict[str, Any]) -> None:
            downloaded = int(progress.get("downloaded_bytes") or 0)
            expected = int(progress.get("total_bytes") or progress.get("total_bytes_estimate") or 0)
            limit = config.max_file_size_mb * 1024 * 1024
            if downloaded > limit or expected > limit:
                raise OversizeError(f"Файл превышает лимит {config.max_file_size_mb} MB.")

        async with download_guard:
            result = await asyncio.to_thread(downloader.download, media, option, progress_guard)

        filename = _safe_filename(media.title, option.output_ext)
        media_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
        return FileResponse(
            path=result.file_path,
            filename=filename,
            media_type=media_type,
            background=BackgroundTask(shutil.rmtree, result.workdir, ignore_errors=True),
            headers={
                "Cache-Control": "private, no-store, max-age=0",
                "X-Content-Type-Options": "nosniff",
            },
        )

    return app


app = create_app()


def run() -> None:
    import uvicorn

    settings = WebSettings.from_env()
    uvicorn.run("webapp.main:app", host=settings.host, port=settings.port, proxy_headers=False)


if __name__ == "__main__":
    run()
