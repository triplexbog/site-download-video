import type { Metadata } from "next";
import "./globals.css";

const siteUrl = (process.env.NEXT_PUBLIC_SITE_URL ?? "http://localhost:3000").replace(/\/+$/, "");

export const metadata: Metadata = {
    metadataBase: new URL(`${siteUrl}/`),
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
    alternates: { canonical: `${siteUrl}/` },
    openGraph: {
      type: "website",
      locale: "ru_RU",
      url: `${siteUrl}/`,
      siteName: "KEO Saver",
      title: "KEO Saver — ссылка превращается в файл",
      description: "Вставьте ссылку, выберите качество и скачайте видео или аудио.",
      images: [{ url: `${siteUrl}/og.png`, width: 1792, height: 912, alt: "KEO Saver — ссылка, качество, файл" }],
    },
    twitter: {
      card: "summary_large_image",
      title: "KEO Saver — скачать видео по ссылке",
      description: "Ссылка, качество, готовый файл. Без регистрации.",
      images: [`${siteUrl}/og.png`],
    },
    robots: {
      index: true,
      follow: true,
      googleBot: { index: true, follow: true, "max-image-preview": "large", "max-snippet": -1 },
    },
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="ru">
      <body>{children}</body>
    </html>
  );
}
