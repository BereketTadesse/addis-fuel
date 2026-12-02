from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
from app.config import settings


class SecurityHeadersAndSizeLimitMiddleware(BaseHTTPMiddleware):
    """Add defensive security headers and enforce maximum request body size."""

    async def dispatch(self, request: Request, call_next):
        if request.method in ("POST", "PUT", "PATCH"):
            content_len = request.headers.get("content-length")
            if content_len:
                try:
                    if int(content_len) > settings.max_request_body_bytes:
                        return JSONResponse(
                            status_code=413,
                            content={"detail": "Request payload too large."},
                        )
                except ValueError:
                    return JSONResponse(
                        status_code=400,
                        content={"detail": "Invalid Content-Length header."},
                    )

        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "geolocation=(self)")
        response.headers.setdefault("X-XSS-Protection", "1; mode=block")
        return response

