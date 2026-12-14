"""STT lewat API provider (format OpenAI: POST {base_url}/audio/transcriptions), mis. Kenari atau Groq.

Audio dikirim ke internet, hanya dari RAM (tidak ditulis ke disk).
"""
from __future__ import annotations

import io
import wave
from collections.abc import Callable
from dataclasses import dataclass

import httpx
import numpy as np

from .recorder import TARGET_RATE
from .stt import _HALLUCINATIONS, INITIAL_PROMPT, LANGUAGE

ENDPOINT = "/audio/transcriptions"
TIMEOUT = httpx.Timeout(20.0, connect=4.0)
MIN_BILLED_SECONDS = 10  # banyak provider (mis. Groq) menagih minimal 10 detik per permintaan


class ApiError(Exception):
    """kind: no_config | auth | rate | network | server. `message` aman ditampilkan (tanpa kunci)."""

    def __init__(self, kind: str, message: str) -> None:
        super().__init__(message)
        self.kind = kind
        self.message = message


@dataclass(frozen=True)
class ApiTarget:
    name: str  # nama provider untuk pesan ke pengguna
    url: str
    key: str
    model: str


def wav_bytes(audio: np.ndarray) -> bytes:
    """float32 mono 16 kHz -> WAV 16-bit di memori."""
    pcm = (np.clip(audio, -1.0, 1.0) * 32767).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(TARGET_RATE)
        w.writeframes(pcm.tobytes())
    return buf.getvalue()


class ApiTranscriber:
    def __init__(self, client: httpx.AsyncClient, get_target: Callable[[], ApiTarget]) -> None:
        self._client = client
        self._get_target = get_target  # boleh melempar ApiError("no_config", ...)

    def problem(self) -> str | None:
        """Alasan API belum siap dipakai (provider/kunci/model belum diatur), atau None bila siap."""
        try:
            self._get_target()
        except ApiError as exc:
            return exc.message
        return None

    @property
    def provider_name(self) -> str | None:
        try:
            return self._get_target().name
        except ApiError:
            return None

    async def transcribe(self, audio: np.ndarray) -> str:
        target = self._get_target()
        name = target.name
        try:
            response = await self._client.post(
                target.url,
                headers={"Authorization": f"Bearer {target.key}"},
                files={"file": ("suara.wav", wav_bytes(audio), "audio/wav")},
                data={
                    "model": target.model,
                    "language": LANGUAGE,
                    "response_format": "json",
                    "temperature": "0",
                    "prompt": INITIAL_PROMPT,
                },
                timeout=TIMEOUT,
            )
        except httpx.TimeoutException:
            raise ApiError("network", f"{name} terlalu lama merespons.") from None
        except httpx.HTTPError:
            raise ApiError("network", f"Xena tidak bisa menjangkau {name}. Periksa koneksi internet.") from None
        status = response.status_code
        if status in (401, 403):
            raise ApiError("auth", f"Kunci {name} ditolak. Periksa kunci di tab Otak AI.")
        if status == 402:
            raise ApiError("rate", f"Saldo {name} tidak cukup untuk model suara ini. Isi saldo, atau pakai pengenal suara lokal.")
        if status == 429:
            raise ApiError("rate", f"Batas pemakaian {name} tercapai.")
        if status == 404:
            raise ApiError("server", f"{name} tidak punya model suara '{target.model}' atau alamat transkripsinya. Periksa di tab Suara.")
        if status >= 400:
            raise ApiError("server", f"{name} bermasalah (kode {status}).")
        try:
            text = response.json().get("text")
        except (ValueError, AttributeError):
            text = None
        if not isinstance(text, str):
            raise ApiError("server", f"Balasan {name} tidak dikenali.")
        text = text.strip()
        return "" if _HALLUCINATIONS.search(text) else text
