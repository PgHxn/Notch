"""Jembatan ke notch: kirim `action_request` lewat WebSocket, tunggu `action_result`.

Notch (frontend) menjalankannya lewat Tauri `invoke` ke fitur native Windows-Island.
"""
from __future__ import annotations

import asyncio
import secrets
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

SendNotch = Callable[[dict], Awaitable[bool]]

DEFAULT_TIMEOUT = 8.0
MAX_ERROR_CHARS = 200


@dataclass
class BridgeResult:
    ok: bool
    data: dict = field(default_factory=dict)
    error: str | None = None


class IslandBridge:
    def __init__(self, send_notch: SendNotch, *, timeout: float = DEFAULT_TIMEOUT) -> None:
        self._send = send_notch
        self._timeout = timeout
        self._pending: dict[str, asyncio.Future[BridgeResult]] = {}

    async def call(self, action: str, args: dict) -> BridgeResult:
        request_id = secrets.token_urlsafe(9)
        future: asyncio.Future[BridgeResult] = asyncio.get_running_loop().create_future()
        self._pending[request_id] = future
        try:
            sent = await self._send({"type": "action_request", "id": request_id, "action": action, "args": args})
            if not sent:
                return BridgeResult(False, error="Notch tidak terhubung.")
            try:
                return await asyncio.wait_for(future, self._timeout)
            except asyncio.TimeoutError:
                return BridgeResult(False, error="Notch tidak merespons.")
        finally:
            self._pending.pop(request_id, None)

    def resolve(self, request_id: object, ok: object, data: object, error: object) -> bool:
        """Dipanggil saat `action_result` tiba dari notch. Id tak dikenal diabaikan."""
        if not isinstance(request_id, str):
            return False
        future = self._pending.get(request_id)
        if future is None or future.done():
            return False
        if ok is True:
            future.set_result(BridgeResult(True, data if isinstance(data, dict) else {}))
        else:
            message = error if isinstance(error, str) and error.strip() else "Aksi gagal dijalankan."
            future.set_result(BridgeResult(False, error=message[:MAX_ERROR_CHARS]))
        return True

    def fail_all(self, error: str = "Notch terputus.") -> None:
        for future in list(self._pending.values()):
            if not future.done():
                future.set_result(BridgeResult(False, error=error))

    @property
    def pending(self) -> int:
        return len(self._pending)
