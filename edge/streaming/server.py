from __future__ import annotations

import hmac
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import jwt


class FrameStore:
    """Thread-safe holder for the most recent annotated frame (JPEG bytes)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._jpeg: bytes | None = None
        self._frame_no: int = 0
        self._timestamp: float = 0.0

    def set(self, jpeg: bytes, frame_no: int) -> None:
        with self._lock:
            self._jpeg = jpeg
            self._frame_no = frame_no
            self._timestamp = time.time()

    def get(self) -> tuple[bytes | None, int]:
        with self._lock:
            return self._jpeg, self._frame_no

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "jpeg_ready": self._jpeg is not None,
                "frame_no": self._frame_no,
                "timestamp": self._timestamp,
            }


MJPEG_BOUNDARY = "urbansense-frame"
MJPEG_HEADER = b"--" + MJPEG_BOUNDARY.encode() + b"\r\nContent-Type: image/jpeg\r\n"
MJPEG_TRAILER = b"\r\n"
_MJPEG_CONTENT_TYPE = "multipart/x-mixed-replace; boundary=" + MJPEG_BOUNDARY
_FORBIDDEN_QUERY_PARAMS = frozenset(
    {"token", "jwt", "access_token", "api_key", "x_api_key", "x-api-key", "authorization"}
)


def encode_mjpeg_part(jpeg: bytes) -> bytes:
    return (
        MJPEG_HEADER
        + b"Content-Length: "
        + str(len(jpeg)).encode()
        + b"\r\n\r\n"
        + jpeg
        + MJPEG_TRAILER
    )


def _normalize_origins(raw: str | list[str] | tuple[str, ...] | None) -> frozenset[str]:
    if not raw:
        return frozenset()
    items = raw.split(",") if isinstance(raw, str) else raw
    return frozenset(o.strip().rstrip("/") for o in items if isinstance(o, str) and o.strip() and o.strip() != "*")


def _is_browser_headers(headers) -> bool:
    return bool(
        headers.get("Origin")
        or headers.get("Sec-Fetch-Site")
        or headers.get("Sec-Fetch-Mode")
    )


def _authorize_request(
    headers,
    query: str,
    *,
    api_key: str,
    jwt_secret: str,
    allowed_roles: tuple[str, ...],
) -> tuple[int, str]:
    """Authenticate Edge MJPEG HTTP requests without allowing query-string credentials."""
    params = parse_qs(query, keep_blank_values=True)
    if any(k.lower() in _FORBIDDEN_QUERY_PARAMS for k in params):
        return 400, "Credentials in URL query string are forbidden"

    auth_header = headers.get("Authorization")
    x_api_key = headers.get("X-API-Key")

    if auth_header and x_api_key:
        return 401, "Conflicting authentication headers"

    if x_api_key is not None:
        if _is_browser_headers(headers):
            return 403, "Edge API key cannot be used from browser requests"
        if not api_key or not hmac.compare_digest(x_api_key, api_key):
            return 401, "Invalid edge API key"
        return 200, "edge"

    if auth_header:
        scheme, _, token = auth_header.partition(" ")
        if scheme.lower() != "bearer" or not token.strip() or not jwt_secret:
            return 401, "Invalid or unconfigured Bearer authentication"
        try:
            payload = jwt.decode(token.strip(), jwt_secret, algorithms=["HS256"])
        except jwt.PyJWTError:
            return 401, "Invalid or expired token"
        role = str(payload.get("role") or "").upper()
        if role not in allowed_roles:
            return 403, "Authority or admin role required for stream access"
        return 200, role

    return 401, "Authentication required"


def _make_handler(
    store: FrameStore,
    stop_event: threading.Event,
    *,
    api_key: str,
    jwt_secret: str,
    allowed_roles: tuple[str, ...],
    allowed_origins: frozenset[str],
):
    class MjpegHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = "UrbanSenseEdge/1.0"

        def log_message(self, format: str, *args) -> None:
            return

        def _send_common_headers(self) -> None:
            origin = (self.headers.get("Origin") or "").strip().rstrip("/")
            if origin and origin in allowed_origins:
                self.send_header("Access-Control-Allow-Origin", origin)
                self.send_header("Vary", "Origin")
            self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
            self.send_header("Pragma", "no-cache")

        def _send_error_json(self, status_code: int, detail: str) -> None:
            body = json.dumps({"detail": detail}).encode("utf-8")
            self.send_response(status_code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            if status_code == 401:
                self.send_header("WWW-Authenticate", "Bearer")
            self._send_common_headers()
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            parsed = urlsplit(self.path)
            auth_status, detail = _authorize_request(
                self.headers,
                parsed.query,
                api_key=api_key,
                jwt_secret=jwt_secret,
                allowed_roles=allowed_roles,
            )
            if auth_status != 200:
                self._send_error_json(auth_status, detail)
                return

            clean_path = parsed.path
            if clean_path.rstrip("/") in ("", "/index.html", "/"):
                body = (
                    b"<html><body><h2>UrbanSense Edge MJPEG Stream</h2>"
                    b'<img src="/stream.mjpg" style="width:100%;max-width:960px"></body></html>'
                )
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(body)))
                self._send_common_headers()
                self.end_headers()
                self.wfile.write(body)
                return

            if not clean_path.startswith("/stream"):
                self._send_error_json(404, "Not found")
                return

            self.send_response(200)
            self.send_header("Content-Type", _MJPEG_CONTENT_TYPE)
            self._send_common_headers()
            self.end_headers()

            try:
                while not stop_event.is_set():
                    jpeg, _ = store.get()
                    if jpeg:
                        self.wfile.write(encode_mjpeg_part(jpeg))
                        self.wfile.flush()
                    else:
                        self.wfile.write(
                            encode_mjpeg_part(
                                b"\xff\xd8"  # placeholder empty JPEG marker
                                b"\xff\xd9"
                            )
                        )
                        self.wfile.flush()
                    if stop_event.wait(0.05):
                        break
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass

    return MjpegHandler


class MjpegStreamServer:
    """Background authenticated MJPEG HTTP server exposing the latest annotated frame."""

    def __init__(
        self,
        host: str = "0.0.0.0",
        port: int = 8001,
        *,
        api_key: str | None = None,
        jwt_secret: str | None = None,
        allowed_roles: tuple[str, ...] = ("ADMIN", "AUTHORITY"),
        cors_origins: str | list[str] | tuple[str, ...] | None = None,
    ) -> None:
        self.host = host
        self.port = port
        self.store = FrameStore()
        self._stop_event = threading.Event()
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

        if api_key is None or jwt_secret is None or cors_origins is None:
            try:
                from edge.config.settings import settings as edge_settings

                if api_key is None:
                    api_key = edge_settings.backend_api_key
                if jwt_secret is None:
                    jwt_secret = edge_settings.secret_key
                if cors_origins is None:
                    cors_origins = edge_settings.cors_origins
            except Exception:
                pass

        self._api_key = api_key or ""
        self._jwt_secret = jwt_secret or ""
        self._allowed_roles = tuple(r.upper() for r in allowed_roles)
        self._allowed_origins = _normalize_origins(cors_origins)

    def start(self) -> None:
        self._stop_event.clear()
        handler = _make_handler(
            self.store,
            self._stop_event,
            api_key=self._api_key,
            jwt_secret=self._jwt_secret,
            allowed_roles=self._allowed_roles,
            allowed_origins=self._allowed_origins,
        )
        try:
            self._httpd = ThreadingHTTPServer((self.host, self.port), handler)
            self._thread = threading.Thread(daemon=True, target=self._httpd.serve_forever)
            self._thread.start()
        except OSError as exc:
            self._httpd = None
            raise RuntimeError(f"Could not bind MJPEG server on {self.host}:{self.port}: {exc}") from exc

    @property
    def running(self) -> bool:
        return self._httpd is not None

    def publish(self, jpeg: bytes, frame_no: int) -> None:
        if self._httpd is None:
            return
        self.store.set(jpeg, frame_no)

    def snapshot(self) -> dict:
        return {"host": self.host, "port": self.port, "running": self.running, **self.store.snapshot()}

    def stop(self) -> None:
        self._stop_event.set()
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()
            self._httpd = None
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=1.0)
            self._thread = None
