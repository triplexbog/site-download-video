from __future__ import annotations

import asyncio
import logging
import re
import shutil
import tempfile
import time
from pathlib import Path
from typing import Any

from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.client.telegram import TelegramAPIServer
from aiogram.enums import ChatType, ParseMode
from aiogram.exceptions import TelegramBadRequest, TelegramNetworkError, TelegramRetryAfter
from aiogram.filters import Command, CommandStart
from aiogram.types import CallbackQuery, FSInputFile, Message, User

from bot.config import Settings
from bot.downloader import DownloadError, ExtractionError, OversizeError, YtDlpService
from bot.keyboards import (
    build_admin_keyboard,
    build_main_menu_keyboard,
    build_option_keyboard,
    build_result_keyboard,
)
from bot.models import ExtractedMedia, FormatOption
from bot.session_store import SessionStore
from bot.stats_store import StatsStore
from bot.text import (
    render_admin_access_denied,
    render_admin_not_configured,
    render_admin_panel,
    render_admin_report_text,
    render_done_notice,
    render_error,
    render_help,
    render_media_card,
    render_media_preview_card,
    render_progress,
    render_send_link_hint,
    render_status,
    render_success,
    render_supported_sites,
    render_welcome,
)

LOGGER = logging.getLogger(__name__)
URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)
START_IMAGE_PATH = Path(__file__).resolve().parent.parent / "assets" / "start-card.png"
HOW_IT_WORKS_TEXT = "Как это работает"
SUPPORTED_SITES_TEXT = "Поддерживаемые сайты"


class StatusReporter:
    def __init__(self, message: Message, option: FormatOption, interval_seconds: float) -> None:
        self._message = message
        self._option = option
        self._interval_seconds = interval_seconds
        self._loop = asyncio.get_running_loop()
        self._queue: asyncio.Queue[str | None] = asyncio.Queue()
        self._worker = asyncio.create_task(self._run())
        self._last_emit = 0.0
        self._last_text = ""

    async def start(self) -> None:
        await self.push(render_status("Подготавливаю загрузку", f"Выбранный формат: {self._option.label}"))

    async def finish_upload(self) -> None:
        await self.push(render_status("Отправляю в Telegram", "Файл уже готов и загружается обратно в чат."))

    async def fail(self, message: str) -> None:
        await self.push(render_error(message))

    async def done(self) -> None:
        await self._queue.put(None)
        await self._worker

    async def push(self, text: str) -> None:
        await self._queue.put(text)

    def push_from_thread(self, payload: dict[str, Any]) -> None:
        status = payload.get("status")
        now = time.monotonic()
        if status == "downloading":
            if now - self._last_emit < self._interval_seconds:
                return
            downloaded = payload.get("downloaded_bytes")
            total = payload.get("total_bytes") or payload.get("total_bytes_estimate")
            percent = self._format_percent(downloaded, total)
            speed = self._format_speed(payload.get("speed"))
            eta = self._format_eta(payload.get("eta"))
            text = render_progress(self._option, percent, speed, eta)
            self._last_emit = now
        elif status == "finished":
            text = render_status("Собираю итоговый файл", "Загрузка завершена. Подготавливаю финальный результат.")
        else:
            return
        self._loop.call_soon_threadsafe(self._queue.put_nowait, text)

    async def _run(self) -> None:
        while True:
            text = await self._queue.get()
            if text is None:
                return
            if text == self._last_text:
                continue
            try:
                await self._message.edit_text(text)
                self._last_text = text
            except TelegramBadRequest:
                continue

    @staticmethod
    def _format_percent(downloaded: Any, total: Any) -> str:
        if not downloaded or not total:
            return "в процессе"
        return f"{downloaded / total * 100:.1f}%"

    @staticmethod
    def _format_speed(speed: Any) -> str | None:
        if not speed:
            return None
        if speed < 1024:
            return f"{speed:.0f} Б/с"
        if speed < 1024 * 1024:
            return f"{speed / 1024:.1f} КБ/с"
        return f"{speed / (1024 * 1024):.1f} МБ/с"

    @staticmethod
    def _format_eta(eta: Any) -> str | None:
        if eta is None:
            return None
        seconds = int(eta)
        if seconds < 60:
            return f"{seconds} с"
        minutes, secs = divmod(seconds, 60)
        hours, minutes = divmod(minutes, 60)
        if hours:
            return f"{hours} ч {minutes} мин"
        return f"{minutes} мин {secs} с"


