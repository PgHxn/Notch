"""Sumber suara balasan: edge-tts (online, bawaan) dan API provider (format OpenAI: POST {base_url}/audio/speech)."""
from __future__ import annotations

import asyncio
import io
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

import httpx
import numpy as np

from ..secrets_store import SecretStore, SecretStoreError, provider_key_id
from ..settings_store import SettingsStore

log = logging.getLogger("xena.tts")

EDGE_VOICES = ("id-ID-GadisNeural", "id-ID-ArdiNeural")
DEFAULT_EDGE_VOICE = EDGE_VOICES[0]
EDGE_RATE = "-6%"  # sedikit lebih pelan: tenang dan elegan
EDGE_PITCH = "-2Hz"
EDGE_TIMEOUT = 25.0  # per potongan kalimat; layanan online kadang lambat
API_TIMEOUT = httpx.Timeout(30.0, connect=4.0)
PLAY_RATE = 24000
_DEFAULT_TTS_MODELS = (("api.openai.com", "tts-1"),)


class TtsError(Exception):
    """kind: network | auth | rate | server | no_config | unavailable. `message` aman ditampilkan."""

    def __init__(self, kind: str, message: str) -> None:
        super().__init__(message)
        self.kind = kind
        self.message = message


def decode_audio_bytes(data: bytes, rate: int = PLAY_RATE) -> tuple[np.ndarray, int]:
    """MP3/WAV/dll. dari RAM -> float32 mono. Dekode lewat PyAV (bawaan faster-whisper)."""
    from faster_whisper.audio import decode_audio

    try:
        return decode_audio(io.BytesIO(data), sampling_rate=rate), rate
    except Exception:  # noqa: BLE001
        raise TtsError("server", "Audio suara dari layanan tidak bisa dibaca.") from None


# ── edge-tts ────────────────────────────────────────────────
async def edge_synthesize(text: str, voice: str, *, communicate: Callable[..., Any] | None = None) -> bytes:
    """MP3 dari edge-tts. Butuh internet."""
    if communicate is None:
        import edge_tts

        communicate = edge_tts.Communicate
    audio = bytearray()

    async def run() -> None:
        async for chunk in communicate(text, voice, rate=EDGE_RATE, pitch=EDGE_PITCH).stream():
            if chunk.get("type") == "audio":
                audio.extend(chunk["data"])

    try:
        await asyncio.wait_for(run(), EDGE_TIMEOUT)
    except asyncio.TimeoutError:
        raise TtsError("network", "Layanan suara online terlalu lama merespons.") from None
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001 - aiohttp, NoAudioReceived, WebSocket, dst.
        log.warning("edge-tts gagal: %s", type(exc).__name__)
        raise TtsError("network", "Layanan suara online tidak bisa dijangkau.") from None
    if not audio:
        raise TtsError("server", "Layanan suara online tidak mengirim suara.")
    return bytes(audio)


# ── API provider ────────────────────────────────────────────
@dataclass(frozen=True)
class TtsTarget:
    name: str
    url: str
    key: str
    model: str
    voice: str


def default_tts_model(base_url: str) -> str:
    for host, model in _DEFAULT_TTS_MODELS:
        if host in base_url:
            return model
    return ""


def resolve_tts_target(settings: SettingsStore, secrets: SecretStore) -> TtsTarget:
    s = settings.settings
    cfg = settings.get_provider(s.tts_provider_id) if s.tts_provider_id else None
    if cfg is None or cfg.kind != "openai_compat":
        raise TtsError("no_config", "Pilih provider untuk suara API di tab Suara.")
    try:
        key = secrets.get(provider_key_id(cfg.id))
    except SecretStoreError:
        key = None
    if cfg.needs_key and not key:
        raise TtsError("no_config", f"Kunci {cfg.name} belum diisi. Tambahkan di tab Otak AI.")
    model = s.tts_api_model.strip() or default_tts_model(cfg.base_url)
    if not model:
        raise TtsError("no_config", f"Isi nama model suara untuk {cfg.name} di tab Suara (lihat daftar dengan tombol Cari model).")
    return TtsTarget(cfg.name, cfg.base_url.rstrip("/") + "/audio/speech", key or "", model, s.tts_api_voice.strip())


async def api_synthesize(client: httpx.AsyncClient, target: TtsTarget, text: str) -> bytes:
    name = target.name
    body: dict[str, Any] = {"model": target.model, "input": text, "response_format": "mp3"}
    if target.voice:
        body["voice"] = target.voice
    try:
        response = await client.post(target.url, headers={"Authorization": f"Bearer {target.key}"}, json=body, timeout=API_TIMEOUT)
    except httpx.TimeoutException:
        raise TtsError("network", f"{name} terlalu lama merespons.") from None
    except httpx.HTTPError:
        raise TtsError("network", f"Xena tidak bisa menjangkau {name}. Periksa koneksi internet.") from None
    status = response.status_code
    if status in (401, 403):
        raise TtsError("auth", f"Kunci {name} ditolak. Periksa kunci di tab Otak AI.")
    if status == 402:
        raise TtsError("rate", f"Saldo {name} tidak cukup untuk model suara ini. Isi saldo, atau pakai suara bawaan.")
    if status == 429:
        raise TtsError("rate", f"Batas pemakaian {name} tercapai.")
    if status == 404:
        raise TtsError("server", f"{name} tidak punya model suara '{target.model}' atau alamat suaranya. Periksa di tab Suara.")
    if status >= 400:
        raise TtsError("server", f"{name} bermasalah (kode {status}).")
    if not response.content:
        raise TtsError("server", f"{name} tidak mengirim suara.")
    return response.content
