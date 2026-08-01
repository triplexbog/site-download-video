import type { MetadataRoute } from "next";

export const dynamic = "force-static";

export default function manifest(): MetadataRoute.Manifest {
  const basePath = process.env.NEXT_PUBLIC_BASE_PATH ?? "";
  return {
    name: "KEO Saver",
    short_name: "KEO Saver",
    description: "Скачивание публичных видео и аудио по ссылке.",
    start_url: `${basePath}/`,
    display: "standalone",
    background_color: "#0c1020",
    theme_color: "#0c1020",
    lang: "ru",
  };
}
