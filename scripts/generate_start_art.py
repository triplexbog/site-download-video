from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont


ROOT = Path(__file__).resolve().parents[1]
ASSETS_DIR = ROOT / "assets"
START_CARD = ASSETS_DIR / "start-card.png"
START_STICKER = ASSETS_DIR / "sticker-start.webp"
DONE_STICKER = ASSETS_DIR / "sticker-done.webp"


def load_font(name: str, size: int) -> ImageFont.FreeTypeFont:
    path = Path("C:/Windows/Fonts") / name
    return ImageFont.truetype(str(path), size=size)


def make_vertical_gradient(size: tuple[int, int], top: tuple[int, int, int], bottom: tuple[int, int, int]) -> Image.Image:
    width, height = size
    image = Image.new("RGB", size, top)
    draw = ImageDraw.Draw(image)
    for y in range(height):
        factor = y / max(height - 1, 1)
        color = tuple(int(top[i] + (bottom[i] - top[i]) * factor) for i in range(3))
        draw.line((0, y, width, y), fill=color)
    return image


def add_glow(base: Image.Image, box: tuple[int, int, int, int], color: tuple[int, int, int, int], blur: int) -> None:
    layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    draw.ellipse(box, fill=color)
    layer = layer.filter(ImageFilter.GaussianBlur(blur))
    base.alpha_composite(layer)


def draw_chip(draw: ImageDraw.ImageDraw, x: int, y: int, text: str, fill: tuple[int, int, int]) -> None:
    font = load_font("segoeuib.ttf", 24)
    bbox = draw.textbbox((0, 0), text, font=font)
    width = bbox[2] - bbox[0] + 42
    height = 42
    draw.rounded_rectangle((x, y, x + width, y + height), radius=21, fill=fill)
    draw.text((x + 21, y + 8), text, font=font, fill=(16, 21, 28))


def draw_phone_button(
    draw: ImageDraw.ImageDraw,
    x: int,
    y: int,
    width: int,
    text: str,
    fill: tuple[int, int, int],
    text_fill: tuple[int, int, int],
) -> None:
    font = load_font("bahnschrift.ttf", 26)
    draw.rounded_rectangle((x, y, x + width, y + 62), radius=24, fill=fill)
    bbox = draw.textbbox((0, 0), text, font=font)
    text_width = bbox[2] - bbox[0]
    draw.text((x + (width - text_width) / 2, y + 16), text, font=font, fill=text_fill)


