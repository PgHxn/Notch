"""Daftar proyek yang boleh disentuh Xena (projects.json di %APPDATA%\\WindowsIsland\\xena\\).

Xena hanya membaca, menulis, dan menjalankan perintah di dalam folder proyek yang kamu daftarkan
sendiri di Pengaturan. Nama proyek = nama foldernya (mis. D:\\Widget -> "Widget").
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

from .. import config

MAX_PROJECTS = 30


class ProjectError(ValueError):
    """Pesan siap tampil ke pengguna."""


@dataclass(frozen=True)
class Project:
    name: str
    path: str


def _protected_dirs() -> list[Path]:
    """Folder sistem dan folder induk akun: terlalu luas/sensitif untuk jadi proyek."""
    home = Path.home()
    env = os.environ.get
    names = [env("SystemRoot"), env("windir"), env("ProgramFiles"), env("ProgramFiles(x86)"), env("ProgramData")]
    dirs = [Path(n) for n in names if n]
    return dirs + [home.parent, home, home / "AppData"]


def _clean_path(value: object) -> Path:
    if not isinstance(value, str) or not value.strip():
        raise ProjectError("Isi alamat folder proyek.")
    text = value.strip().strip('"')
    if len(text) > 260 or any(ord(c) < 32 for c in text):
        raise ProjectError("Alamat folder tidak valid.")
    path = Path(os.path.expandvars(text))
    if not path.is_absolute():
        raise ProjectError("Pakai alamat lengkap, misalnya D:\\Proyek\\Widget.")
    try:
        resolved = path.resolve(strict=True)
    except (OSError, RuntimeError):
        raise ProjectError("Folder itu tidak ditemukan.") from None
    if not resolved.is_dir():
        raise ProjectError("Itu bukan folder.")
    if resolved == Path(resolved.anchor):
        raise ProjectError("Pilih folder proyeknya, bukan seluruh drive.")
    for blocked in _protected_dirs():
        try:
            blocked = blocked.resolve()
        except OSError:
            continue
        same = os.path.normcase(str(resolved)) == os.path.normcase(str(blocked))
        inside_system = blocked.name.lower() in ("windows", "program files", "program files (x86)", "programdata") and (
            os.path.normcase(str(blocked)) in map(os.path.normcase, map(str, resolved.parents))
        )
        if same or inside_system:
            raise ProjectError("Folder sistem atau folder akun Windows terlalu luas untuk jadi proyek. Pilih folder proyeknya saja.")
    return resolved


class ProjectStore:
    def __init__(self, path: Path | None = None) -> None:
        self._path = path or (config.data_dir() / "projects.json")
        self._paths: list[str] = self._load()

    def _load(self) -> list[str]:
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return []
        except (OSError, ValueError):
            try:
                os.replace(self._path, self._path.with_suffix(".json.bak"))
            except OSError:
                pass
            return []
        items = raw.get("projects") if isinstance(raw, dict) else None
        return [p for p in items if isinstance(p, str)][:MAX_PROJECTS] if isinstance(items, list) else []

    def _save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps({"version": 1, "projects": self._paths}, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self._path)

    def list(self) -> list[Project]:
        return [Project(Path(p).name or p, p) for p in self._paths]

    def validate_new(self, value: object) -> Project:
        """Periksa folder yang akan didaftarkan tanpa menyimpannya."""
        path = _clean_path(value)
        name = path.name
        if len(self._paths) >= MAX_PROJECTS:
            raise ProjectError(f"Maksimal {MAX_PROJECTS} proyek.")
        for existing in self.list():
            if existing.name.lower() == name.lower():
                if os.path.normcase(existing.path) == os.path.normcase(str(path)):
                    raise ProjectError("Proyek itu sudah terdaftar.")
                raise ProjectError(f'Sudah ada proyek bernama "{existing.name}". Nama folder tiap proyek harus berbeda.')
        return Project(name, str(path))

    def add(self, value: object) -> Project:
        project = self.validate_new(value)
        path, name = Path(project.path), project.name
        self._paths.append(str(path))
        self._save()
        return Project(name, str(path))

    def remove(self, value: object) -> bool:
        if not isinstance(value, str):
            return False
        target = os.path.normcase(value.strip())
        keep = [p for p in self._paths if os.path.normcase(p) != target]
        if len(keep) == len(self._paths):
            return False
        self._paths = keep
        self._save()
        return True

    def find(self, name: object) -> Project:
        """Cari proyek dari nama (tanpa memperhatikan huruf besar/kecil, boleh sebagian nama)."""
        if not isinstance(name, str) or not name.strip():
            raise ProjectError("Sebutkan nama proyeknya.")
        wanted = name.strip().lower()
        projects = self.list()
        if not projects:
            raise ProjectError("Belum ada proyek terdaftar. Tambahkan di Pengaturan Xena, tab Proyek.")
        exact = [p for p in projects if p.name.lower() == wanted]
        if len(exact) == 1:
            return exact[0]
        partial = [p for p in projects if wanted in p.name.lower()]
        if len(partial) == 1:
            return partial[0]
        if not partial:
            names = ", ".join(p.name for p in projects)
            raise ProjectError(
                f'Proyek "{name.strip()[:40]}" tidak terdaftar. Proyek yang ada: {names}. '
                "Untuk menambah, tulis alamat lengkap foldernya di pesan (misalnya D:\\mobil) atau tambahkan di Pengaturan Xena, tab Proyek."
            )
        raise ProjectError(f'Nama "{name.strip()[:40]}" cocok dengan beberapa proyek: {", ".join(p.name for p in partial)}.')

    def payload(self) -> dict:
        return {
            "type": "projects",
            "projects": [{"name": p.name, "path": p.path, "exists": Path(p.path).is_dir()} for p in self.list()],
        }
