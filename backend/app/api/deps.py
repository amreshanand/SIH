from __future__ import annotations

import hmac
import uuid
from typing import Optional

import jwt
from fastapi import Depends, Header, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.config import settings
from backend.app.core.ratelimit import (
    event_limiter,
    login_limiter,
    register_limiter,
    verification_limiter,
)
from backend.app.database.session import get_db
from backend.app.models import User

security = HTTPBearer(auto_error=False)


def _client_key(request: Request, name: str = "default") -> str:
    host = request.client.host if request.client else "unknown"
    return f"{name}:{host}"


async def rate_limit_login(request: Request) -> None:
    login_limiter.check(_client_key(request, "login"))


async def rate_limit_register(request: Request) -> None:
    register_limiter.check(_client_key(request, "register"))


async def rate_limit_events(request: Request) -> None:
    event_limiter.check(_client_key(request, "events"))


async def rate_limit_verification(request: Request) -> None:
    verification_limiter.check(_client_key(request, "verification"))


async def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
    db: AsyncSession = Depends(get_db),
) -> Optional[User]:
    """Authenticate human requests exclusively via valid Bearer JWTs.

    DEMO_MODE must never auto-authenticate unauthenticated, expired, malformed,
    or forged requests as an administrator.
    """
    if credentials is None:
        return None

    try:
        payload = jwt.decode(
            credentials.credentials,
            settings.secret_key,
            algorithms=["HS256"],
        )
        raw_sub = payload.get("sub")
        if raw_sub is None:
            raise HTTPException(status_code=401, detail="Invalid token")
        try:
            user_id = uuid.UUID(str(raw_sub))
        except (ValueError, TypeError):
            raise HTTPException(status_code=401, detail="Invalid token")

        result = await db.execute(select(User).where(User.id == user_id))
        user = result.scalar_one_or_none()
        if user is None:
            raise HTTPException(status_code=401, detail="User not found")
        return user
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token expired")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid token")


async def require_auth(
    user: Optional[User] = Depends(get_current_user),
) -> User:
    if user is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    return user


async def require_admin(
    user: User = Depends(require_auth),
) -> User:
    if user.role != "ADMIN":
        raise HTTPException(status_code=403, detail="Admin access required")
    return user


async def require_authority(
    user: User = Depends(require_auth),
) -> User:
    if user.role not in ("ADMIN", "AUTHORITY"):
        raise HTTPException(status_code=403, detail="Authority access required")
    return user


def _is_browser_context(request: Request) -> bool:
    """Return True if standard browser Fetch/CORS headers are present."""
    headers = request.headers
    return bool(
        headers.get("origin")
        or headers.get("sec-fetch-site")
        or headers.get("sec-fetch-mode")
    )


def _verify_edge_api_key(request: Request, x_api_key: Optional[str]) -> str:
    """Validate an Edge device API key using constant-time comparison."""
    if not x_api_key:
        raise HTTPException(status_code=401, detail="Edge API key required")
    if _is_browser_context(request):
        raise HTTPException(
            status_code=403,
            detail="Edge device API key cannot be used from browser requests",
        )
    configured_key = settings.edge_api_key or ""
    if not configured_key or not hmac.compare_digest(x_api_key, configured_key):
        raise HTTPException(status_code=401, detail="Invalid edge API key")
    return "edge"


async def require_edge_device(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
    x_api_key: Optional[str] = Header(default=None, alias="X-API-Key"),
) -> str:
    """Authenticate Edge-only device endpoints strictly via X-API-Key."""
    if credentials is not None:
        raise HTTPException(
            status_code=401,
            detail="Device endpoint requires X-API-Key, not Bearer JWT",
        )
    return _verify_edge_api_key(request, x_api_key)


async def edge_or_user(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
    x_api_key: Optional[str] = Header(default=None, alias="X-API-Key"),
    db: AsyncSession = Depends(get_db),
) -> str:
    """Accept either a non-browser Edge device API key OR an authenticated user JWT.

    Used for endpoints fed by both edge devices (events, incidents, telemetry,
    verification) and authenticated dashboard operators. Rejects mixed headers
    and blocks browser-originated requests from using X-API-Key.
    """
    if credentials is not None and x_api_key is not None:
        raise HTTPException(
            status_code=401,
            detail="Conflicting authentication headers: provide either Bearer JWT or X-API-Key",
        )

    # Human path (Bearer JWT) — read-only VIEWER accounts cannot perform writes.
    if credentials is not None:
        user = await get_current_user(credentials, db)
        if user is None:
            raise HTTPException(status_code=401, detail="Authentication required")
        if user.role not in ("ADMIN", "AUTHORITY"):
            raise HTTPException(status_code=403, detail="Authority access required")
        return user.username

    # Edge device path (X-API-Key header, non-browser only).
    if x_api_key is not None:
        return _verify_edge_api_key(request, x_api_key)

    raise HTTPException(status_code=401, detail="Authentication required")
