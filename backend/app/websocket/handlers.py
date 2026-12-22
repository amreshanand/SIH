from __future__ import annotations

import asyncio
import hmac
import json
import uuid

import jwt
from fastapi import APIRouter, WebSocket, WebSocketDisconnect, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from backend.app.core.config import settings
from backend.app.models import User
from backend.app.websocket.manager import ws_manager

router = APIRouter()

_WS_AUTH_TIMEOUT_SECONDS = 5.0
_FORBIDDEN_QUERY_CREDENTIAL_PARAMS = frozenset(
    {"token", "jwt", "access_token", "api_key", "x_api_key", "x-api-key", "authorization"}
)


def _has_query_credentials(websocket: WebSocket) -> bool:
    return any(k.lower() in _FORBIDDEN_QUERY_CREDENTIAL_PARAMS for k in websocket.query_params.keys())


def _is_browser_ws(websocket: WebSocket) -> bool:
    headers = websocket.headers
    return bool(
        headers.get("origin")
        or headers.get("sec-fetch-site")
        or headers.get("sec-fetch-mode")
    )


async def _authenticate_user_jwt(token: str) -> User | None:
    if not token or isinstance(token, str) is False:
        return None
    try:
        payload = jwt.decode(token.strip(), settings.secret_key, algorithms=["HS256"])
        raw_sub = payload.get("sub")
        user_id = uuid.UUID(str(raw_sub))
    except (jwt.PyJWTError, ValueError, TypeError):
        return None

    # Use a short-lived NullPool engine so long-lived WebSockets never hold
    # pooled DB connections open and remain loop-safe across TestClient/uvicorn.
    engine = create_async_engine(settings.database_url, poolclass=NullPool)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as db:
            result = await db.execute(select(User).where(User.id == user_id))
            return result.scalar_one_or_none()
    finally:
        await engine.dispose()


def _verify_ws_edge_key(websocket: WebSocket, x_api_key: str | None) -> bool:
    if not x_api_key or _is_browser_ws(websocket):
        return False
    configured_key = settings.edge_api_key or ""
    return bool(configured_key and hmac.compare_digest(x_api_key, configured_key))


async def _authenticate_websocket(
    websocket: WebSocket,
    *,
    allowed_roles: tuple[str, ...],
    allow_edge_key: bool = False,
) -> tuple[bool, str, User | None, bool]:
    """Authenticate a WebSocket via handshake headers or first-frame JSON auth.

    Credentials in URL query parameters are unconditionally rejected to avoid
    exposing JWTs/keys in URLs, history, or access logs.

    Returns ``(ok, actor_kind_or_error, user_obj, already_accepted)``.
    """
    if _has_query_credentials(websocket):
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return False, "Credentials in WebSocket URL query string are forbidden", None, False

    auth_header = websocket.headers.get("authorization")
    x_api_key = websocket.headers.get("x-api-key")

    if auth_header is not None and x_api_key is not None:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return False, "Conflicting WebSocket credentials", None, False

    if x_api_key is not None:
        if not allow_edge_key or not _verify_ws_edge_key(websocket, x_api_key):
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return False, "Unauthorized Edge API key for WebSocket channel", None, False
        return True, "edge", None, False

    if auth_header is not None:
        scheme, _, raw_token = auth_header.partition(" ")
        if scheme.lower() != "bearer" or not raw_token.strip():
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return False, "Invalid Authorization header", None, False
        user = await _authenticate_user_jwt(raw_token)
        if user is None or user.role not in allowed_roles:
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return False, "Invalid, expired, or unauthorized JWT", None, False
        return True, "user", user, False

    # Browser WebSocket path: accept transport and require explicit first-frame JSON auth
    # before registering into any broadcast channel.
    await websocket.accept()
    try:
        raw_msg = await asyncio.wait_for(
            websocket.receive_text(),
            timeout=_WS_AUTH_TIMEOUT_SECONDS,
        )
        frame = json.loads(raw_msg)
    except Exception:
        try:
            await websocket.send_json({"type": "error", "detail": "Authentication required"})
        except Exception:
            pass
        try:
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        except Exception:
            pass
        return False, "Missing or malformed auth frame", None, True

    if not isinstance(frame, dict) or frame.get("type") != "auth":
        try:
            await websocket.send_json({"type": "error", "detail": "First frame must be auth"})
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        except Exception:
            pass
        return False, "Unauthenticated frame rejected", None, True

    token = frame.get("token")
    if not isinstance(token, str):
        try:
            await websocket.send_json({"type": "error", "detail": "Invalid auth token payload"})
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        except Exception:
            pass
        return False, "Missing token in auth frame", None, True

    user = await _authenticate_user_jwt(token)
    if user is None or user.role not in allowed_roles:
        try:
            await websocket.send_json({"type": "error", "detail": "Authentication failed"})
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        except Exception:
            pass
        return False, "Invalid, expired, or unauthorized JWT", None, True

    await ws_manager.send_personal(websocket, {"type": "auth_ok", "role": user.role})
    return True, "user", user, True


async def _handle_incoming(websocket: WebSocket, text_data: str) -> None:
    try:
        msg = json.loads(text_data)
        if isinstance(msg, dict) and msg.get("type") == "ping":
            await websocket.send_json({"type": "pong", "t": msg.get("t")})
    except Exception:
        pass


async def _run_channel(
    websocket: WebSocket,
    channel: str,
    *,
    already_accepted: bool,
) -> None:
    if already_accepted:
        await ws_manager.register(websocket, channel)
    else:
        await ws_manager.connect(websocket, channel)
    try:
        while True:
            data = await websocket.receive_text()
            await _handle_incoming(websocket, data)
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket, channel)


@router.websocket("/ws/events")
async def events_ws(websocket: WebSocket) -> None:
    ok, _kind, _user, accepted = await _authenticate_websocket(
        websocket,
        allowed_roles=("ADMIN", "AUTHORITY", "VIEWER"),
        allow_edge_key=False,
    )
    if not ok:
        return
    await _run_channel(websocket, "events", already_accepted=accepted)


@router.websocket("/ws/camera/{camera_id}")
async def camera_ws(websocket: WebSocket, camera_id: str) -> None:
    ok, _kind, _user, accepted = await _authenticate_websocket(
        websocket,
        allowed_roles=("ADMIN", "AUTHORITY"),
        allow_edge_key=True,
    )
    if not ok:
        return
    await _run_channel(websocket, f"camera:{camera_id}", already_accepted=accepted)


@router.websocket("/ws/buses")
async def buses_ws(websocket: WebSocket) -> None:
    ok, _kind, _user, accepted = await _authenticate_websocket(
        websocket,
        allowed_roles=("ADMIN", "AUTHORITY", "VIEWER"),
        allow_edge_key=False,
    )
    if not ok:
        return
    await _run_channel(websocket, "buses", already_accepted=accepted)


@router.websocket("/ws/notifications")
async def notifications_ws(websocket: WebSocket) -> None:
    ok, _kind, user, accepted = await _authenticate_websocket(
        websocket,
        allowed_roles=("ADMIN", "AUTHORITY", "VIEWER"),
        allow_edge_key=False,
    )
    if not ok or user is None:
        return
    await _run_channel(websocket, f"notifications:{user.id}", already_accepted=accepted)

