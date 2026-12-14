"""Perekam mikrofon. Audio hanya ditampung di RAM dan tidak pernah ditulis ke disk."""
from __future__ import annotations

import io
import threading
import wave
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import numpy as np

TARGET_RATE = 16000  # yang diharapkan Whisper
MAX_SECONDS = 30
MIN_SECONDS = 0.4
SILENCE_PEAK = 0.004  # puncak sinyal (0..1) di bawah ini dianggap tidak ada suara
NORMALIZE_TO = 0.9  # puncak target sebelum dikirim ke Whisper

MSG_NO_MIC = "Xena tidak menemukan mikrofon. Pasang mikrofon atau pilih perangkat lain di Pengaturan, tab Suara."


class RecorderError(Exception):
    """Pesan siap tampil ke pengguna."""


@dataclass(frozen=True)
class Recording:
    samples: np.ndarray  # int16 mono
    sample_rate: int
    truncated: bool = False

    @property
    def seconds(self) -> float:
        return len(self.samples) / self.sample_rate if self.sample_rate else 0.0

    @property
    def peak(self) -> float:
        return float(np.abs(self.samples.astype(np.int32)).max() / 32768) if len(self.samples) else 0.0

    @property
    def too_short(self) -> bool:
        return self.seconds < MIN_SECONDS

    @property
    def silent(self) -> bool:
        return self.peak < SILENCE_PEAK


def _normalize(audio: np.ndarray) -> np.ndarray:
    """Mikrofon laptop sering pelan: naikkan puncak suara ke ±0,9 agar Whisper tidak salah dengar.
    Rekaman yang hampir hening dibiarkan supaya derau tidak ikut diperkeras."""
    peak = float(np.abs(audio).max()) if len(audio) else 0.0
    if SILENCE_PEAK * 2 < peak < NORMALIZE_TO:
        audio = audio * (NORMALIZE_TO / peak)
    return audio.astype(np.float32)


def to_whisper_audio(rec: Recording) -> np.ndarray:
    """float32 mono 16 kHz, volume dinormalkan. Resampling lewat PyAV (bawaan faster-whisper), semuanya di RAM."""
    if rec.sample_rate == TARGET_RATE:
        return _normalize(rec.samples.astype(np.float32) / 32768.0)
    from faster_whisper.audio import decode_audio

    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rec.sample_rate)
        w.writeframes(rec.samples.tobytes())
    buf.seek(0)
    return _normalize(decode_audio(buf, sampling_rate=TARGET_RATE))


# ── Perangkat ───────────────────────────────────────────────
def list_input_devices() -> list[str]:
    """Nama mikrofon pada host audio bawaan (tanpa duplikat antar host audio)."""
    try:
        import sounddevice as sd

        host = sd.query_hostapis(sd.default.hostapi)["name"] if sd.default.hostapi >= 0 else None
        names: list[str] = []
        for dev in sd.query_devices():
            if dev["max_input_channels"] <= 0:
                continue
            if host and sd.query_hostapis(dev["hostapi"])["name"] != host:
                continue
            if dev["name"] not in names and "Mapper" not in dev["name"] and "Primary" not in dev["name"]:
                names.append(dev["name"])
        return names
    except Exception:  # noqa: BLE001 - PortAudio tidak tersedia
        return []


def _resolve_device(name: str | None) -> int | None:
    import sounddevice as sd

    if not name:
        return None  # bawaan sistem
    for index, dev in enumerate(sd.query_devices()):
        if dev["max_input_channels"] > 0 and dev["name"] == name:
            return index
    return None  # perangkat dicabut: pakai bawaan sistem


def _open_sd_stream(device_name: str | None, callback: Callable[..., None]):
    import sounddevice as sd

    index = _resolve_device(device_name)
    info = sd.query_devices(index if index is not None else sd.default.device[0], "input")
    rate = int(info["default_samplerate"])
    stream = sd.InputStream(samplerate=rate, channels=1, dtype="int16", device=index, callback=callback)
    return stream, rate


class Recorder:
    def __init__(self, *, device_name: Callable[[], str | None] = lambda: None, open_stream: Callable[..., Any] | None = None) -> None:
        self._device_name = device_name
        self._open = open_stream or _open_sd_stream
        self._lock = threading.Lock()
        self._chunks: list[np.ndarray] = []
        self._frames = 0
        self._rate = TARGET_RATE
        self._stream: Any = None
        self._truncated = False

    @property
    def recording(self) -> bool:
        return self._stream is not None

    def _callback(self, indata, frames, time_info, status) -> None:  # noqa: ARG002 - tanda tangan sounddevice
        with self._lock:
            if self._frames >= MAX_SECONDS * self._rate:
                self._truncated = True
                return
            self._chunks.append(indata[:, 0].copy() if indata.ndim > 1 else indata.copy())
            self._frames += len(indata)

    def start(self) -> None:
        if self._stream is not None:
            return
        self._chunks, self._frames, self._truncated = [], 0, False
        try:
            stream, rate = self._open(self._device_name(), self._callback)
            self._rate = rate
            stream.start()
        except Exception as exc:  # noqa: BLE001 - PortAudioError, ValueError, dst.
            raise RecorderError(_friendly(exc)) from None
        self._stream = stream

    def stop(self) -> Recording:
        stream, self._stream = self._stream, None
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:  # noqa: BLE001
                pass
        with self._lock:
            samples = np.concatenate(self._chunks) if self._chunks else np.zeros(0, dtype=np.int16)
            truncated, self._chunks = self._truncated, []
        return Recording(samples.astype(np.int16), self._rate, truncated)

    def abort(self) -> None:
        self.stop()


def _friendly(exc: Exception) -> str:
    text = str(exc).lower()
    if "no default input" in text or "invalid device" in text or "device unavailable" in text or "no input" in text:
        return MSG_NO_MIC
    if "access" in text or "denied" in text or "permission" in text:
        return "Windows menolak akses mikrofon. Aktifkan di Pengaturan Windows › Privasi › Mikrofon (izinkan aplikasi desktop)."
    return f"Xena tidak bisa membuka mikrofon ({str(exc)[:80]})."
