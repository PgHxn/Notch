"""Pengenal suara (STT) lokal: faster-whisper. Model diunduh sekali saat pertama dipakai."""
from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import numpy as np

from .. import extras
from .. import config

log = logging.getLogger("xena.stt")

MODELS = ("tiny", "base", "small")
DEFAULT_MODEL = "base"
LANGUAGE = "id"
# Bias ringan agar nama "Xena" dan kata perintah umum dikenali.
INITIAL_PROMPT = "Percakapan dengan asisten bernama Xena: atur volume, buka proyek, cek cuaca."
# Kalimat khayalan Whisper pada rekaman nyaris hening (sisa data latihan dari video).
_HALLUCINATIONS = re.compile(r"(?i)terima kasih (?:telah|sudah) menonton|thanks? for watching|amara\.org|subtitle[sd]? by|sampai jumpa di video")

Status = Callable[[], Awaitable[None]]


def models_dir() -> Path:
    path = config.data_dir() / "models"
    path.mkdir(parents=True, exist_ok=True)
    return path


def is_downloaded(name: str, root: Path | None = None) -> bool:
    base = (root or models_dir()) / f"models--Systran--faster-whisper-{name}" / "snapshots"
    return base.is_dir() and any((snap / "model.bin").is_file() for snap in base.iterdir())


def _default_loader(name: str, root: Path) -> Any:
    extras.ensure("stt")
    from faster_whisper import WhisperModel

    return WhisperModel(name, device="cpu", compute_type="int8", download_root=str(root))


class Transcriber:
    """state: idle | downloading | loading | ready | error"""

    def __init__(
        self,
        name: str = DEFAULT_MODEL,
        *,
        root: Path | None = None,
        loader: Callable[[str, Path], Any] = _default_loader,
        on_status: Status | None = None,
    ) -> None:
        self.name = name if name in MODELS else DEFAULT_MODEL
        self._root = root
        self._loader = loader
        self._on_status = on_status
        self._model: Any = None
        self._lock = asyncio.Lock()
        self.state = "idle"
        self.error: str | None = None

    @property
    def downloaded(self) -> bool:
        return is_downloaded(self.name, self._root)

    async def _set(self, state: str, error: str | None = None) -> None:
        self.state, self.error = state, error
        if self._on_status is not None:
            await self._on_status()

    async def ensure_ready(self) -> None:
        """Muat model (mengunduh bila belum ada). Aman dipanggil berulang dan bersamaan."""
        async with self._lock:
            if self._model is not None:
                return
            await self._set("loading" if self.downloaded else "downloading")
            try:
                self._model = await asyncio.to_thread(self._loader, self.name, self._root or models_dir())
            except Exception as exc:  # noqa: BLE001
                log.exception("Gagal memuat model suara")
                await self._set("error", str(exc) if isinstance(exc, extras.ExtraError) else _friendly(exc))
                raise
            await self._set("ready")

    async def transcribe(self, audio: np.ndarray) -> str:
        await self.ensure_ready()
        return await asyncio.to_thread(self._run, audio)

    def _run(self, audio: np.ndarray) -> str:
        segments, _ = self._model.transcribe(
            audio,
            language=LANGUAGE,
            beam_size=5,
            vad_filter=True,
            condition_on_previous_text=False,
            initial_prompt=INITIAL_PROMPT,
        )
        text = " ".join(s.text.strip() for s in segments).strip()
        return "" if _HALLUCINATIONS.search(text) else text


def _friendly(exc: Exception) -> str:
    text = str(exc).lower()
    if any(k in text for k in ("connect", "network", "resolve", "timeout", "offline", "huggingface")):
        return "Model suara belum terunduh dan Xena tidak bisa terhubung ke internet untuk mengunduhnya."
    if "memory" in text:
        return "RAM tidak cukup untuk memuat model suara."
    return f"Model suara gagal dimuat ({str(exc)[:80]})."
