from __future__ import annotations

from aiogram.types import InlineKeyboardMarkup, KeyboardButton, ReplyKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from bot.models import ExtractedMedia
from bot.text import option_button_text


def build_option_keyboard(token: str, media: ExtractedMedia) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for option in media.options:
        builder.button(
            text=option_button_text(option),
            callback_data=f"dl:{token}:{option.key}",
        )
    row_sizes: list[int] = []
    remaining = len(media.options)
    while remaining > 2:
        row_sizes.append(2)
        remaining -= 2
    if remaining:
        row_sizes.append(remaining)
    builder.adjust(*row_sizes)
    return builder.as_markup()


def build_result_keyboard(token: str, source_url: str) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="Открыть оригинал", url=source_url)
    builder.button(text="Выбрать другой формат", callback_data=f"menu:{token}")
    builder.adjust(1, 1)
    return builder.as_markup()


def build_main_menu_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [
                KeyboardButton(text="Как это работает"),
                KeyboardButton(text="Поддерживаемые сайты"),
            ]
        ],
        resize_keyboard=True,
        is_persistent=True,
        input_field_placeholder="Вставь ссылку на видео или Reels / Shorts / TikTok...",
    )


def build_admin_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="Обновить", callback_data="admin:refresh")
    builder.button(text="ID в TXT", callback_data="admin:users")
    builder.button(text="Отчёт TXT", callback_data="admin:report")
    builder.adjust(2, 1)
    return builder.as_markup()
