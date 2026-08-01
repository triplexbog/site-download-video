import type { NextRequest } from "next/server";

type RouteContext = { params: Promise<{ path: string[] }> };

const allowedPath = /^(extract|tickets|download\/[A-Za-z0-9_-]{20,80})$/;

async function proxy(request: NextRequest, context: RouteContext) {
  const { path } = await context.params;
  const relativePath = path.join("/");
  if (!allowedPath.test(relativePath)) {
    return Response.json({ detail: "Маршрут не найден." }, { status: 404 });
  }

  const apiBase = (process.env.DOWNLOAD_API_URL ?? "http://127.0.0.1:8000").replace(/\/$/, "");
  let upstreamUrl: URL;
  try {
    upstreamUrl = new URL(`${apiBase}/api/${relativePath}`);
  } catch {
    return Response.json({ detail: "Сервис скачивания не настроен." }, { status: 503 });
  }
  if (!["http:", "https:"].includes(upstreamUrl.protocol)) {
    return Response.json({ detail: "Сервис скачивания не настроен." }, { status: 503 });
  }

  const headers = new Headers({
    Accept: request.headers.get("accept") ?? "application/json",
    "User-Agent": "KEO-Saver-Web/1.0",
  });
  const contentType = request.headers.get("content-type");
  if (contentType) headers.set("Content-Type", contentType);
  const sharedSecret = process.env.DOWNLOAD_API_SHARED_SECRET;
  if (sharedSecret) headers.set("X-Downloader-Key", sharedSecret);
  const clientIp = request.headers.get("cf-connecting-ip") ?? request.headers.get("x-real-ip");
  if (clientIp) headers.set("X-KEO-Client-IP", clientIp);

  const isDownload = relativePath.startsWith("download/");
  const controller = isDownload ? null : new AbortController();
  const timeout = controller ? setTimeout(() => controller.abort(), 55_000) : null;

  try {
    const body = request.method === "GET" || request.method === "HEAD" ? undefined : await request.arrayBuffer();
    const upstream = await fetch(upstreamUrl, {
      method: request.method,
      headers,
      body,
      redirect: "manual",
      signal: controller?.signal,
    });
    const responseHeaders = new Headers();
    for (const name of ["content-type", "content-length", "content-disposition", "cache-control", "retry-after"]) {
      const value = upstream.headers.get(name);
      if (value) responseHeaders.set(name, value);
    }
    responseHeaders.set("X-Content-Type-Options", "nosniff");
    return new Response(upstream.body, { status: upstream.status, headers: responseHeaders });
  } catch {
    return Response.json(
      { detail: "Сервис скачивания временно недоступен. Попробуйте ещё раз позже." },
      { status: 502 },
    );
  } finally {
    if (timeout) clearTimeout(timeout);
  }
}

export const GET = proxy;
export const POST = proxy;
