"""Komponen besar yang baru dipasang saat dipakai (pengenal suara lokal, voiceprint).

Di versi pasangan, notch menjalankan server dengan XENA_UV (pemasang paket). Di versi pengembangan
semua paket sudah ada, jadi tidak ada yang dipasang.
"""
from __future__ import annotations

import importlib
import importlib.util
import logging
import os
import subprocess
import sys
import threading
from pathlib import Path

log = logging.getLogger("xena.extras")

PACKAGING = Path(__file__).resolve().parent.parent / "packaging"
EXTRAS = {
    "stt": ("faster_whisper", "Pengenal suara lokal"),
    "voiceprint": ("sherpa_onnx", "Voiceprint"),
}
INSTALL_TIMEOUT = 900
_lock = threading.Lock()


class ExtraError(Exception):
    """Pesan siap tampil ke pengguna."""


def installed(name: str) -> bool:
    return importlib.util.find_spec(EXTRAS[name][0]) is not None


def ensure(name: str) -> None:
    """Pasang komponen bila belum ada. Memblokir: panggil dari thread."""
    with _lock:
        if installed(name):
            return
        label = EXTRAS[name][1]
        uv = os.environ.get("XENA_UV")
        if not uv:
            raise ExtraError(f"{label} belum terpasang di laptop ini.")
        command = [uv, "pip", "install", "--python", sys.executable, "-r", str(PACKAGING / f"requirements-{name}.lock")]
        try:
            done = subprocess.run(
                command, capture_output=True, text=True, timeout=INSTALL_TIMEOUT, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
            )
        except (OSError, subprocess.SubprocessError):
            raise ExtraError(f"{label} gagal diunduh. Periksa internet lalu coba lagi.") from None
        if done.returncode != 0:
            log.warning("Pemasangan %s gagal: %s", name, done.stderr[-600:])
            raise ExtraError(f"{label} gagal diunduh. Periksa internet lalu coba lagi.")
        importlib.invalidate_caches()
