"use client";

import { FormEvent, useMemo, useState } from "react";

type MediaOption = {
  key: string;
  label: string;
  kind: "video" | "audio" | "image";
  extension: string;
  estimated_size: number | null;
  height: number | null;
  quality_note: string | null;
  is_best: boolean;
};

type MediaResult = {
  session: string;
  title: string;
  source: string;
  duration: number | null;
  uploader: string | null;
  thumbnail_url: string | null;
  hidden_oversize_count: number;
  options: MediaOption[];
};

function formatSize(bytes: number | null) {
  if (!bytes) return "размер уточнится";
  const units = ["Б", "КБ", "МБ", "ГБ"];
  let value = bytes;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit += 1;
  }
  return `${value >= 10 || unit === 0 ? value.toFixed(0) : value.toFixed(1)} ${units[unit]}`;
}

function formatDuration(seconds: number | null) {
  if (!seconds) return null;
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  const rest = seconds % 60;
  return hours ? `${hours}:${String(minutes).padStart(2, "0")}:${String(rest).padStart(2, "0")}` : `${minutes}:${String(rest).padStart(2, "0")}`;
}

async function getError(response: Response, fallback: string) {
  try {
    const body = await response.json();
    return typeof body.detail === "string" ? body.detail : fallback;
  } catch {
    return fallback;
  }
}

export function Downloader() {
  const demoOnly = process.env.NEXT_PUBLIC_DEMO_ONLY === "true";
  const [url, setUrl] = useState("");
  const [media, setMedia] = useState<MediaResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [activeKey, setActiveKey] = useState<string | null>(null);
  const [rightsConfirmed, setRightsConfirmed] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [tab, setTab] = useState<"video" | "audio">("video");

  const shownOptions = useMemo(
    () => media?.options.filter((option) => option.kind === tab) ?? [],
    [media, tab],
  );
  const hasAudio = media?.options.some((option) => option.kind === "audio") ?? false;
  const hasVideo = media?.options.some((option) => option.kind === "video") ?? false;

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setNotice("");
    setMedia(null);
    if (demoOnly) {
      setNotice("Это демонстрационная версия интерфейса. Сервер скачивания здесь не подключён.");
      return;
    }
    setLoading(true);
    try {
      const response = await fetch("/api/extract", {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify({ url }),
      });
      if (!response.ok) throw new Error(await getError(response, "Не удалось обработать ссылку."));
      const result = (await response.json()) as MediaResult;
      setMedia(result);
      setTab(result.options.some((option) => option.kind === "video") ? "video" : "audio");
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Произошла ошибка. Попробуйте ещё раз.");
    } finally {
      setLoading(false);
    }
  }

  async function paste() {
    try {
      setUrl(await navigator.clipboard.readText());
    } catch {
      setError("Не удалось прочитать буфер обмена — вставьте ссылку вручную.");
    }
  }

  async function download(option: MediaOption) {
    if (!media) return;
    if (!rightsConfirmed) {
      setError("Сначала подтвердите право на скачивание контента.");
      return;
    }
    setError("");
    setNotice("");
    setActiveKey(option.key);
    try {
      const response = await fetch("/api/tickets", {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify({
          session: media.session,
          option_key: option.key,
          rights_confirmed: rightsConfirmed,
        }),
      });
      if (!response.ok) throw new Error(await getError(response, "Не удалось начать скачивание."));
      const ticket = (await response.json()) as { download_url: string };
      const frame = document.createElement("iframe");
      frame.hidden = true;
      frame.title = "Скачивание файла";
      frame.src = ticket.download_url;
      document.body.appendChild(frame);
      window.setTimeout(() => frame.remove(), 30 * 60 * 1000);
      setNotice("Файл готовится. Загрузка начнётся автоматически — не закрывайте вкладку.");
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Не удалось начать скачивание.");
    } finally {
      setActiveKey(null);
    }
  }

  return (
    <div className="downloader-card">
      <div className="downloader-topline">
        <span className="live-dot" aria-hidden="true" />
        <span>Онлайн-загрузчик</span>
        <span className="tool-status">{demoOnly ? "ДЕМО" : "PUBLIC MEDIA"}</span>
      </div>
      <div className="downloader-heading">
        <p>{media ? "Ссылка обработана" : "Добавь ссылку"}</p>
        <span>{media ? "Выбери подходящий формат" : "Мы найдём доступные форматы"}</span>
      </div>

      <form onSubmit={submit} className="url-form">
        <label htmlFor="video-url" className="sr-only">Ссылка на видео</label>
        <div className="url-field">
          <span aria-hidden="true">↗</span>
          <input
            id="video-url"
            type="url"
            inputMode="url"
            autoComplete="url"
            placeholder="https://youtube.com/watch…"
            value={url}
            onChange={(event) => setUrl(event.target.value)}
            required
            maxLength={2048}
            aria-describedby="url-hint"
          />
          <button type="button" onClick={paste}>Вставить</button>
        </div>
        <p id="url-hint" className="field-hint">YouTube, Instagram, TikTok, VK, Rutube и другие</p>
        <button className="analyze-button" type="submit" disabled={loading}>
          {loading ? <><span className="spinner" aria-hidden="true" /> Анализируем ссылку</> : <>{demoOnly ? "Проверить интерфейс" : "Показать форматы"} <span aria-hidden="true">→</span></>}
        </button>
      </form>

      {error && <p className="tool-message tool-error" role="alert">{error}</p>}
      {notice && <p className="tool-message tool-success" role="status">{notice}</p>}

      {media && (
        <div className="media-result">
          <div className="media-preview">
            {media.thumbnail_url ? (
              // eslint-disable-next-line @next/next/no-img-element
              <img src={media.thumbnail_url} alt="" referrerPolicy="no-referrer" />
            ) : <div className="media-placeholder" aria-hidden="true">K</div>}
            <div>
              <span>{media.source}{formatDuration(media.duration) ? ` · ${formatDuration(media.duration)}` : ""}</span>
              <h3>{media.title}</h3>
              {media.uploader && <p>{media.uploader}</p>}
            </div>
          </div>

          {hasVideo && hasAudio && (
            <div className="format-tabs" role="tablist" aria-label="Тип файла">
              <button type="button" role="tab" aria-selected={tab === "video"} onClick={() => setTab("video")}>Видео</button>
              <button type="button" role="tab" aria-selected={tab === "audio"} onClick={() => setTab("audio")}>Аудио</button>
            </div>
          )}
          {!hasVideo && hasAudio && <p className="single-kind">Доступные аудиоформаты</p>}

          <div className="option-list">
            {shownOptions.map((option) => (
              <button
                key={option.key}
                type="button"
                className="option-button"
                onClick={() => download(option)}
                disabled={activeKey !== null}
              >
                <span className="option-quality">{option.label}</span>
                <span className="option-meta">{option.extension} · {formatSize(option.estimated_size)}</span>
                {option.is_best && <span className="best-badge">BEST</span>}
                <span className="option-download" aria-hidden="true">↓</span>
              </button>
            ))}
          </div>

          <label className="rights-check">
            <input type="checkbox" checked={rightsConfirmed} onChange={(event) => setRightsConfirmed(event.target.checked)} />
            <span aria-hidden="true" />
            Я подтверждаю право на скачивание этого контента
          </label>
        </div>
      )}
    </div>
  );
}
