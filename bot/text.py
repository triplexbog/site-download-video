from __future__ import annotations

from html import escape

from bot.models import DownloadResult, ExtractedMedia, FormatOption
from bot.stats_store import AdminOverview, NamedCount


TELEGRAM_CAPTION_LIMIT = 1024
SUCCESS_TITLE_LIMIT = 650
MEDIA_CARD_TITLE_LIMIT = 1200
MEDIA_PREVIEW_TITLE_LIMIT = 650


def _shorten_text(text: str, limit: int) -> str:
    value = (text or "").strip()
    if len(value) <= limit:
        return value
    return value[: max(0, limit - 3)].rstrip() + "..."


def format_bytes(size: int | None) -> str:
    if size is None:
        return "неизвестно"

    units = ["Б", "КБ", "МБ", "ГБ", "ТБ"]
    value = float(size)
    unit = units[0]
    for unit in units:
        if value < 1024 or unit == units[-1]:
            break
        value /= 1024
    if unit == "Б":
        return f"{int(value)} {unit}"
    return f"{value:.1f} {unit}"


def format_button_size(size: int | None) -> str:
    if size is None:
        return "?"
    value = float(size)
    if value < 1024 * 1024:
        return f"{value / 1024:.1f}K"
    if value < 1024 * 1024 * 1024:
        return f"{value / (1024 * 1024):.1f}M"
    return f"{value / (1024 * 1024 * 1024):.1f}G"


