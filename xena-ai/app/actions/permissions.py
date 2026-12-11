"""Sistem Izin 3 Tingkat + daftar "Selalu izinkan" (permissions.json).

Tier 1: otomatis. Tier 2: tanya dulu, boleh "Selalu izinkan". Tier 3: wajib izin manual tiap
kali; tidak pernah masuk daftar "Selalu izinkan", apa pun yang diminta.
"""
from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass
from pathlib import Path

from .. import config
from .approvals import ApprovalBroker
from .catalog import CATALOG, TIER_ASK, TIER_AUTO, ActionSpec, get as get_spec, preview_text

log = logging.getLogger("xena.permissions")

TAINT_NOTE = (
    "Catatan: aksi ini diminta setelah Xena membaca data dari luar "
    "(notifikasi, tugas, judul lagu, isi file, atau keluaran terminal)."
)


class PermissionStore:
    """Daftar id aksi yang sudah diberi "Selalu izinkan". Disimpan atomik di %APPDATA%."""

    def __init__(self, path: Path | None = None) -> None:
        self._path = path or (config.data_dir() / "permissions.json")
        self._always: set[str] = self._load()

    def _load(self) -> set[str]:
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return set()
        except (OSError, ValueError):
            try:
                os.replace(self._path, self._path.with_suffix(".json.bak"))
            except OSError:
                pass
            return set()
        items = raw.get("always_allow") if isinstance(raw, dict) else None
        return {i for i in items if isinstance(i, str)} if isinstance(items, list) else set()

    def _save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_suffix(".json.tmp")
        payload = {"version": 1, "always_allow": sorted(self._always)}
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self._path)

    def is_always(self, action_id: str) -> bool:
        return action_id in self._always

    def allow(self, action_id: str) -> None:
        if action_id not in self._always:
            self._always.add(action_id)
            self._save()

    def revoke(self, action_id: str) -> bool:
        if action_id not in self._always:
            return False
        self._always.discard(action_id)
        self._save()
        return True

    def clear(self) -> None:
        if self._always:
            self._always.clear()
            self._save()

    def ids(self) -> set[str]:
        return set(self._always)


@dataclass(frozen=True)
class Authorization:
    allowed: bool
    how: str  # auto | always | once | deny | timeout | unavailable


class PermissionEngine:
    def __init__(self, store: PermissionStore, broker: ApprovalBroker) -> None:
        self.store = store
        self._broker = broker

    async def authorize(
        self,
        spec: ActionSpec,
        args: dict,
        *,
        tainted: bool = False,
        cwd: str | None = None,
        danger: str | None = None,
        preview: str | None = None,
    ) -> Authorization:
        """Putuskan apakah aksi boleh jalan. `tainted` = konteks memuat teks dari luar, jadi
        "Selalu izinkan" diabaikan dan pengguna tetap ditanya. `preview` menggantikan baris
        teknis bawaan (mis. perintah terminal lengkap atau cuplikan isi file)."""
        if spec.tier <= TIER_AUTO:
            return Authorization(True, "auto")
        if spec.tier == TIER_ASK and not tainted and self.store.is_always(spec.id):
            return Authorization(True, "always")

        preview = preview or preview_text(spec, args)
        if tainted:
            preview = f"{preview}\n{TAINT_NOTE}"
        decision = await self._broker.ask(
            tier=spec.tier, title=spec.describe(args), preview=preview, cwd=cwd, danger=danger
        )
        if decision == "always" and spec.tier == TIER_ASK:
            self.store.allow(spec.id)
            return Authorization(True, "always")
        if decision in ("once", "always"):
            return Authorization(True, "once")
        return Authorization(False, decision)

    def set_always(self, action_id: str, value: bool) -> bool:
        """Dipakai jendela Pengaturan. Hanya aksi Tier 2 yang boleh masuk daftar."""
        spec = get_spec(action_id)
        if spec is None or spec.tier != TIER_ASK:
            return False
        if value:
            self.store.allow(action_id)
        else:
            self.store.revoke(action_id)
        return True

    def payload(self) -> dict:
        """Isi tab Izin di jendela Pengaturan."""
        always = self.store.ids()
        actions = [
            {
                "id": s.id,
                "tier": s.tier,
                "title": s.doc[:1].upper() + s.doc[1:],
                "always": s.id in always and s.tier == TIER_ASK,
            }
            for s in CATALOG.values()
        ]
        return {"type": "permissions", "actions": actions}