def render_start_card() -> None:
    width, height = 1600, 980
    bg = make_vertical_gradient((width, height), (14, 18, 34), (39, 25, 44)).convert("RGBA")
    add_glow(bg, (-160, 520, 560, 1160), (245, 148, 81, 160), 150)
    add_glow(bg, (1180, -140, 1730, 430), (86, 173, 255, 120), 120)
    add_glow(bg, (680, 580, 1420, 1140), (254, 124, 68, 110), 130)

    overlay = Image.new("RGBA", bg.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    draw.rounded_rectangle((68, 74, width - 68, height - 78), radius=42, fill=(20, 23, 39, 155), outline=(255, 255, 255, 18), width=2)
    draw.rounded_rectangle((100, 110, 900, 760), radius=32, fill=(23, 27, 43, 155), outline=(107, 93, 140, 30), width=1)
    draw.rounded_rectangle((950, 120, 1332, 760), radius=34, fill=(245, 244, 249, 240))

    title_font = load_font("segoeuib.ttf", 72)
    lead_font = load_font("segoeui.ttf", 30)
    body_font = load_font("segoeui.ttf", 28)
    small_font = load_font("segoeui.ttf", 24)
    phone_small = load_font("segoeui.ttf", 18)
    phone_title = load_font("segoeuib.ttf", 24)

    draw.text((140, 162), "KEO SAVER", font=title_font, fill=(246, 248, 255))
    draw.text((140, 258), "Скачивай видео и аудио по ссылке\nв пару нажатий.", font=lead_font, fill=(214, 220, 235), spacing=10)

    body = (
        "YouTube, Instagram, TikTok, VK\n"
        "и всё, что поддерживает yt-dlp.\n\n"
        "Бот сам покажет качество видео,\n"
        "MP3 и M4A, а потом отправит\n"
        "готовый файл прямо в чат."
    )
    draw.multiline_text((140, 352), body, font=body_font, fill=(235, 239, 248), spacing=12)

    draw_chip(draw, 140, 620, "YOUTUBE", (255, 134, 94))
    draw_chip(draw, 285, 620, "INSTAGRAM", (255, 179, 89))
    draw_chip(draw, 472, 620, "TIKTOK", (105, 231, 197))
    draw_chip(draw, 604, 620, "VK", (116, 167, 255))

    draw.text((140, 700), "Стильно. Быстро. Без лишних действий.", font=small_font, fill=(189, 198, 216))

    draw.rounded_rectangle((980, 150, 1302, 718), radius=30, fill=(30, 32, 49))
    draw.rounded_rectangle((1004, 186, 1278, 254), radius=20, fill=(248, 247, 251))
    draw.text((1035, 204), "Ссылка обработана", font=phone_title, fill=(32, 35, 48))
    draw.text((1038, 236), "Reels / Shorts / TikTok / Video", font=phone_small, fill=(95, 101, 118))

    draw.rounded_rectangle((1004, 282, 1278, 326), radius=18, fill=(51, 58, 86))
    draw.text((1026, 294), "https://...", font=phone_small, fill=(215, 220, 232))

    draw_phone_button(draw, 1030, 362, 222, "VIDEO 1080P BEST", (250, 198, 75), (30, 31, 37))
    draw_phone_button(draw, 1030, 440, 222, "VIDEO 720P", (246, 129, 106), (29, 30, 37))
    draw_phone_button(draw, 1030, 518, 222, "AUDIO MP3 320", (121, 233, 194), (28, 34, 37))
    draw_phone_button(draw, 1030, 596, 222, "AUDIO M4A", (116, 161, 255), (26, 31, 40))

    draw.text((140, 804), "Повторяет старый удобный сценарий: ссылка -> выбор -> файл.", font=small_font, fill=(201, 209, 223))

    bg.alpha_composite(overlay)
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    bg.save(START_CARD, format="PNG", optimize=True)


def render_sticker(path: Path, label: str, accent: tuple[int, int, int], icon: str) -> None:
    size = 512
    base = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    shadow = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    shadow_draw = ImageDraw.Draw(shadow)
    shadow_draw.ellipse((64, 64, 448, 448), fill=(0, 0, 0, 135))
    shadow = shadow.filter(ImageFilter.GaussianBlur(24))
    base.alpha_composite(shadow)

    draw = ImageDraw.Draw(base)
    draw.ellipse((74, 74, 438, 438), fill=(24, 28, 43, 245))
    draw.ellipse((92, 92, 420, 420), fill=accent + (255,))
    draw.ellipse((126, 126, 386, 386), fill=(17, 22, 34, 245))

    icon_font = load_font("segoeuib.ttf", 136)
    label_font = load_font("segoeuib.ttf", 50)
    sub_font = load_font("bahnschrift.ttf", 28)

    icon_box = draw.textbbox((0, 0), icon, font=icon_font)
    icon_width = icon_box[2] - icon_box[0]
    draw.text(((size - icon_width) / 2, 128), icon, font=icon_font, fill=accent + (255,))

    label_box = draw.textbbox((0, 0), label, font=label_font)
    label_width = label_box[2] - label_box[0]
    draw.text(((size - label_width) / 2, 294), label, font=label_font, fill=(244, 247, 255))

    sub = "media bot"
    sub_box = draw.textbbox((0, 0), sub, font=sub_font)
    sub_width = sub_box[2] - sub_box[0]
    draw.text(((size - sub_width) / 2, 358), sub, font=sub_font, fill=(154, 166, 193))

    path.parent.mkdir(parents=True, exist_ok=True)
    base.save(path, format="WEBP", quality=95, lossless=True)


def main() -> None:
    render_start_card()
    render_sticker(START_STICKER, "KEO", (255, 146, 73), "▶")
    render_sticker(DONE_STICKER, "DONE", (105, 231, 197), "✓")


if __name__ == "__main__":
    main()
