from __future__ import annotations

import ipaddress
import socket
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

from slicer_service.api.errors import ApiError
from slicer_service.config import Settings

ALLOWED_SUFFIX = {".stl", ".3mf"}


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001
        raise ApiError(400, "INVALID_FILE", "file URL redirects are not allowed")


def _allowed_hosts(settings: Settings) -> set[str]:
    return {host.strip().lower() for host in settings.file_url_allowed_hosts.split(",") if host.strip()}


def host_allows_http(host: str) -> bool:
    """Public hosts must use https. Loopback and RFC1918 may use http for local Mac quotes."""
    if host in {"localhost", "host.docker.internal"}:
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return bool(ip.is_private or ip.is_loopback or ip.is_link_local)


def validate_remote_url(url: str, settings: Settings, *, kind: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme not in {"https", "http"}:
        raise ApiError(400, "INVALID_PARAMETER", f"{kind} must be http or https")
    host = (parsed.hostname or "").lower()
    if parsed.scheme == "http" and not settings.allow_insecure_file_urls and not host_allows_http(host):
        raise ApiError(400, "INVALID_PARAMETER", f"{kind} must use https")
    if not host:
        raise ApiError(400, "INVALID_PARAMETER", f"{kind} host is required")
    allowed = _allowed_hosts(settings) if kind == "fileUrl" else {
        item.strip().lower() for item in settings.callback_allowed_hosts.split(",") if item.strip()
    }
    if host not in allowed:
        raise ApiError(400, "INVALID_PARAMETER", f"{kind} host is not allowed")
    if parsed.username or parsed.password:
        raise ApiError(400, "INVALID_PARAMETER", f"{kind} must not include credentials")
    return url


def filename_from_url(url: str, allowed: set[str] = ALLOWED_SUFFIX) -> str:
    path = unquote(urlparse(url).path)
    name = Path(path).name or "model.stl"
    suffix = Path(name).suffix.lower()
    if suffix not in allowed:
        # Signed download paths keep the original extension; default only when absent.
        if suffix:
            raise ApiError(400, "UNSUPPORTED_FORMAT", f"only {' and '.join(sorted(allowed, reverse=True))} are supported")
        return "model.stl"
    return name


def download_signed_file(
    url: str,
    settings: Settings,
    *,
    allowed: set[str] = ALLOWED_SUFFIX,
    max_bytes: int | None = None,
) -> tuple[str, bytes]:
    limit = max_bytes or settings.job_max_file_bytes
    validate_remote_url(url, settings, kind="fileUrl")
    filename = filename_from_url(url, allowed)
    request = Request(url, method="GET", headers={"User-Agent": "oneto3d-slicer"})
    opener = build_opener(_NoRedirect)
    try:
        with opener.open(request, timeout=settings.file_download_timeout_seconds) as response:
            content_length = response.headers.get("Content-Length")
            if content_length and int(content_length) > limit:
                raise ApiError(400, "INVALID_FILE", "file exceeds size limit")
            chunks: list[bytes] = []
            total = 0
            while True:
                chunk = response.read(64 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > limit:
                    raise ApiError(400, "INVALID_FILE", "file exceeds size limit")
                chunks.append(chunk)
    except ApiError:
        raise
    except HTTPError as exc:
        raise ApiError(400, "INVALID_FILE", f"file download failed: {exc.code}") from exc
    except (URLError, TimeoutError, socket.timeout, ValueError) as exc:
        raise ApiError(400, "INVALID_FILE", "file download failed") from exc
    data = b"".join(chunks)
    if not data:
        raise ApiError(400, "INVALID_FILE", "empty file")
    return filename, data
