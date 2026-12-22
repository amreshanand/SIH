"""Security and streaming tests for Edge MJPEG server (TASK-P1-05 / FE-EDGE-020)."""

from __future__ import annotations

import http.client
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

import jwt

from edge.streaming.server import MjpegStreamServer

_SECRET = "edge-mjpeg-test-secret-key-32-chars-minimum"
_EDGE_KEY = "edge-device-secret-key-12345"


def _make_jwt(role: str, expired: bool = False) -> str:
    delta = timedelta(minutes=-5) if expired else timedelta(minutes=10)
    return jwt.encode(
        {"sub": "00000000-0000-0000-0000-000000000001", "role": role, "exp": datetime.now(UTC) + delta},
        _SECRET,
        algorithm="HS256",
    )


def _request(port: int, path: str, headers: dict[str, str] | None = None) -> tuple[int, dict[str, str], bytes]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
    try:
        conn.request("GET", path, headers=headers or {})
        resp = conn.getresponse()
        if path.startswith("/stream") and resp.status == 200:
            chunk = resp.read(256)
            return resp.status, dict(resp.getheaders()), chunk
        body = resp.read()
        return resp.status, dict(resp.getheaders()), body
    finally:
        conn.close()


def test_mjpeg_server_enforces_auth_roles_cors_and_no_url_secrets():
    srv = MjpegStreamServer(
        host="127.0.0.1",
        port=0,
        api_key=_EDGE_KEY,
        jwt_secret=_SECRET,
        cors_origins="http://localhost:3000",
    )
    srv.start()
    try:
        port = srv._httpd.server_address[1]
        srv.publish(b"\xff\xd8\xff\xe0TESTJPEG\xff\xd9", 1)

        # 1. Anonymous rejected with 401 on HTML and MJPEG stream, no wildcard CORS
        for path in ("/", "/stream.mjpg"):
            status, hdrs, _ = _request(port, path)
            assert status == 401
            assert hdrs.get("Access-Control-Allow-Origin") != "*"

        # 2. Query-string credentials forbidden (400)
        admin_tok = _make_jwt("ADMIN")
        assert _request(port, f"/stream.mjpg?token={admin_tok}")[0] == 400
        assert _request(port, f"/stream.mjpg?api_key={_EDGE_KEY}")[0] == 400

        # 3. Expired / invalid JWT -> 401; VIEWER -> 403
        assert _request(port, "/stream.mjpg", {"Authorization": f"Bearer {_make_jwt('ADMIN', expired=True)}"})[0] == 401
        assert _request(port, "/stream.mjpg", {"Authorization": "Bearer bogus.token.value"})[0] == 401
        assert _request(port, "/stream.mjpg", {"Authorization": f"Bearer {_make_jwt('VIEWER')}"})[0] == 403

        # 4. Browser Origin + Edge X-API-Key -> 403; bad X-API-Key -> 401
        assert _request(port, "/stream.mjpg", {"X-API-Key": _EDGE_KEY, "Origin": "http://localhost:3000"})[0] == 403
        assert _request(port, "/stream.mjpg", {"X-API-Key": "wrong-key"})[0] == 401

        # 5. Valid AUTHORITY JWT + allowed Origin -> 200 JPEG stream + strict Origin CORS header
        auth_tok = _make_jwt("AUTHORITY")
        status, hdrs, body = _request(
            port,
            "/stream.mjpg",
            {"Authorization": f"Bearer {auth_tok}", "Origin": "http://localhost:3000"},
        )
        assert status == 200
        assert hdrs.get("Access-Control-Allow-Origin") == "http://localhost:3000"
        assert "multipart/x-mixed-replace" in hdrs.get("Content-Type", "")
        assert b"TESTJPEG" in body

        # 6. Disallowed Origin receives no Access-Control-Allow-Origin header
        status_disallowed, hdrs_disallowed, _ = _request(
            port,
            "/",
            {"Authorization": f"Bearer {admin_tok}", "Origin": "https://evil.example"},
        )
        assert status_disallowed == 200
        assert "Access-Control-Allow-Origin" not in hdrs_disallowed

        # 7. Non-browser Edge device X-API-Key -> 200 stream
        status_edge, _, body_edge = _request(port, "/stream.mjpg", {"X-API-Key": _EDGE_KEY})
        assert status_edge == 200
        assert b"TESTJPEG" in body_edge
    finally:
        srv.stop()
    assert srv.running is False
