import type { MetadataRoute } from "next";

export default function manifest(): MetadataRoute.Manifest {
  return {
    name: "KEO Saver",
    short_name: "KEO Saver",
    description: "Скачивание публичных видео и аудио по ссылке.",
    start_url: "/",
    display: "standalone",
    background_color: "#0c1020",
    theme_color: "#0c1020",
    lang: "ru",
  };
}
