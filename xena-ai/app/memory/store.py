"""memory.db: ingatan Xena tentang pengguna, di %APPDATA%\\WindowsIsland\\xena\\.

Empat kategori. Penghapusan benar-benar membuang data dari berkas (secure_delete + VACUUM),
bukan menyembunyikannya. Data sensitif (PIN, password, kunci API, kartu) tidak pernah disimpan.
"""
from __future__ import annotations

import re
import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from .. import config
from ..brain.redactor import PLACEHOLDER, redact_text

CATEGORIES = ("fact", "style", "habit", "routine")
LABELS = {
    "fact": "Fakta Pribadi",
    "style": "Gaya Bicara",
    "habit": "Kebiasaan Harian",
    "routine": "Rutinitas / Skill",
}
MAX_ITEMS = 300
MIN_TEXT = 3
MAX_TEXT = 200

_SENSITIVE_WORDS = re.compile(
    r"(?i)\b(?:password|passwd|pwd|kata\s*sandi|katasandi|sandi|passcode|pin|otp|cvv|cvc|token|secret|"
    r"api[\s_-]?key|apikey|kunci\s+api|private\s+key|nomor\s+kartu|kartu\s+kredit|kartu\s+debit)\b"
)
_WORD = re.compile(r"[a-z0-9]{3,}")


class MemoryError_(ValueError):
    """Pesan siap tampil ke pengguna."""


@dataclass(frozen=True)
class Memory:
    id: int
    category: str
    text: str
    created_at: int
    updated_at: int
    is_new: bool
    source: str  # auto | user

    def payload(self) -> dict:
        return {
            "id": self.id,
            "category": self.category,
            "text": self.text,
            "created_at": self.created_at,
            "is_new": self.is_new,
        }


def is_sensitive(text: str) -> bool:
    """Lapis simpan: tolak teks yang memuat atau menyinggung data sensitif."""
    return redact_text(text).count > 0 or PLACEHOLDER in text or bool(_SENSITIVE_WORDS.search(text))


def clean_text(value: object) -> str:
    if not isinstance(value, str):
        raise MemoryError_("Isi ingatan harus berupa teks.")
    text = " ".join(value.split())
    if len(text) < MIN_TEXT:
        raise MemoryError_("Isi ingatan terlalu pendek.")
    if len(text) > MAX_TEXT:
        raise MemoryError_(f"Isi ingatan terlalu panjang (maksimal {MAX_TEXT} karakter).")
    if any(ord(c) < 32 for c in text):
        raise MemoryError_("Isi ingatan berisi karakter tidak valid.")
    if is_sensitive(text):
        raise MemoryError_("Teks itu tampak berisi data sensitif (kata sandi, PIN, kunci, atau kartu), jadi tidak disimpan.")
    return text


def _norm(text: str) -> str:
    return " ".join(text.lower().split())


def _tokens(text: str) -> set[str]:
    return set(_WORD.findall(text.lower()))


