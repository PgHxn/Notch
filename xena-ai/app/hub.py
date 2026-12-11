"""Daftar klien WebSocket. Tiap klien punya peran: notch (menjalankan aksi + menampilkan izin),
settings (jendela Pengaturan), atau ui (lainnya)."""
from __future__ import annotations

import asyncio

from fastapi import WebSocket

ROLE_NOTCH = "notch"
ROLE_SETTINGS = "settings"
ROLE_UI = "ui"
ROLES = {ROLE_NOTCH, ROLE_SETTINGS, ROLE_UI}


def normalize_role(value: object) -> str:
    return value if isinstance(value, str) and value in ROLES else ROLE_UI


class Client:
    """Satu koneksi WebSocket; kirim dikunci agar tidak saling menimpa."""

    def __init__(self, ws: WebSocket, role: str = ROLE_UI) -> None:
        self.ws = ws
        self.role = role
        self._lock = asyncio.Lock()

    async def send(self, payload: dict) -> bool:
        try:
            async with self._lock:
                await self.ws.send_json(payload)
            return True
        except Exception:  # noqa: BLE001 - koneksi putus
            return False


class Hub:
    def __init__(self) -> None:
        self.clients: list[Client] = []

    def add(self, client: Client) -> None:
        self.clients.append(client)

    def discard(self, client: Client) -> None:
        if client in self.clients:
            self.clients.remove(client)

    def has_notch(self) -> bool:
        return any(c.role == ROLE_NOTCH for c in self.clients)

    async def broadcast(self, payload: dict) -> None:
        for client in list(self.clients):
            if not await client.send(payload):
                self.discard(client)

    async def send_notch(self, payload: dict) -> bool:
        """Kirim ke notch yang tersambung paling baru. True jika terkirim."""
        for client in reversed([c for c in self.clients if c.role == ROLE_NOTCH]):
            if await client.send(payload):
                return True
            self.discard(client)
        return False
