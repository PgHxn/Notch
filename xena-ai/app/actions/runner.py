"""Penjalan aksi: validasi -> izin -> eksekusi (notch atau lokal) -> teks hasil."""
from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime

from . import catalog
from .bridge import IslandBridge
from .catalog import WHERE_LOCAL, WHERE_WORKSPACE, ActionError, validate_args
from .local import LocalActions
from .permissions import PermissionEngine
from .workspace import Workspace

log = logging.getLogger("xena.actions")

DENIED_TEXT = {
    "deny": "Pengguna menolak aksi ini.",
    "timeout": "Izin tidak dijawab, jadi aksi dibatalkan.",
    "unavailable": "Notch tidak terhubung, jadi izin tidak bisa diminta.",
}


MSG_TAINTED_REFUSAL = (
    "Xena tidak mendaftarkan proyek setelah membaca data dari luar (file, terminal, notifikasi). "
    "Tambahkan manual di Pengaturan Xena, tab Proyek."
)
MSG_NOT_SAID = (
    "Alamat folder itu tidak kamu tulis sendiri di pesan ini, jadi tidak didaftarkan. "
    "Tulis alamat lengkapnya (misalnya D:\\mobil) atau tambahkan di Pengaturan Xena, tab Proyek."
)


def _norm_path(text: str) -> str:
    return text.strip().strip('"').replace("/", "\\").rstrip("\\").lower()


def _user_wrote(path: object, said: str) -> bool:
    """Alamat harus muncul di pesan pengguna (garis miring dan huruf besar/kecil diabaikan)."""
    wanted = _norm_path(path) if isinstance(path, str) else ""
    return bool(wanted) and wanted in said.replace("/", "\\").replace('"', "").lower()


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
        workspace: Workspace | None = None,
        *,
        now: Callable[[], datetime] = datetime.now,
    ) -> None:
        self.permissions = permissions
        self._bridge = bridge
        self._local = local
        self._workspace = workspace
        self._now = now

    def prompt_lines(self) -> list[str]:
        return catalog.prompt_lines()

    async def run(self, call: ActionCall, *, tainted: bool = False, said: str = "") -> ActionOutcome:
        """`said` = pesan asli pengguna pada giliran ini (dipakai aksi yang alamatnya harus ditulis pengguna sendiri)."""
        spec = catalog.get(call.id)
        if spec is None:
            return ActionOutcome(call, "invalid", f'Aksi "{call.id[:40]}" tidak ada dalam daftar.')
        try:
            args = validate_args(spec, call.args, self._now())
        except ActionError as exc:
            return ActionOutcome(call, "invalid", f"Argumen tidak valid: {exc}")

        if spec.clean_context:
            if tainted:
                return ActionOutcome(call, "denied", MSG_TAINTED_REFUSAL)
            if not _user_wrote(args.get("path", ""), said):
                return ActionOutcome(call, "denied", MSG_NOT_SAID)

        prepared = None
        if spec.where == WHERE_WORKSPACE:
            if self._workspace is None or not self._workspace.handles(spec.id):
                return ActionOutcome(call, "failed", "Kontrol proyek dan file belum aktif.")
            try:
                prepared = await self._workspace.prepare(spec, args)
            except ActionError as exc:
                return ActionOutcome(call, "invalid", str(exc))
            except Exception:  # noqa: BLE001
                log.exception("Persiapan aksi %s gagal", spec.id)
                return ActionOutcome(call, "failed", "Gagal menyiapkan aksi di Xena Core.")

        auth = await self.permissions.authorize(
            spec,
            args,
            tainted=tainted,
            cwd=prepared.cwd if prepared else None,
            danger=prepared.danger if prepared else None,
            preview=prepared.preview if prepared else None,
        )
        if not auth.allowed:
            return ActionOutcome(call, "denied", DENIED_TEXT.get(auth.how, "Aksi tidak diizinkan."))

        if spec.where == WHERE_WORKSPACE:
            assert self._workspace is not None and prepared is not None
            try:
                data = await self._workspace.run(spec.id, args, prepared)
            except ActionError as exc:
                return ActionOutcome(call, "failed", str(exc))
            except Exception:  # noqa: BLE001
                log.exception("Aksi %s gagal", spec.id)
                return ActionOutcome(call, "failed", "Gagal menjalankan aksi di Xena Core.")
        elif spec.where == WHERE_LOCAL:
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
