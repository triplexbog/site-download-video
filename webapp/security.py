from __future__ import annotations

import asyncio
import ipaddress
import socket
from urllib.parse import urlsplit, urlunsplit


class UnsafeUrlError(ValueError):
    """Raised when a submitted URL is outside the downloader's safe policy."""


def _hostname_allowed(hostname: str, allowed_hosts: tuple[str, ...]) -> bool:
    return any(hostname == host or hostname.endswith(f".{host}") for host in allowed_hosts)


def normalize_supported_url(raw_url: str, allowed_hosts: tuple[str, ...]) -> str:
    value = raw_url.strip()
    if not value or len(value) > 2048:
        raise UnsafeUrlError("Ссылка пустая или слишком длинная.")
    if any(ord(character) < 32 for character in value):
        raise UnsafeUrlError("Ссылка содержит недопустимые символы.")

    try:
        parsed = urlsplit(value)
        hostname = (parsed.hostname or "").encode("idna").decode("ascii").lower().rstrip(".")
        port = parsed.port
    except (UnicodeError, ValueError) as exc:
        raise UnsafeUrlError("Не удалось прочитать ссылку.") from exc

    if parsed.scheme not in {"http", "https"}:
        raise UnsafeUrlError("Разрешены только ссылки http и https.")
    if not hostname or parsed.username or parsed.password:
        raise UnsafeUrlError("У ссылки некорректный адрес.")
    if port is not None and port not in {80, 443}:
        raise UnsafeUrlError("Нестандартные сетевые порты запрещены.")
    try:
        ipaddress.ip_address(hostname)
    except ValueError:
        pass
    else:
        raise UnsafeUrlError("Ссылки на IP-адреса запрещены.")
    if not _hostname_allowed(hostname, allowed_hosts):
        raise UnsafeUrlError("Этот сервис пока не поддерживается.")

    default_port = (parsed.scheme == "http" and port == 80) or (parsed.scheme == "https" and port == 443)
    netloc = hostname if port is None or default_port else f"{hostname}:{port}"
    return urlunsplit((parsed.scheme, netloc, parsed.path or "/", parsed.query, ""))


def _resolve_addresses(hostname: str, port: int) -> set[str]:
    results = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    return {result[4][0] for result in results}


async def validate_public_destination(url: str) -> str:
    parsed = urlsplit(url)
    hostname = parsed.hostname
    if hostname is None:
        raise UnsafeUrlError("У ссылки отсутствует домен.")
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        addresses = await asyncio.to_thread(_resolve_addresses, hostname, port)
    except socket.gaierror as exc:
        raise UnsafeUrlError("Домен не найден или временно недоступен.") from exc
    if not addresses:
        raise UnsafeUrlError("Домен не найден.")
    for address in addresses:
        try:
            parsed_ip = ipaddress.ip_address(address)
        except ValueError as exc:
            raise UnsafeUrlError("Домен вернул некорректный адрес.") from exc
        if not parsed_ip.is_global:
            raise UnsafeUrlError("Локальные и служебные адреса запрещены.")
    return url


def normalize_client_ip(value: str | None, fallback: str) -> str:
    candidate = (value or "").split(",", 1)[0].strip() or fallback
    try:
        return ipaddress.ip_address(candidate).compressed
    except ValueError:
        return "unknown"
