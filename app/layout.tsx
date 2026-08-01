import type { Metadata } from "next";
import { headers } from "next/headers";
import "./globals.css";

export async function generateMetadata(): Promise<Metadata> {
  const requestHeaders = await headers();
  const host = requestHeaders.get("x-forwarded-host") ?? requestHeaders.get("host") ?? "localhost:3000";
  const protocol = requestHeaders.get("x-forwarded-proto") ?? (host.startsWith("localhost") ? "http" : "https");
  const metadataBase = new URL(`${protocol}://${host}`);

  return {
    metadataBase,
    title: {
      default: "KEO Saver — скачать видео по ссылке онлайн",
      template: "%s · KEO Saver",
    },
    description:
      "Скачивайте публичные видео и аудио по ссылке: YouTube, Instagram, TikTok, VK, Rutube и другие сервисы. Выбор качества, без регистрации.",
    keywords: [
      "скачать видео по ссылке",
      "скачать видео онлайн",
      "скачать аудио",
      "KEO Saver",
      "video downloader",
    ],
    authors: [{ name: "KEO Saver" }],
    creator: "KEO Saver",
    publisher: "KEO Saver",
    category: "technology",
    alternates: { canonical: "/" },
    openGraph: {
      type: "website",
      locale: "ru_RU",
      url: "/",
      siteName: "KEO Saver",
      title: "KEO Saver — ссылка превращается в файл",
      description: "Вставьте ссылку, выберите качество и скачайте видео или аудио.",
      images: [{ url: "/og.png", width: 1792, height: 912, alt: "KEO Saver — ссылка, качество, файл" }],
    },
    twitter: {
      card: "summary_large_image",
      title: "KEO Saver — скачать видео по ссылке",
      description: "Ссылка, качество, готовый файл. Без регистрации.",
      images: ["/og.png"],
    },
    robots: {
      index: true,
      follow: true,
      googleBot: { index: true, follow: true, "max-image-preview": "large", "max-snippet": -1 },
    },
  };
}

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="ru">
      <body>{children}</body>
    </html>
  );
}