def format_duration(seconds: int | None) -> str:
    if not seconds:
        return "неизвестно"
    hours, remainder = divmod(int(seconds), 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def option_button_text(option: FormatOption) -> str:
    size_label = format_button_size(option.estimated_size)
    if option.media_kind == "video":
        best = " BEST" if option.is_best else ""
        return f"🎬 {option.label}{best} • {size_label}"
    if option.media_kind == "image":
        return f"🖼 {option.label} • {size_label}"
    if option.output_ext.lower() == "m4a":
        return f"🎵 {option.label} • {size_label}"
    return f"🎧 {option.label} • {size_label}"


def option_caption_text(option: FormatOption, size: int | None = None) -> str:
    size_label = format_bytes(size if size is not None else option.estimated_size)
    if option.media_kind == "video":
        best = " BEST" if option.is_best else ""
        return f"🎬 {option.label}{best} • {size_label}"
    if option.media_kind == "image":
        return f"🖼 {option.label} • {size_label}"
    if option.output_ext.lower() == "m4a":
        return f"🎵 {option.label} • {size_label}"
    return f"🎧 {option.label} • {size_label}"


def render_welcome() -> str:
    return (
        "<b>KEO Saver</b>\n\n"
        "Скачивай видео и аудио по ссылке без лишней возни.\n\n"
        "<b>Поддерживаются:</b>\n"
        "YouTube, Instagram, TikTok, VK и другие сайты.\n\n"
        "<b>Что делать:</b>\n"
        "1. Пришли ссылку на ролик или пост.\n"
        "2. Выбери качество видео или формат аудио.\n"
        "3. Получи готовый файл в этом же чате.\n\n"
        "Если источник приватный, возрастной или капризный, может понадобиться <code>cookies.txt</code>."
    )


def render_help() -> str:
    return (
        "<b>Как это работает</b>\n\n"
        "Пришли одну ссылку на видео, пост, рилс, шортс или клип.\n"
        "Бот разберёт доступные форматы и покажет кнопки с вариантами качества.\n\n"
        "<b>Важно:</b>\n"
        "- приватные ссылки могут требовать cookies;\n"
        "- целые плейлисты бот не качает;\n"
        "- иногда сам источник временно режет доступ или скорость."
    )


def render_supported_sites() -> str:
    return (
        "<b>Поддерживаемые сайты</b>\n\n"
        "По факту бот умеет почти всё, что умеет yt-dlp.\n\n"
        "<b>Чаще всего используют:</b>\n"
        "- YouTube\n"
        "- Instagram\n"
        "- TikTok\n"
        "- VK\n"
        "- Twitter / X\n"
        "- Rutube\n"
        "- Twitch clips\n\n"
        "Если ссылка публичная, бот тоже должен справиться."
    )


def render_send_link_hint() -> str:
    return (
        "<b>Жду ссылку</b>\n\n"
        "Пришли одну публичную ссылку с YouTube, Instagram, TikTok, VK или другого сайта."
    )


def render_media_card(media: ExtractedMedia, *, title_limit: int = MEDIA_CARD_TITLE_LIMIT) -> str:
    lines = [
        "<b>Ссылка обработана</b>",
        "",
        f"<b>{escape(_shorten_text(media.title, title_limit))}</b>",
        f"<b>Площадка:</b> {escape(media.source_name)}",
    ]
    if media.uploader:
        lines.append(f"<b>Автор:</b> {escape(media.uploader)}")
    lines.extend(
        [
            f"<b>Длительность:</b> {format_duration(media.duration)}",
            f"<b>Видео:</b> {media.video_options_count} варианта",
            f"<b>Аудио:</b> {media.audio_options_count} варианта",
        ]
    )
    if media.image_options_count:
        lines.append(f"<b>Изображения:</b> {media.image_options_count} варианта")
    lines.extend(
        [
            "",
            "Выбери ниже, что именно отправить.",
        ]
    )
    if media.hidden_oversize_count:
        lines.append(
            f"Скрыто тяжёлых вариантов: {media.hidden_oversize_count}. Они превышают текущий лимит отправки."
        )
    return "\n".join(lines)


def render_media_preview_card(media: ExtractedMedia) -> str:
    title_limit = MEDIA_PREVIEW_TITLE_LIMIT
    while True:
        caption = render_media_card(media, title_limit=title_limit)
        if len(caption) <= TELEGRAM_CAPTION_LIMIT:
            return caption
        if title_limit <= 80:
            return render_media_card(media, title_limit=80)
        title_limit = max(80, title_limit - (len(caption) - TELEGRAM_CAPTION_LIMIT) - 16)


def render_status(title: str, detail: str | None = None) -> str:
    lines = [f"<b>{escape(title)}</b>"]
    if detail:
        lines.extend(["", escape(detail)])
    return "\n".join(lines)


def render_progress(option: FormatOption, percent: str, speed: str | None, eta: str | None) -> str:
    lines = [
        "<b>Скачиваю файл</b>",
        "",
        f"<b>Формат:</b> {escape(option_caption_text(option))}",
        f"<b>Прогресс:</b> {escape(percent)}",
    ]
    if speed:
        lines.append(f"<b>Скорость:</b> {escape(speed)}")
    if eta:
        lines.append(f"<b>Осталось:</b> {escape(eta)}")
    return "\n".join(lines)


def render_success(media: ExtractedMedia, option: FormatOption, result: DownloadResult) -> str:
    source_url = escape(media.webpage_url, quote=True)
    title_limit = SUCCESS_TITLE_LIMIT
    while True:
        caption = (
            f"<b>{escape(_shorten_text(result.title, title_limit))}</b>\n"
            f"Формат: {escape(option_caption_text(option, result.file_size))}\n"
            f"Размер: {format_bytes(result.file_size)}\n"
            f"Источник: <a href=\"{source_url}\">открыть оригинал</a>"
        )
        if len(caption) <= TELEGRAM_CAPTION_LIMIT:
            return caption
        if title_limit <= 80:
            return (
                f"Формат: {escape(option_caption_text(option, result.file_size))}\n"
                f"Размер: {format_bytes(result.file_size)}\n"
                f"Источник: <a href=\"{source_url}\">открыть оригинал</a>"
            )
        title_limit = max(80, title_limit - (len(caption) - TELEGRAM_CAPTION_LIMIT) - 16)


def render_error(message: str) -> str:
    return f"<b>Не удалось обработать ссылку</b>\n\n{escape(message)}"


def render_done_notice() -> str:
    return "Файл отправлен. Если нужен другой формат, просто пришли ссылку ещё раз."


def render_admin_access_denied() -> str:
    return "<b>Доступ запрещён</b>\n\nЭта команда доступна только администраторам бота."


def render_admin_not_configured() -> str:
    return "<b>Админ-панель не настроена</b>\n\nДобавь свой Telegram user id в <code>ADMIN_USER_IDS</code> в .env."


def render_admin_panel(overview: AdminOverview) -> str:
    lines = [
        "<b>Админ-панель</b>",
        "",
        f"<b>Обновлено:</b> {overview.generated_at.strftime('%Y-%m-%d %H:%M:%S')}",
        f"<b>Активных загрузок сейчас:</b> {overview.active_downloads_now}",
        "",
        "<b>Пользователи</b>",
        f"Всего уникальных: {overview.total_users}",
        f"Новых за 24ч: {overview.new_users_24h}",
        f"Новых за 7д: {overview.new_users_7d}",
        f"Активных за 24ч: {overview.active_users_24h}",
        f"Активных за 7д: {overview.active_users_7d}",
        f"Команд /start: {overview.total_starts}",
        "",
        "<b>Ссылки</b>",
        f"Всего запросов: {overview.total_link_requests}",
        f"За 24ч: {overview.link_requests_24h}",
        f"Успешно разобрано: {overview.successful_extractions}",
        f"Ошибок разбора: {overview.failed_extractions}",
        f"Успешность разбора: {overview.extraction_success_rate:.1f}%",
        "",
        "<b>Скачивания</b>",
        f"Всего запусков: {overview.downloads_started}",
        f"Успешно: {overview.successful_downloads}",
        f"Ошибок: {overview.failed_downloads}",
        f"Успешно за 24ч: {overview.successful_downloads_24h}",
        f"Видео: {overview.video_downloads}",
        f"Аудио: {overview.audio_downloads}",
        f"Отправлено документом: {overview.document_uploads}",
        f"Всего трафика: {format_bytes(overview.total_bytes_sent)}",
        f"Средний размер файла: {format_bytes(overview.average_file_size)}",
        f"Успешность скачиваний: {overview.download_success_rate:.1f}%",
        "",
        f"<b>Топ сервисы по скачиваниям:</b> {escape(_format_named_counts(overview.top_download_services))}",
        f"<b>Топ сервисы по ссылкам:</b> {escape(_format_named_counts(overview.top_request_services))}",
        f"<b>Сервисы за 24ч:</b> {escape(_format_named_counts(overview.top_recent_download_services))}",
        f"<b>Частые ошибки:</b> {escape(_format_named_counts(overview.top_errors, empty='нет ошибок'))}",
    ]
    return "\n".join(lines)


def render_admin_report_text(overview: AdminOverview) -> str:
    return "\n".join(
        [
            "KEO Saver admin report",
            "",
            f"Generated at: {overview.generated_at.strftime('%Y-%m-%d %H:%M:%S')}",
            f"Active downloads now: {overview.active_downloads_now}",
            "",
            "Users",
            f"Total unique users: {overview.total_users}",
            f"New users in 24h: {overview.new_users_24h}",
            f"New users in 7d: {overview.new_users_7d}",
            f"Active users in 24h: {overview.active_users_24h}",
            f"Active users in 7d: {overview.active_users_7d}",
            f"/start count: {overview.total_starts}",
            "",
            "Links",
            f"Total requests: {overview.total_link_requests}",
            f"Requests in 24h: {overview.link_requests_24h}",
            f"Successful extractions: {overview.successful_extractions}",
            f"Failed extractions: {overview.failed_extractions}",
            f"Extraction success rate: {overview.extraction_success_rate:.1f}%",
            "",
            "Downloads",
            f"Started: {overview.downloads_started}",
            f"Successful: {overview.successful_downloads}",
            f"Failed: {overview.failed_downloads}",
            f"Successful in 24h: {overview.successful_downloads_24h}",
            f"Video downloads: {overview.video_downloads}",
            f"Audio downloads: {overview.audio_downloads}",
            f"Sent as document: {overview.document_uploads}",
            f"Total bytes sent: {overview.total_bytes_sent}",
            f"Average file size: {overview.average_file_size or 0}",
            f"Download success rate: {overview.download_success_rate:.1f}%",
            "",
            f"Top services by downloads: {_format_named_counts(overview.top_download_services)}",
            f"Top services by links: {_format_named_counts(overview.top_request_services)}",
            f"Top services in 24h: {_format_named_counts(overview.top_recent_download_services)}",
            f"Top errors: {_format_named_counts(overview.top_errors, empty='none')}",
        ]
    )


def _format_named_counts(items: list[NamedCount], *, empty: str = "нет данных") -> str:
    if not items:
        return empty
    return ", ".join(f"{item.name} — {item.count}" for item in items)
