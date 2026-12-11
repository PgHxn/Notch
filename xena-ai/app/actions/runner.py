"""Penjalan aksi: validasi -> izin -> eksekusi (notch atau lokal) -> teks hasil."""
from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime

from . import catalog
from .bridge import IslandBridge
from .catalog import WHERE_LOCAL, ActionError, validate_args
from .local import LocalActions
from .permissions import PermissionEngine

log = logging.getLogger("xena.actions")

DENIED_TEXT = {
    "deny": "Pengguna menolak aksi ini.",
    "timeout": "Izin tidak dijawab, jadi aksi dibatalkan.",
    "unavailable": "Notch tidak terhubung, jadi izin tidak bisa diminta.",
}


@dataclass(frozen=True)
class ActionCall:
    id: str
    args: dict = field(default_factory=dict)


@dataclass
class ActionOutcome:
    call: ActionCall
    status: str  # done | denied | failed | invalid
    text: str  # kalimat Bahasa Indonesia untuk pengguna dan model
    data: dict = field(default_factory=dict)
    untrusted: bool = False  # `text` memuat teks dari luar (notifikasi, tugas, judul lagu)

    @property
    def ok(self) -> bool:
        return self.status == "done"


class ActionRunner:
    def __init__(
        self,
        permissions: PermissionEngine,
        bridge: IslandBridge,
        local: LocalActions,
        *,
        now: Callable[[], datetime] = datetime.now,
    ) -> None:
        self.permissions = permissions
        self._bridge = bridge
        self._local = local
        self._now = now

    def prompt_lines(self) -> list[str]:
        return catalog.prompt_lines()

    async def run(self, call: ActionCall, *, tainted: bool = False) -> ActionOutcome:
        spec = catalog.get(call.id)
        if spec is None:
            return ActionOutcome(call, "invalid", f'Aksi "{call.id[:40]}" tidak ada dalam daftar.')
        try:
            args = validate_args(spec, call.args, self._now())
        except ActionError as exc:
            return ActionOutcome(call, "invalid", f"Argumen tidak valid: {exc}")

        auth = await self.permissions.authorize(spec, args, tainted=tainted)
        if not auth.allowed:
            return ActionOutcome(call, "denied", DENIED_TEXT.get(auth.how, "Aksi tidak diizinkan."))

        if spec.where == WHERE_LOCAL:
            try:
                data = await self._local.run(spec.id, args)
            except Exception:  # noqa: BLE001
                log.exception("Aksi lokal %s gagal", spec.id)
                return ActionOutcome(call, "failed", "Gagal menjalankan aksi di Xena Core.")
        else:
            wire = spec.wire(args) if spec.wire else args
            result = await self._bridge.call(spec.id, wire)
            if not result.ok:
                return ActionOutcome(call, "failed", f"Gagal: {result.error}")
            data = result.data

        try:
            text = spec.summarize(args, data)
        except Exception:  # noqa: BLE001 - bentuk data tak terduga dari notch
            log.exception("Ringkasan aksi %s gagal", spec.id)
            text = "Aksi selesai dijalankan."
        return ActionOutcome(call, "done", text, data, untrusted=spec.untrusted)
