"""Lokasi data pengguna dan file sesi Xena.

Semua data pengguna ada di %APPDATA%\\WindowsIsland\\xena\\, bukan di folder kode,
supaya tiap PC punya data dan API key sendiri.
"""
import json
import os
from pathlib import Path


def data_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home() / ".config")
    path = Path(base) / "WindowsIsland" / "xena"
    path.mkdir(parents=True, exist_ok=True)
    return path


def session_file() -> Path:
    return data_dir() / "session.json"


def write_session(port: int, token: str) -> None:
    """Tulis port + token sesi. Dibaca frontend lewat Tauri command `xena_session`."""
    payload = {"port": port, "token": token, "pid": os.getpid()}
    session_file().write_text(json.dumps(payload), encoding="utf-8")


def clear_session() -> None:
    try:
        session_file().unlink()
    except FileNotFoundError:
        pass
