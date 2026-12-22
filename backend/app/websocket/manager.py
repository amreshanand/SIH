from __future__ import annotations

import asyncio
from typing import Any

from fastapi import WebSocket


class ConnectionManager:
    """Concurrency-safe WebSocket channel registry with stale/shutdown cleanup."""

    def __init__(self) -> None:
        self.active_connections: dict[str, list[WebSocket]] = {}
        self._lock = asyncio.Lock()

    async def connect(self, websocket: WebSocket, channel: str) -> None:
        await websocket.accept()
        await self.register(websocket, channel)

    async def register(self, websocket: WebSocket, channel: str) -> None:
        """Register an already-accepted WebSocket without re-calling accept()."""
        async with self._lock:
            conns = self.active_connections.setdefault(channel, [])
            if websocket not in conns:
                conns.append(websocket)

    def disconnect(self, websocket: WebSocket, channel: str) -> None:
        conns = self.active_connections.get(channel)
        if conns is None:
            return
        remaining = [c for c in conns if c is not websocket]
        if remaining:
            self.active_connections[channel] = remaining
        else:
            self.active_connections.pop(channel, None)

    async def broadcast(self, channel: str, message: dict[str, Any]) -> None:
        async with self._lock:
            snapshot = list(self.active_connections.get(channel, ()))
        if not snapshot:
            return

        dead: list[WebSocket] = []
        for conn in snapshot:
            try:
                await conn.send_json(message)
            except Exception:
                dead.append(conn)

        if dead:
            dead_ids = {id(d) for d in dead}
            async with self._lock:
                current = self.active_connections.get(channel)
                if current is not None:
                    remaining = [c for c in current if id(c) not in dead_ids]
                    if remaining:
                        self.active_connections[channel] = remaining
                    else:
                        self.active_connections.pop(channel, None)

    async def send_personal(self, websocket: WebSocket, message: dict[str, Any]) -> None:
        try:
            await websocket.send_json(message)
        except Exception:
            pass

    async def close_all(self, code: int = 1001) -> None:
        """Close all tracked WebSockets cleanly on server shutdown."""
        async with self._lock:
            all_conns = [c for conns in self.active_connections.values() for c in conns]
            self.active_connections.clear()
        for conn in all_conns:
            try:
                await conn.close(code=code)
            except Exception:
                pass


ws_manager = ConnectionManager()
