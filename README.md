<div align="center">

![KEO Saver](public/og.png)

# KEO Saver

**Ссылка → качество → готовый файл.**

Веб-сервис и Telegram-бот для скачивания публичных видео и аудио по ссылке. Интерфейс повторяет удобный сценарий бота: вставить ссылку, выбрать реальный формат и получить файл.

![Next.js](https://img.shields.io/badge/Next.js_16-0c1020?style=flat-square&logo=nextdotjs&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-68dfbd?style=flat-square&logo=fastapi&logoColor=0c1020)
![Python](https://img.shields.io/badge/Python_3.12-6d99f5?style=flat-square&logo=python&logoColor=white)
![yt-dlp](https://img.shields.io/badge/yt--dlp-powered-ff7d65?style=flat-square)
![CI](https://img.shields.io/badge/CI-ready-ffc83d?style=flat-square&logo=githubactions&logoColor=0c1020)

</div>

## Что умеет проект

- анализирует публичные ссылки YouTube, Instagram, TikTok, VK, Rutube, Twitch, X и других разрешённых площадок;
- показывает доступные разрешения видео, MP3/M4A и ориентировочный размер;
- выдаёт короткоживущую одноразовую ссылку на файл;
- не требует аккаунта и удаляет временный файл после передачи;
- сохраняет существующий Telegram-бот и общую логику `yt-dlp`;
- содержит адаптивный русскоязычный интерфейс, SEO-метаданные и социальную карточку;
- запускается локально, через Docker Compose или как frontend + отдельный API.

> KEO Saver предназначен для собственного контента, материалов с разрешением автора и других случаев, когда скачивание допускается законом и правилами площадки.

## Архитектура

```mermaid
flowchart LR
    U["Браузер"] --> W["Next.js / vinext"]
    W --> P["Защищённый API-прокси"]
    P --> A["FastAPI"]
    A --> S["Проверка URL, DNS и лимитов"]
    S --> D["yt-dlp + FFmpeg"]
    D --> T["Временный файл"]
    T --> U
    T --> C["Удаление после передачи"]
    B["Telegram-бот"] --> D
```

Frontend никогда не получает cookies, прокси или внутренние селекторы `yt-dlp`. После анализа API сохраняет медиаданные в памяти, а браузеру отдаёт только безопасный идентификатор сессии и список форматов.

## Быстрый запуск

### Требования

- Node.js 22+;
- Python 3.12+;
- FFmpeg в `PATH` — нужен для объединения дорожек и преобразования аудио.

### 1. Установка

```bash
npm install
python -m pip install -r requirements.txt
```

Скопируйте `.env.example` в `.env`. Для локального теста секрет можно оставить пустым. Для любого публичного окружения обязательно задайте одинаковое случайное значение в двух переменных:

```dotenv
WEB_SHARED_SECRET=replace-with-a-long-random-value
DOWNLOAD_API_SHARED_SECRET=replace-with-the-same-long-random-value
```

Сгенерировать значение можно так:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

### 2. Запуск API

```bash
npm run dev:api
```

API будет доступен на `http://127.0.0.1:8000`.

### 3. Запуск сайта

Во втором терминале:

```bash
npm run dev
```

Откройте `http://localhost:3000`.

## Запуск через Docker

Подготовьте `.env`, задайте `WEB_SHARED_SECRET` и запустите:

```bash
docker compose -f docker-compose.web.yml up -d --build
```

По умолчанию сайт слушает порт `3000`. Его можно изменить через `WEB_PUBLIC_PORT`. Для публичного домена поставьте перед контейнером Caddy, Nginx или другой reverse proxy с HTTPS и ограничением размера входящего запроса.

Остановить сервисы:

```bash
docker compose -f docker-compose.web.yml down
```

Именованный том с временными загрузками сохраняется между перезапусками. Сам файл удаляется сразу после успешной передачи пользователю.

## Переменные окружения сайта

| Переменная | По умолчанию | Назначение |
|---|---:|---|
| `DOWNLOAD_API_URL` | `http://127.0.0.1:8000` | Внутренний адрес API для server-side proxy |
| `DOWNLOAD_API_SHARED_SECRET` | пусто | Секрет, который frontend передаёт API |
| `WEB_SHARED_SECRET` | пусто | Проверка доверенного frontend-прокси на API |
| `WEB_ALLOWED_ORIGINS` | localhost | Разрешённые origin для прямых запросов |
| `WEB_MAX_FILE_SIZE_MB` | `500` | Максимальный размер готового файла |
| `WEB_CONCURRENT_DOWNLOADS` | `2` | Одновременные скачивания |
| `WEB_SESSION_TTL_MINUTES` | `15` | Срок жизни результата анализа |
| `WEB_TICKET_TTL_SECONDS` | `120` | Срок жизни одноразовой ссылки |
| `WEB_SUPPORTED_HOSTS` | встроенный список | Разрешённые домены через запятую |
| `WEB_TRUST_PROXY_HEADERS` | `false` | Доверять IP, который передал frontend-прокси |
| `YT_DLP_COOKIES_FILE` | пусто | Путь к cookies-файлу на сервере |
| `YT_DLP_PROXY` | пусто | Исходящий прокси для `yt-dlp` |
| `FFMPEG_LOCATION` | из `PATH` | Явный путь к FFmpeg |

Полный список с безопасными примерами находится в [`.env.example`](.env.example).

## API

| Метод | Путь | Что делает |
|---|---|---|
| `GET` | `/health` | Проверка готовности API |
| `POST` | `/api/extract` | Проверяет URL и возвращает доступные форматы |
| `POST` | `/api/tickets` | Создаёт одноразовую ссылку для выбранного формата |
| `GET` | `/api/download/{ticket}` | Готовит и потоково отдаёт файл |

Swagger доступен на `/docs` только вне `WEB_ENV=production`.

## Безопасность

В проекте реализовано несколько независимых уровней защиты:

- строгий allowlist поддерживаемых доменов;
- запрет IP-адресов, нестандартных портов, credentials в URL и локальных DNS-адресов;
- защита от SSRF до передачи ссылки в `yt-dlp`;
- лимиты тела запроса, размера файла, частоты запросов и одновременных задач;
- server-to-server секрет между frontend и API;
- случайные сессии и одноразовые download-ticket, которые быстро истекают;
- автоматическое удаление временной директории после ответа или ошибки;
- `Content-Security-Policy`, HSTS на HTTPS, запрет iframe-встраивания и MIME sniffing;
- контейнеры без root, без Linux capabilities и с `no-new-privileges`;
- исключение `.env`, cookies, SQLite, загрузок, логов и Telegram Bot API из Git.

Уязвимости сообщайте по инструкции в [`SECURITY.md`](SECURITY.md). Никогда не коммитьте `.env`, `cookies.txt`, токены Telegram или OAuth-секреты.

## SEO

Главная страница рендерится на сервере и включает:

- русские `title`, `description`, canonical и Open Graph/Twitter metadata;
- JSON-LD типа `WebApplication`;
- `robots.txt`, `sitemap.xml` и web manifest;
- семантическую структуру заголовков, FAQ и доступные состояния формы;
- адаптивную фирменную OG-карточку `public/og.png`;
- контент о форматах, приватности, поддерживаемых площадках и правомерном использовании.

После привязки собственного домена добавьте его в `WEB_ALLOWED_ORIGINS` и проверьте canonical/sitemap в панели поисковой системы.

## Публикация frontend

Frontend можно разместить на Cloudflare Workers или другом Node.js-хостинге с поддержкой server-side proxy. Сам `yt-dlp` и FFmpeg требуют отдельного Python-сервера или VPS.

1. Разверните `Dockerfile.api` на сервере с HTTPS.
2. В настройках frontend-хостинга задайте `DOWNLOAD_API_URL` и секрет `DOWNLOAD_API_SHARED_SECRET`.
3. На API задайте тот же `WEB_SHARED_SECRET`, включите `WEB_TRUST_PROXY_HEADERS=true` и укажите домен сайта в `WEB_ALLOWED_ORIGINS`.

API не следует выставлять без секрета в публичный интернет.

### Демонстрация на GitHub Pages

Статическая версия интерфейса доступна по адресу [triplexbog.github.io/site-download-video](https://triplexbog.github.io/site-download-video/) и автоматически публикуется из ветки `main` через workflow `pages.yml`. Она не запускает FastAPI, `yt-dlp` и FFmpeg, поэтому форма показывает уведомление о демонстрационном режиме и не отправляет ссылку на обработку.

```bash
npm run build:pages
```

Готовые статические файлы появятся в каталоге `out/`.

## Telegram-бот

Старый сценарий продолжает работать:

```bash
python main.py
```

Для него нужны `BOT_TOKEN` и остальные параметры из секции Telegram в `.env.example`. Бот и сайт используют один модуль [`bot/downloader.py`](bot/downloader.py), поэтому исправления извлечения форматов работают в обоих интерфейсах.

## Проверки

```bash
npm run lint
npm test
npm run test:api
```

GitHub Actions повторяет сборку frontend, проверку SSR/SEO, линтинг и тесты политики URL на каждый push и pull request.

## Структура проекта

```text
app/                 Next.js интерфейс, metadata и API proxy
webapp/              FastAPI, URL policy, лимиты, сессии и tickets
bot/                 Telegram-бот и общий yt-dlp downloader
public/              Социальная карточка и публичные файлы
tests/               SSR/SEO и Python security tests
deploy/              Материалы для Ubuntu-развёртывания бота
Dockerfile.api       Контейнер downloader API
Dockerfile.web       Контейнер frontend
docker-compose.web.yml
```

## Ограничения

- приватный или защищённый контент может требовать cookies и отдельного разрешения владельца;
- плейлисты намеренно не скачиваются;
- площадка может изменить разметку или временно ограничить серверный IP;
- доступные форматы и размер определяет источник;
- публичная эксплуатация требует дисковых квот, мониторинга, HTTPS и регулярного обновления `yt-dlp`.

---

<div align="center">
  Сделано для короткого пути от ссылки к файлу.
</div>