class DownloadBotApp:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.dispatcher = Dispatcher()
        self.router = Router()
        self.dispatcher.include_router(self.router)
        self.store = SessionStore(settings.session_ttl_minutes)
        self.stats = StatsStore(settings.stats_db_path)
        self.downloader = YtDlpService(settings)
        self.download_guard = asyncio.Semaphore(settings.concurrent_downloads)
        self.active_tokens: set[tuple[int, str]] = set()
        self._register_handlers()

    async def run(self) -> None:
        bot = self._build_bot()
        LOGGER.info("Бот запущен. Режим локального Bot API: %s", self.settings.use_local_bot_api)
        await self.dispatcher.start_polling(bot)

    def _build_bot(self) -> Bot:
        defaults = DefaultBotProperties(parse_mode=ParseMode.HTML)
        if self.settings.use_local_bot_api:
            session = AiohttpSession(
                api=TelegramAPIServer.from_base(self.settings.bot_api_server, is_local=True),
                timeout=self.settings.bot_api_timeout_seconds,
            )
            return Bot(token=self.settings.bot_token, session=session, default=defaults)
        return Bot(token=self.settings.bot_token, default=defaults)

    def _register_handlers(self) -> None:
        @self.router.message(CommandStart())
        async def start_handler(message: Message) -> None:
            self._touch_message_user(message)
            if message.from_user:
                self.stats.record_start(message.from_user.id, message.chat.id, self._chat_type_value(message.chat.type))

            keyboard = build_main_menu_keyboard()
            caption = render_welcome()
            if START_IMAGE_PATH.exists():
                await message.answer_photo(photo=FSInputFile(START_IMAGE_PATH), caption=caption, reply_markup=keyboard)
            else:
                await message.answer(caption, reply_markup=keyboard)

        @self.router.message(Command("help"))
        async def help_handler(message: Message) -> None:
            self._touch_message_user(message)
            await message.answer(render_help(), reply_markup=build_main_menu_keyboard())

        @self.router.message(Command("myid"))
        async def myid_handler(message: Message) -> None:
            self._touch_message_user(message)
            if message.from_user is None:
                await message.answer("Не удалось определить user id.")
                return
            await message.answer(f"Твой Telegram user id: <code>{message.from_user.id}</code>")

        @self.router.message(Command("admin"))
        async def admin_handler(message: Message) -> None:
            self._touch_message_user(message)
            if not self.settings.admin_user_ids:
                await message.answer(render_admin_not_configured() + "\n\nПодсказка: используй /myid.")
                return
            if not self._is_admin(message.from_user):
                await message.answer(render_admin_access_denied())
                return
            await message.answer(
                render_admin_panel(self.stats.build_overview(len(self.active_tokens))),
                reply_markup=build_admin_keyboard(),
            )

        @self.router.message(F.text)
        async def text_handler(message: Message) -> None:
            self._touch_message_user(message)
            if message.text and message.text.startswith("/"):
                return
            text = (message.text or "").strip()
            if text == HOW_IT_WORKS_TEXT:
                await message.answer(render_help(), reply_markup=build_main_menu_keyboard())
                return
            if text == SUPPORTED_SITES_TEXT:
                await message.answer(render_supported_sites(), reply_markup=build_main_menu_keyboard())
                return

            url = self._extract_first_url(text)
            if not url:
                if message.chat.type == ChatType.PRIVATE:
                    await message.answer(render_send_link_hint(), reply_markup=build_main_menu_keyboard())
                return
            await self._handle_media_url(message, url)

        @self.router.callback_query(F.data.startswith("dl:"))
        async def callback_handler(callback: CallbackQuery) -> None:
            self._touch_callback_user(callback)
            parts = (callback.data or "").split(":", 2)
            if len(parts) != 3:
                await callback.answer("Повреждённые данные кнопки.", show_alert=True)
                return
            _, token, option_key = parts
            session = self.store.get(token)
            if session is None:
                await callback.answer("Выбор устарел. Отправьте ссылку заново.", show_alert=True)
                return

            option = session.media.option_by_key(option_key)
            if option is None:
                await callback.answer("Формат не найден. Отправьте ссылку заново.", show_alert=True)
                return

            actor_id = callback.from_user.id if callback.from_user else 0
            download_key = (actor_id, token)
            if download_key in self.active_tokens:
                await callback.answer("Этот файл уже скачивается.", show_alert=True)
                return

            if callback.message is None:
                await callback.answer("Сообщение с кнопками не найдено.", show_alert=True)
                return

            await callback.answer(f"Выбрано: {option.label}")
            self.active_tokens.add(download_key)
            status_message = await callback.message.answer(
                render_status("Поставлено в очередь", f"{option.label} начнёт скачиваться, как только освободится слот.")
            )

            try:
                async with self.download_guard:
                    await self._download_and_send(
                        source_message=callback.message,
                        status_message=status_message,
                        media=session.media,
                        option=option,
                        token=token,
                        actor=callback.from_user,
                    )
            finally:
                self.active_tokens.discard(download_key)

        @self.router.callback_query(F.data.startswith("menu:"))
        async def reopen_menu_handler(callback: CallbackQuery) -> None:
            self._touch_callback_user(callback)
            token = (callback.data or "").split(":", 1)[1]
            session = self.store.get(token)
            if session is None:
                await callback.answer("Меню устарело. Пришли ссылку заново.", show_alert=True)
                return
            if callback.message is None:
                await callback.answer("Сообщение с кнопками не найдено.", show_alert=True)
                return
            await callback.answer("Показываю доступные форматы")
            await callback.message.answer(
                render_media_card(session.media),
                reply_markup=build_option_keyboard(token, session.media),
                disable_web_page_preview=True,
            )

        @self.router.callback_query(F.data.startswith("admin:"))
        async def admin_callback_handler(callback: CallbackQuery) -> None:
            self._touch_callback_user(callback)
            if not self.settings.admin_user_ids:
                await callback.answer("ADMIN_USER_IDS не настроен.", show_alert=True)
                return
            if not self._is_admin(callback.from_user):
                await callback.answer("Доступ запрещён.", show_alert=True)
                return
            if callback.message is None:
                await callback.answer("Сообщение админки не найдено.", show_alert=True)
                return

            action = (callback.data or "").split(":", 1)[1]
            if action == "refresh":
                await callback.answer("Обновляю статистику")
                await callback.message.edit_text(
                    render_admin_panel(self.stats.build_overview(len(self.active_tokens))),
                    reply_markup=build_admin_keyboard(),
                )
                return
            if action == "users":
                await callback.answer("Готовлю users.txt")
                await self._send_admin_export(
                    callback.message,
                    "users.txt",
                    self.stats.export_user_ids(),
                    "Экспорт user id пользователей бота",
                )
                return
            if action == "report":
                await callback.answer("Готовлю admin-report.txt")
                overview = self.stats.build_overview(len(self.active_tokens))
                await self._send_admin_export(
                    callback.message,
                    "admin-report.txt",
                    render_admin_report_text(overview),
                    "Экспорт статистики бота",
                )
                return
            await callback.answer("Неизвестное действие.", show_alert=True)

    async def _handle_media_url(self, message: Message, url: str) -> None:
        request_id = None
        if message.from_user:
            request_id = self.stats.record_link_request(
                user_id=message.from_user.id,
                chat_id=message.chat.id,
                chat_type=self._chat_type_value(message.chat.type),
                url=url,
            )

        progress_message = await message.answer(
            render_status("Разбираю ссылку", "Получаю метаданные и доступные форматы.")
        )
        try:
            media = await asyncio.to_thread(self.downloader.extract, url)
        except ExtractionError as exc:
            if request_id is not None:
                self.stats.mark_link_request_failure(request_id, str(exc))
            await progress_message.edit_text(render_error(str(exc)))
            return
        except Exception as exc:  # pragma: no cover - defensive branch
            LOGGER.exception("Непредвиденная ошибка при извлечении данных")
            if request_id is not None:
                self.stats.mark_link_request_failure(request_id, str(exc))
            await progress_message.edit_text(render_error(f"Непредвиденная ошибка: {exc}"))
            return

        if request_id is not None:
            self.stats.mark_link_request_success(request_id, media.source_name, media.title)

        session = self.store.put(media)
        card_text = render_media_card(media)
        keyboard = build_option_keyboard(session.token, media)

        if media.thumbnail_url:
            try:
                await asyncio.wait_for(
                    message.answer_photo(
                        photo=media.thumbnail_url,
                        caption=render_media_preview_card(media),
                        reply_markup=keyboard,
                    ),
                    timeout=5,
                )
                await progress_message.delete()
                return
            except (TelegramNetworkError, TelegramRetryAfter, asyncio.TimeoutError):
                LOGGER.warning("Не удалось отправить превью для %s", media.webpage_url)
            except TelegramBadRequest:
                LOGGER.warning("Telegram отклонил превью для %s", media.webpage_url)

        await progress_message.edit_text(card_text, reply_markup=keyboard, disable_web_page_preview=True)

    async def _download_and_send(
        self,
        source_message: Message,
        status_message: Message,
        media: ExtractedMedia,
        option: FormatOption,
        token: str,
        actor: User | None,
    ) -> None:
        reporter = StatusReporter(status_message, option, self.settings.status_update_interval)
        await reporter.start()

        download_id = None
        if actor is not None:
            download_id = self.stats.record_download_started(
                user_id=actor.id,
                chat_id=source_message.chat.id,
                chat_type=self._chat_type_value(source_message.chat.type),
                source_name=media.source_name,
                title=media.title,
                media_kind=option.media_kind,
                option_label=option.label,
            )

        result = None
        try:
            result = await asyncio.to_thread(self.downloader.download, media, option, reporter.push_from_thread)
            await reporter.finish_upload()
            caption = render_success(media, option, result)
            input_file = FSInputFile(result.file_path)
            result_keyboard = build_result_keyboard(token, media.webpage_url)

            upload_mode = "document"
            if option.media_kind == "video" and result.upload_as_video:
                upload_mode = "video"
                thumbnail_file = FSInputFile(result.thumbnail_path) if result.thumbnail_path else None
                try:
                    await source_message.answer_video(
                        video=input_file,
                        thumbnail=thumbnail_file,
                        caption=caption,
                        duration=result.duration,
                        supports_streaming=True,
                        reply_markup=result_keyboard,
                    )
                except TelegramBadRequest:
                    if thumbnail_file is None:
                        raise
                    LOGGER.warning("Telegram РѕС‚РєР»РѕРЅРёР» thumbnail РґР»СЏ %s", media.webpage_url)
                    await source_message.answer_video(
                        video=FSInputFile(result.file_path),
                        caption=caption,
                        duration=result.duration,
                        supports_streaming=True,
                        reply_markup=result_keyboard,
                    )
            elif option.media_kind == "audio":
                upload_mode = "audio"
                await source_message.answer_audio(
                    audio=input_file,
                    caption=caption,
                    duration=result.duration,
                    title=result.title,
                    performer=media.uploader,
                    reply_markup=result_keyboard,
                )
            else:
                await source_message.answer_document(
                    document=input_file,
                    caption=caption,
                    reply_markup=result_keyboard,
                )

            if download_id is not None:
                self.stats.mark_download_success(download_id, result.file_size, result.duration, upload_mode)
            await reporter.push(render_done_notice())
        except OversizeError as exc:
            if download_id is not None:
                self.stats.mark_download_failure(download_id, str(exc))
            await reporter.fail(str(exc))
        except (DownloadError, TelegramBadRequest, TelegramNetworkError) as exc:
            normalized = self._normalize_runtime_error(exc)
            if download_id is not None:
                self.stats.mark_download_failure(download_id, normalized)
            await reporter.fail(normalized)
        except Exception as exc:  # pragma: no cover - defensive branch
            LOGGER.exception("Непредвиденная ошибка при загрузке или отправке")
            if download_id is not None:
                self.stats.mark_download_failure(download_id, str(exc))
            await reporter.fail(f"Непредвиденная ошибка: {exc}")
        finally:
            await reporter.done()
            if result is not None:
                shutil.rmtree(result.workdir, ignore_errors=True)

    async def _send_admin_export(
        self,
        message: Message,
        filename: str,
        content: str,
        caption: str,
    ) -> None:
        temp_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".txt", delete=False) as handle:
                handle.write(content)
                temp_path = Path(handle.name)
            await message.answer_document(
                document=FSInputFile(temp_path, filename=filename),
                caption=caption,
            )
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)

    def _touch_message_user(self, message: Message) -> None:
        self._touch_user(message.from_user, self._chat_type_value(message.chat.type))

    def _touch_callback_user(self, callback: CallbackQuery) -> None:
        chat_type = self._chat_type_value(callback.message.chat.type) if callback.message else None
        self._touch_user(callback.from_user, chat_type)

    def _touch_user(self, user: User | None, chat_type: str | None) -> None:
        if user is None or user.is_bot:
            return
        self.stats.touch_user(
            user_id=user.id,
            username=user.username,
            first_name=user.first_name,
            last_name=user.last_name,
            chat_type=chat_type,
        )

    def _is_admin(self, user: User | None) -> bool:
        return user is not None and user.id in self.settings.admin_user_ids

    def _normalize_runtime_error(self, exc: Exception) -> str:
        message = str(exc).strip()
        if "request entity too large" not in message.lower():
            return message

        limit_mb = self.settings.effective_max_upload_size_mb
        if self.settings.local_bot_api_required_for_configured_limit:
            return (
                "Telegram отклонил файл: "
                f"облачный Bot API принимает до {limit_mb} MB. "
                "Для больших файлов включи локальный telegram-bot-api server (USE_LOCAL_BOT_API=true)."
            )
        return f"Telegram отклонил файл: превышен лимит {limit_mb} MB."

    @staticmethod
    def _extract_first_url(text: str) -> str | None:
        match = URL_RE.search(text)
        if match is None:
            return None
        return match.group(0).rstrip(")]}>.,")

    @staticmethod
    def _chat_type_value(chat_type: ChatType | str | None) -> str | None:
        if chat_type is None:
            return None
        if isinstance(chat_type, str):
            return chat_type
        return chat_type.value


async def run_bot() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
    settings = Settings.from_env()
    if settings.max_upload_size_mb != settings.effective_max_upload_size_mb:
        LOGGER.warning(
            "Текущий режим Telegram API ограничивает отправку %s MB вместо запрошенных %s MB. "
            "Для файлов больше 50 MB включи локальный telegram-bot-api server.",
            settings.effective_max_upload_size_mb,
            settings.max_upload_size_mb,
        )
    app = DownloadBotApp(settings)
    await app.run()
