"""Broker izin: tampilkan Kartu Izin di notch lalu tunggu keputusan pengguna."""
from __future__ import annotations

import asyncio
import secrets
from collections.abc import Awaitable, Callable

SendNotch = Callable[[dict], Awaitable[bool]]
Waiting = Callable[[bool], Awaitable[None]]

DECISIONS = {"once", "always", "deny"}
DEFAULT_TIMEOUT = 60.0


class ApprovalBroker:
    """Satu Kartu Izin pada satu waktu. Hasil `ask`: once | always | deny | timeout | unavailable."""

    def __init__(
        self,
        send_notch: SendNotch,
        *,
        timeout: float = DEFAULT_TIMEOUT,
        on_waiting: Waiting | None = None,
    ) -> None:
        self._send = send_notch
        self._timeout = timeout
        self._on_waiting = on_waiting
        self._lock = asyncio.Lock()
        self._pending: dict[str, asyncio.Future[str]] = {}

    async def ask(
        self,
        *,
        tier: int,
        title: str,
        preview: str,
        cwd: str | None = None,
        danger: str | None = None,
    ) -> str:
        async with self._lock:
            approval_id = secrets.token_urlsafe(9)
            future: asyncio.Future[str] = asyncio.get_running_loop().create_future()
            self._pending[approval_id] = future
            payload: dict = {
                "type": "approval_request",
                "id": approval_id,
                "tier": 3 if tier >= 3 else 2,
                "title": title,
                "preview": preview,
            }
            if cwd:
                payload["cwd"] = cwd
            if danger:
                payload["danger"] = danger
            waiting = False
            try:
                if not await self._send(payload):
                    return "unavailable"
                waiting = True
                await self._notify(True)
                try:
                    return await asyncio.wait_for(future, self._timeout)
                except asyncio.TimeoutError:
                    await self._send({"type": "approval_cancel", "id": approval_id})
                    return "timeout"
            finally:
                self._pending.pop(approval_id, None)
                if waiting:
                    await self._notify(False)

    async def _notify(self, waiting: bool) -> None:
        if self._on_waiting is not None:
            await self._on_waiting(waiting)

    def resolve(self, approval_id: object, decision: object) -> bool:
        """Dipanggil saat pengguna menekan tombol. Id tak dikenal atau sudah selesai diabaikan."""
        if not isinstance(approval_id, str):
            return False
        future = self._pending.get(approval_id)
        if future is None or future.done():
            return False
        future.set_result(decision if isinstance(decision, str) and decision in DECISIONS else "deny")
        return True

    def cancel_all(self, reason: str = "unavailable") -> None:
        """Notch terputus: semua izin yang menunggu dianggap tidak terjawab."""
        for future in list(self._pending.values()):
            if not future.done():
                future.set_result(reason)

    @property
    def pending(self) -> int:
        return len(self._pending)
