import json
import logging
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send
from app.config import settings

logger = logging.getLogger("addis_fuel.app")

SECURITY_HEADERS: tuple[tuple[bytes, bytes], ...] = (
    (b"x-content-type-options", b"nosniff"),
    (b"x-frame-options", b"DENY"),
    (b"referrer-policy", b"strict-origin-when-cross-origin"),
    (b"permissions-policy", b"geolocation=(self)"),
    (b"x-xss-protection", b"1; mode=block"),
)


class _BodyTooLarge(HTTPException):
    """Raised from receive(). It is an HTTPException because FastAPI re-raises those while reading
    the body (other errors become a generic 400), so the client gets a proper 413."""

    def __init__(self) -> None:
        super().__init__(status_code=413, detail="Request payload too large.")


class SecurityHeadersAndSizeLimitMiddleware:
    """Pure ASGI middleware: security headers, body size limit, and last-resort error handling.

    - The size limit counts bytes as they stream in, so a chunked request without
      Content-Length cannot bypass it.
    - Unhandled exceptions become a generic JSON 500 (503 when the DB is not configured).
      Because this middleware sits inside CORSMiddleware, those responses still carry CORS
      headers, so browsers see the real error instead of a CORS failure.
    """

    def __init__(self, app: ASGIApp, max_body_bytes: int | None = None) -> None:
        self.app = app
        self.max_body_bytes = max_body_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        limit = self.max_body_bytes if self.max_body_bytes is not None else settings.max_request_body_bytes
        method = scope.get("method", "GET")
        path = scope.get("path", "")

        if method in ("POST", "PUT", "PATCH"):
            content_len = _header(scope, b"content-length")
            if content_len is not None:
                try:
                    if int(content_len) > limit:
                        await _send_json(send, 413, "Request payload too large.")
                        return
                except ValueError:
                    await _send_json(send, 400, "Invalid Content-Length header.")
                    return

        received = 0

        async def limited_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    raise _BodyTooLarge()
            return message

        response_started = False

        async def send_with_headers(message: Message) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
                headers = list(message.get("headers", []))
                present = {k.lower() for k, _ in headers}
                headers.extend((k, v) for k, v in SECURITY_HEADERS if k not in present)
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, limited_receive, send_with_headers)
        except _BodyTooLarge:
            if response_started:
                raise
            await _send_json(send_with_headers, 413, "Request payload too large.")
        except Exception as exc:
            if response_started:
                raise
            if isinstance(exc, RuntimeError) and "DATABASE_URL is not configured" in str(exc):
                logger.error("database_not_configured path=%s", path)
                await _send_json(send_with_headers, 503, "Service temporarily unavailable.")
                return
            logger.error(
                "unhandled_error path=%s error_type=%s", path, type(exc).__name__, exc_info=exc
            )
            await _send_json(send_with_headers, 500, "Internal server error.")


def _header(scope: Scope, name: bytes) -> str | None:
    for key, value in scope.get("headers", []):
        if key.lower() == name:
            return value.decode("latin-1")
    return None


async def _send_json(send: Send, status: int, detail: str) -> None:
    body = json.dumps({"detail": detail}).encode()
    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode()),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})
