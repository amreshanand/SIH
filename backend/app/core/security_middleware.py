"""Security middleware: response headers + auth-path rate limiting.

Applied at the app level so it holds for every route (including any that are
called directly in tests via their service layer, which bypass HTTP anyway).
"""
from __future__ import annotations

import re
import uuid

from fastapi import HTTPException, Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response

from backend.app.core.config import settings
from backend.app.core.ratelimit import SlidingWindowLimiter

_REQ_ID_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        raw_id = request.headers.get("X-Request-ID", "")
        request_id = raw_id if _REQ_ID_RE.match(raw_id) else uuid.uuid4().hex[:16]
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-XSS-Protection"] = "1; mode=block"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Permitted-Cross-Domain-Policies"] = "none"
        return response


class AuthRateLimitMiddleware(BaseHTTPMiddleware):
    """Per-IP rate limiting for login/register endpoints using SlidingWindowLimiter.

    Kept per-middleware-instance at the ASGI layer so tests constructing a fresh
    `create_app()` remain isolated while sharing the single bounded limiter impl.
    """

    def __init__(self, app):
        super().__init__(app)
        limit = settings.login_rate_limit_per_minute
        self._limiters = {
            "login": SlidingWindowLimiter(limit),
            "register": SlidingWindowLimiter(limit),
        }

    async def dispatch(self, request: Request, call_next) -> Response:
        if request.method == "OPTIONS":
            return await call_next(request)

        path = request.url.path
        action = None
        if path.endswith("/auth/login"):
            action = "login"
        elif path.endswith("/auth/register"):
            action = "register"
        try:
            if action:
                host = request.client.host if request.client else "unknown"
                self._limiters[action].check(host)
            return await call_next(request)
        except HTTPException as exc:
            if exc.status_code == 429:
                return Response(status_code=429, content="Rate limit exceeded")
            raise


class TooManyRequests(Exception):
    pass