class MemoryStore:
    def __init__(self, path: Path | None = None) -> None:
        self._path = path or (config.data_dir() / "memory.db")
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS memories ("
                " id INTEGER PRIMARY KEY AUTOINCREMENT,"
                " category TEXT NOT NULL CHECK (category IN ('fact','style','habit','routine')),"
                " text TEXT NOT NULL,"
                " created_at INTEGER NOT NULL,"
                " updated_at INTEGER NOT NULL,"
                " seen INTEGER NOT NULL DEFAULT 0,"
                " source TEXT NOT NULL DEFAULT 'auto')"
            )
            db.execute("PRAGMA user_version = 1")

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self._path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA secure_delete = ON")  # isi yang dihapus ditimpa nol di berkas
        return db

    @staticmethod
    def _row(r: sqlite3.Row) -> Memory:
        return Memory(r["id"], r["category"], r["text"], r["created_at"], r["updated_at"], not r["seen"], r["source"])

    # ── tulis ───────────────────────────────────────────────
    def add(self, category: str, text: object, *, source: str = "auto") -> Memory | None:
        """Simpan satu ingatan. None bila sudah ada yang sama atau penyimpanan penuh.
        MemoryError_ bila isinya tidak valid atau sensitif."""
        if category not in CATEGORIES:
            raise MemoryError_("Kategori tidak dikenal.")
        clean = clean_text(text)
        now = int(time.time())
        with closing(self._connect()) as db, db:
            rows = db.execute("SELECT text FROM memories").fetchall()
            if len(rows) >= MAX_ITEMS or any(_norm(r["text"]) == _norm(clean) for r in rows):
                return None
            cur = db.execute(
                "INSERT INTO memories (category, text, created_at, updated_at, seen, source) VALUES (?,?,?,?,0,?)",
                (category, clean, now, now, source),
            )
            row = db.execute("SELECT * FROM memories WHERE id = ?", (cur.lastrowid,)).fetchone()
        return self._row(row)

    def update(self, memory_id: object, text: object) -> Memory:
        clean = clean_text(text)
        with closing(self._connect()) as db, db:
            if not isinstance(memory_id, int) or isinstance(memory_id, bool):
                raise MemoryError_("Ingatan tidak ditemukan.")
            others = db.execute("SELECT text FROM memories WHERE id != ?", (memory_id,)).fetchall()
            if any(_norm(r["text"]) == _norm(clean) for r in others):
                raise MemoryError_("Ingatan yang sama sudah ada.")
            cur = db.execute(
                "UPDATE memories SET text = ?, updated_at = ?, seen = 1, source = 'user' WHERE id = ?",
                (clean, int(time.time()), memory_id),
            )
            if cur.rowcount == 0:
                raise MemoryError_("Ingatan tidak ditemukan.")
            row = db.execute("SELECT * FROM memories WHERE id = ?", (memory_id,)).fetchone()
        return self._row(row)

    def mark_all_seen(self) -> None:
        with closing(self._connect()) as db, db:
            db.execute("UPDATE memories SET seen = 1 WHERE seen = 0")

    # ── hapus permanen ──────────────────────────────────────
    def _vacuum(self) -> None:
        with closing(self._connect()) as db:
            db.execute("VACUUM")  # buang halaman kosong dari berkas

    def delete(self, memory_id: object) -> bool:
        if not isinstance(memory_id, int) or isinstance(memory_id, bool):
            return False
        return self.delete_ids([memory_id]) > 0

    def delete_ids(self, ids: list[int]) -> int:
        if not ids:
            return 0
        with closing(self._connect()) as db, db:
            cur = db.executemany("DELETE FROM memories WHERE id = ?", [(i,) for i in ids])
            count = cur.rowcount
        self._vacuum()
        return count

    def delete_category(self, category: object) -> int:
        if category not in CATEGORIES:
            raise MemoryError_("Kategori tidak dikenal.")
        with closing(self._connect()) as db, db:
            count = db.execute("DELETE FROM memories WHERE category = ?", (category,)).rowcount
        self._vacuum()
        return count

    def delete_all(self) -> int:
        with closing(self._connect()) as db, db:
            count = db.execute("DELETE FROM memories").rowcount
        self._vacuum()
        return count

    # ── baca ────────────────────────────────────────────────
    def list(self, category: str | None = None) -> list[Memory]:
        with closing(self._connect()) as db:
            if category is None:
                rows = db.execute("SELECT * FROM memories ORDER BY id DESC").fetchall()
            else:
                rows = db.execute("SELECT * FROM memories WHERE category = ? ORDER BY id DESC", (category,)).fetchall()
        return [self._row(r) for r in rows]

    def get(self, memory_id: int) -> Memory | None:
        with closing(self._connect()) as db:
            row = db.execute("SELECT * FROM memories WHERE id = ?", (memory_id,)).fetchone()
        return self._row(row) if row else None

    def recall(self, query: str, limit: int = 12) -> list[Memory]:
        """Ingatan yang paling relevan untuk `query`: kata yang sama diutamakan, lalu yang terbaru."""
        items = self.list()
        if len(items) <= limit:
            return items
        words = _tokens(query)
        scored = sorted(items, key=lambda m: (-len(words & _tokens(m.text)), -m.id))
        return scored[:limit]

    def payload(self, *, no_cloud: bool = False) -> dict:
        items = self.list()
        return {
            "type": "memory",
            "items": [m.payload() for m in items],
            "labels": LABELS,
            "max_items": MAX_ITEMS,
            "no_cloud": no_cloud,
        }
