"""Aksi yang dijalankan langsung oleh Xena Core (tanpa notch): status sistem dan waktu."""
from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import datetime
from typing import Any

import psutil

from .catalog import format_date_id

GIB = 1024**3


class LocalActions:
    def __init__(
        self,
        *,
        now: Callable[[], datetime] = datetime.now,
        cpu: Callable[[], float] | None = None,
        memory: Callable[[], Any] | None = None,
        battery: Callable[[], Any] | None = None,
    ) -> None:
        self._now = now
        self._cpu = cpu or (lambda: psutil.cpu_percent(interval=0.3))
        self._memory = memory or psutil.virtual_memory
        self._battery = battery or psutil.sensors_battery

    async def run(self, action_id: str, args: dict) -> dict:
        if action_id == "time.now":
            return {"text": format_date_id(self._now())}
        if action_id == "system.status":
            return await asyncio.to_thread(self._status)  # cpu_percent memblokir sebentar
        raise KeyError(action_id)

    def _status(self) -> dict:
        mem = self._memory()
        data: dict = {
            "cpu_percent": float(self._cpu()),
            "ram_percent": float(mem.percent),
            "ram_used_gb": mem.used / GIB,
            "ram_total_gb": mem.total / GIB,
            "battery_percent": None,
            "charging": None,
        }
        try:
            battery = self._battery()
        except Exception:  # noqa: BLE001 - sensor tidak tersedia di semua PC
            battery = None
        if battery is not None:
            data["battery_percent"] = float(battery.percent)
            data["charging"] = bool(battery.power_plugged)
        return data
