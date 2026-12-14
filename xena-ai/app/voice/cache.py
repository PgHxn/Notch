"""Simpanan audio untuk kalimat tetap, supaya jawaban umum langsung bersuara.

Hanya kalimat dari daftar tetap yang pernah ditulis ke disk. Jawaban AI dan isi obrolan tidak disimpan.
"""
from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable, Iterable
from pathlib import Path

log = logging.getLogger("xena.speak")


class PhraseCache:
    def __init__(self, root: Path, phrases: Iterable[str], *, identity: Callable[[str], str]) -> None:
        self._root = root
        self._phrases = frozenset(phrases)
        self._identity = identity  # pembeda suara per mesin; berganti suara = berkas lain

    def path(self, engine: str, text: str) -> Path | None:
        """Berkas untuk kalimat ini dengan suara yang dipakai SEKARANG, atau None bila tidak boleh disimpan.
        Ambil sebelum sintesis, supaya ganti suara di tengah jalan tidak menaruh audio di berkas yang salah."""
        if text not in self._phrases:
            return None
        key = "\0".join((engine, self._identity(engine), text))
        return self._root / f"{hashlib.sha256(key.encode('utf-8')).hexdigest()[:32]}.audio"

    def get(self, path: Path) -> bytes | None:
        try:
            return path.read_bytes() or None
        except OSError:
            return None

    def put(self, path: Path, data: bytes) -> None:
        if not data:
            return
        tmp = path.with_suffix(".part")
        try:
            self._root.mkdir(parents=True, exist_ok=True)
            tmp.write_bytes(data)
            tmp.replace(path)
        except OSError:
            log.warning("Simpanan suara tidak bisa ditulis")

    def drop(self, path: Path) -> None:
        path.unlink(missing_ok=True)
