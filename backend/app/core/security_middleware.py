"""Input sanitisation, ASGI request-size limits, public rate limiting, and security headers."""

from collections import deque
import json
import re
import threading
import time
from typing import Any, Callable

from fastapi import status

CONTROL_AND_BIDI_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u202a-\u202e\u2066-\u2069]")
MULTI_SPACE_RE = re.compile(r"[ \t\r]+")

PUBLIC_RATE_LIMITED_PREFIXES: tuple[str, ...] = (
    "/auth/anonymous",
    "/auth/login",
    "/triage/start",
    "/facilities/recommend",
    "/facilities/hospital-update",
    "/emergency/nearest",
    "/schemes/ask",
)

AUTH_STRICT_PREFIXES: tuple[str, ...] = (
    "/auth/anonymous",
    "/auth/login",
)

NO_STORE_PREFIXES: tuple[str, ...] = (
    "/auth/",
    "/triage/",
    "/admin/",
    "/facilities/hospital-update/",
)


def sanitize_user_text(raw: str) -> str:
    """Strip unsafe control/bidi-override characters and normalize horizontal whitespace."""
    cleaned = CONTROL_AND_BIDI_RE.sub("", raw)
    cleaned = MULTI_SPACE_RE.sub(" ", cleaned)
    return cleaned.strip()


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding-window rate limiter keyed by (ip, bucket)."""

    def __init__(self) -> None:
        self._events: dict[tuple[str, str], deque[float]] = {}
        self._lock = threading.Lock()

    def allow(
        self,
        *,
        client_ip: str,
        bucket: str,
        limit: int,
        window_seconds: float = 60.0,
        now: float | None = None,
    ) -> tuple[bool, int]:
        """Return (allowed, retry_after_seconds) for a request within the sliding window."""
        if limit <= 0:
            return True, 0
        ts = now if now is not None else time.monotonic()
        cutoff = ts - window_seconds
        key = (client_ip, bucket)
        with self._lock:
            q = self._events.setdefault(key, deque())
            while q and q[0] <= cutoff:
                q.popleft()
            if len(q) >= limit:
                retry_after = max(1, int(window_seconds - (ts - q[0])) + 1)
                return False, retry_after
            q.append(ts)
            return True, 0

    def reset(self) -> None:
        """Clear all rate-limit counters."""
        with self._lock:
            self._events.clear()


class _PayloadTooLarge(Exception):
    """Internal signal raised when streamed body exceeds max allowed bytes."""


class SecurityGuardMiddleware:
    """Pure ASGI middleware enforcing request-size limits, rate limits, and security headers."""

    def __init__(
        self,
        app: Any,
        *,
        limiter: SlidingWindowRateLimiter,
        rate_limit_enabled: bool = True,
        general_rpm: int = 120,
        auth_rpm: int = 30,
        max_request_bytes: int = 1_048_576,
        max_upload_bytes: int = 10_485_760,
    ) -> None:
        self.app = app
        self.limiter = limiter
        self.rate_limit_enabled = rate_limit_enabled
        self.general_rpm = general_rpm
        self.auth_rpm = auth_rpm
        self.max_request_bytes = max_request_bytes
        self.max_upload_bytes = max_upload_bytes

    def _max_bytes_for_path(self, path: str) -> int:
        if path.startswith("/admin/schemes/docs"):
            return self.max_upload_bytes
        return self.max_request_bytes

    @staticmethod
    def _client_ip(scope: dict[str, Any]) -> str:
        headers = {k.lower(): v for k, v in scope.get("headers", [])}
        forwarded = headers.get(b"x-forwarded-for")
        if forwarded:
            first = forwarded.decode("latin-1").split(",")[0].strip()
            if first:
                return first
        client = scope.get("client")
        if client and len(client) >= 1 and client[0]:
            return str(client[0])
        return "unknown"

    @staticmethod
    async def _send_json_error(
        send: Callable[[dict[str, Any]], Any],
        *,
        status_code: int,
        detail: str,
        extra_headers: list[tuple[bytes, bytes]] | None = None,
    ) -> None:
        body = json.dumps({"detail": detail}).encode("utf-8")
        headers: list[tuple[bytes, bytes]] = [
            (b"content-type", b"application/json"),
            (b"content-length", str(len(body)).encode("ascii")),
            (b"x-content-type-options", b"nosniff"),
            (b"x-frame-options", b"DENY"),
        ]
        if extra_headers:
            headers.extend(extra_headers)
        await send({"type": "http.response.start", "status": status_code, "headers": headers})
        await send({"type": "http.response.body", "body": body})

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        path: str = scope.get("path", "")
        max_bytes = self._max_bytes_for_path(path)
        req_headers = {k.lower(): v for k, v in scope.get("headers", [])}

        content_length_raw = req_headers.get(b"content-length")
        if content_length_raw:
            try:
                content_length = int(content_length_raw.decode("ascii"))
            except ValueError:
                await self._send_json_error(
                    send,
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Invalid Content-Length header",
                )
                return
            if content_length > max_bytes:
                await self._send_json_error(
                    send,
                    status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                    detail=f"Request payload exceeds limit of {max_bytes} bytes",
                )
                return

        if self.rate_limit_enabled and any(path.startswith(p) for p in PUBLIC_RATE_LIMITED_PREFIXES):
            client_ip = self._client_ip(scope)
            is_auth = any(path.startswith(p) for p in AUTH_STRICT_PREFIXES)
            bucket = "auth" if is_auth else "public"
            limit = self.auth_rpm if is_auth else self.general_rpm
            allowed, retry_after = self.limiter.allow(
                client_ip=client_ip, bucket=bucket, limit=limit
            )
            if not allowed:
                await self._send_json_error(
                    send,
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Rate limit exceeded; please retry shortly.",
                    extra_headers=[(b"retry-after", str(retry_after).encode("ascii"))],
                )
                return

        received_bytes = 0

        async def bounded_receive() -> dict[str, Any]:
            nonlocal received_bytes
            message = await receive()
            if message.get("type") == "http.request":
                chunk = message.get("body", b"")
                received_bytes += len(chunk)
                if received_bytes > max_bytes:
                    raise _PayloadTooLarge()
            return dict(message)

        async def send_with_security_headers(message: dict[str, Any]) -> None:
            if message.get("type") == "http.response.start":
                headers = list(message.get("headers", []))
                existing_keys = {k.lower() for k, _ in headers}
                defaults: list[tuple[bytes, bytes]] = [
                    (b"x-content-type-options", b"nosniff"),
                    (b"x-frame-options", b"DENY"),
                    (b"referrer-policy", b"no-referrer"),
                    (b"permissions-policy", b"camera=(), microphone=(self), geolocation=(self)"),
                    (b"cross-origin-opener-policy", b"same-origin"),
                    (
                        b"content-security-policy",
                        b"default-src 'self'; img-src 'self' data: https://*.tile.openstreetmap.org; style-src 'self' 'unsafe-inline'; connect-src 'self'",
                    ),
                ]
                if any(path.startswith(p) for p in NO_STORE_PREFIXES):
                    defaults.append((b"cache-control", b"no-store"))
                for k, v in defaults:
                    if k not in existing_keys:
                        headers.append((k, v))
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, bounded_receive, send_with_security_headers)
        except _PayloadTooLarge:
            await self._send_json_error(
                send,
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail=f"Request payload exceeds limit of {max_bytes} bytes",
            )
