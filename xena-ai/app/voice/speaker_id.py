"""Voiceprint: mengenali apakah rekaman itu suaramu (verifikasi pembicara), berjalan lokal.

Yang disimpan hanya "sidik suara" (vektor angka) di voiceprint.npy, bukan rekaman. Tidak dikirim ke mana pun.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import numpy as np

from .. import extras
from .. import config

log = logging.getLogger("xena.speaker")

RATE = 16000
MODEL_NAME = "wespeaker_en_voxceleb_resnet34_LM.onnx"
MODEL_URL = f"https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/{MODEL_NAME}"
MODEL_SHA256 = "ce2c5db3fb2c438f1d58de35577c951bc27ea0d41ef74968de4a480a1a59e39b"
MODEL_BYTES = 26_530_589

MIN_SAMPLES, MAX_SAMPLES = 3, 5
MIN_ENROLL_SPEECH = 1.5  # detik ucapan (bukan hening) untuk satu sampel pendaftaran
MIN_VERIFY_SPEECH = 0.8  # di bawah ini hasil verifikasi tidak bisa diandalkan
CONSISTENT = 0.35  # sampel pendaftaran baru harus semirip ini dengan yang sudah ada
STRICTNESS = {"longgar": -0.07, "normal": 0.0, "ketat": 0.07}


class SpeakerError(Exception):
    """Pesan siap tampil ke pengguna."""


def speech_only(audio: np.ndarray, rate: int = RATE) -> np.ndarray:
    """Buang bagian hening (energi rendah) dari rekaman; sisakan potongan yang berisi suara."""
    frame = int(rate * 0.03)
    if len(audio) < frame:
        return audio[:0]
    usable = audio[: len(audio) // frame * frame].reshape(-1, frame)
    energy = np.sqrt((usable.astype(np.float64) ** 2).mean(axis=1))
    peak = float(energy.max())
    if peak < 0.005:
        return audio[:0]
    keep = energy > max(0.008, peak * 0.08)
    # pertahankan sedikit jeda di sekitar suara agar konsonan lemah tidak terpotong
    keep = keep | np.roll(keep, 1) | np.roll(keep, -1)
    return usable[keep].reshape(-1)


def speech_seconds(audio: np.ndarray, rate: int = RATE) -> float:
    return len(speech_only(audio, rate)) / rate


def normalize(v: np.ndarray) -> np.ndarray:
    n = float(np.linalg.norm(v))
    return (v / n).astype(np.float32) if n > 0 else v.astype(np.float32)


def similarity(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.dot(normalize(a), normalize(b)))


def suggest_threshold(samples: list[np.ndarray]) -> float:
    """Ambang dari kemiripan antar sampel pendaftaran: longgar bila suaramu bervariasi, ketat bila konsisten."""
    pairs = [similarity(a, b) for i, a in enumerate(samples) for b in samples[i + 1 :]]
    lowest = min(pairs) if pairs else 0.6
    return round(min(0.55, max(0.35, lowest - 0.2)), 3)


def effective_threshold(base: float, strictness: str) -> float:
    return round(min(0.75, max(0.2, base + STRICTNESS.get(strictness, 0.0))), 3)


# ── Model ───────────────────────────────────────────────────
def model_path(root: Path | None = None) -> Path:
    return (root or config.data_dir() / "models") / "speaker" / MODEL_NAME


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _default_extractor(path: Path) -> Any:
    extras.ensure("voiceprint")
    import sherpa_onnx

    cfg = sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=str(path), num_threads=1, provider="cpu")
    return sherpa_onnx.SpeakerEmbeddingExtractor(cfg)


class SpeakerModel:
    """state: idle | downloading | loading | ready | error"""

    def __init__(
        self,
        client: httpx.AsyncClient,
        *,
        root: Path | None = None,
        url: str = MODEL_URL,
        sha256: str = MODEL_SHA256,
        loader: Callable[[Path], Any] = _default_extractor,
        on_status: Callable[[], Awaitable[None]] | None = None,
    ) -> None:
        self._client = client
        self._root, self._url, self._sha = root, url, sha256
        self._loader, self._on_status = loader, on_status
        self._extractor: Any = None
        self._lock = asyncio.Lock()
        self.state = "idle"
        self.error: str | None = None

    @property
    def path(self) -> Path:
        return model_path(self._root)

    @property
    def downloaded(self) -> bool:
        return self.path.is_file()

    async def _set(self, state: str, error: str | None = None) -> None:
        self.state, self.error = state, error
        if self._on_status is not None:
            await self._on_status()

    async def _download(self) -> None:
        target = self.path
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(".part")
        try:
            async with self._client.stream("GET", self._url, follow_redirects=True, timeout=httpx.Timeout(60.0, connect=10.0)) as r:
                if r.status_code >= 400:
                    raise SpeakerError(f"Model voiceprint tidak bisa diunduh (kode {r.status_code}).")
                with tmp.open("wb") as f:
                    async for chunk in r.aiter_bytes(1 << 16):
                        f.write(chunk)
            if await asyncio.to_thread(_sha256, tmp) != self._sha:
                raise SpeakerError("Berkas model voiceprint yang diunduh tidak cocok dengan sidik jari aslinya, jadi tidak dipakai.")
            os.replace(tmp, target)
        except httpx.HTTPError:
            raise SpeakerError("Xena tidak bisa mengunduh model voiceprint. Periksa koneksi internet.") from None
        finally:
            if tmp.exists():
                tmp.unlink()

    async def ensure_ready(self) -> None:
        async with self._lock:
            if self._extractor is not None:
                return
            try:
                if not self.downloaded:
                    await self._set("downloading")
                    await self._download()
                await self._set("loading")
                self._extractor = await asyncio.to_thread(self._loader, self.path)
            except SpeakerError as exc:
                await self._set("error", str(exc))
                raise
            except extras.ExtraError as exc:
                await self._set("error", str(exc))
                raise SpeakerError(str(exc)) from None
            except Exception as exc:  # noqa: BLE001
                log.exception("Gagal memuat model voiceprint")
                await self._set("error", f"Model voiceprint gagal dimuat ({str(exc)[:80]}).")
                raise SpeakerError(self.error) from None
            await self._set("ready")

    def _compute(self, audio: np.ndarray) -> np.ndarray:
        stream = self._extractor.create_stream()
        stream.accept_waveform(RATE, audio)
        stream.input_finished()
        if not self._extractor.is_ready(stream):
            raise SpeakerError("Rekaman terlalu pendek untuk dikenali.")
        return normalize(np.asarray(self._extractor.compute(stream), dtype=np.float32))

    async def embed(self, audio: np.ndarray) -> np.ndarray:
        await self.ensure_ready()
        return await asyncio.to_thread(self._compute, audio.astype(np.float32))


# ── Penyimpanan sidik suara ─────────────────────────────────
class VoiceprintStore:
    def __init__(self, folder: Path | None = None) -> None:
        folder = folder or config.data_dir()
        self._npy, self._meta = folder / "voiceprint.npy", folder / "voiceprint.json"

    @property
    def exists(self) -> bool:
        return self.load() is not None

    def load(self) -> tuple[np.ndarray, float] | None:
        """(vektor rata-rata, ambang dasar) atau None bila belum ada / rusak."""
        try:
            samples = np.load(self._npy, allow_pickle=False)
            meta = json.loads(self._meta.read_text(encoding="utf-8"))
            if samples.ndim != 2 or len(samples) < 1 or meta.get("model") != MODEL_NAME:
                return None
            threshold = float(meta["threshold"])
        except (OSError, ValueError, KeyError, TypeError):
            return None
        return normalize(samples.mean(axis=0)), threshold

    def save(self, samples: list[np.ndarray]) -> float:
        self._npy.parent.mkdir(parents=True, exist_ok=True)
        threshold = suggest_threshold(samples)
        with open(self._npy, "wb") as f:
            np.save(f, np.stack(samples).astype(np.float32), allow_pickle=False)
        self._meta.write_text(json.dumps({"model": MODEL_NAME, "threshold": threshold, "samples": len(samples), "created": int(time.time())}), encoding="utf-8")
        return threshold

    def delete(self) -> None:
        """Timpa isinya dengan nol lalu hapus: data biometrik tidak disisakan."""
        for path in (self._npy, self._meta):
            if path.is_file():
                try:
                    path.write_bytes(b"\x00" * path.stat().st_size)
                finally:
                    path.unlink()


# ── Verifikasi dan pendaftaran ──────────────────────────────
@dataclass(frozen=True)
class Verdict:
    ok: bool
    score: float | None
    message: str = ""


MSG_NOT_YOU = "Suara ini tidak dikenali sebagai suaramu, jadi diabaikan."
MSG_TOO_SHORT_TO_VERIFY = "Ucapanmu terlalu pendek untuk mengenali suaramu. Ucapkan satu kalimat."


class Voiceprint:
    def __init__(self, model: SpeakerModel, store: VoiceprintStore, *, get_strictness: Callable[[], str] = lambda: "normal") -> None:
        self.model, self.store = model, store
        self._get_strictness = get_strictness
        self.pending: list[np.ndarray] = []
        self.last_score: float | None = None
        self.last_ok: bool | None = None

    @property
    def threshold(self) -> float | None:
        saved = self.store.load()
        return effective_threshold(saved[1], self._get_strictness()) if saved else None

    async def verify(self, audio: np.ndarray) -> Verdict:
        """Apakah rekaman ini suara pemilik? Gagal memeriksa = ditolak (filter keamanan tidak boleh dilewati)."""
        saved = self.store.load()
        if saved is None:
            return Verdict(True, None)
        voiced = speech_only(audio)
        if len(voiced) / RATE < MIN_VERIFY_SPEECH:
            return Verdict(False, None, MSG_TOO_SHORT_TO_VERIFY)
        try:
            embedding = await self.model.embed(voiced)
        except SpeakerError as exc:
            return Verdict(False, None, f"Voiceprint tidak bisa diperiksa: {exc} Matikan \"Hanya suaraku\" di tab Suara bila perlu.")
        score = round(similarity(embedding, saved[0]), 3)
        ok = score >= effective_threshold(saved[1], self._get_strictness())
        self.last_score, self.last_ok = score, ok
        return Verdict(ok, score, "" if ok else MSG_NOT_YOU)

    async def add_sample(self, audio: np.ndarray) -> str:
        """Tambah satu sampel pendaftaran. Mengembalikan pesan; SpeakerError bila sampel ditolak."""
        if len(self.pending) >= MAX_SAMPLES:
            raise SpeakerError(f"Sudah {MAX_SAMPLES} sampel. Klik Simpan.")
        voiced = speech_only(audio)
        if len(voiced) / RATE < MIN_ENROLL_SPEECH:
            raise SpeakerError("Sampel terlalu pendek. Baca seluruh kalimatnya dengan suara biasa.")
        embedding = await self.model.embed(voiced)
        if self.pending and similarity(embedding, normalize(np.mean(self.pending, axis=0))) < CONSISTENT:
            raise SpeakerError("Sampel ini terdengar berbeda dari yang sebelumnya (suara lain atau bising?). Ulangi.")
        self.pending.append(embedding)
        return f"Sampel {len(self.pending)} tersimpan sementara."

    def save(self) -> float:
        if len(self.pending) < MIN_SAMPLES:
            raise SpeakerError(f"Rekam minimal {MIN_SAMPLES} sampel dulu.")
        threshold = self.store.save(self.pending)
        self.pending = []
        self.last_score = self.last_ok = None
        return threshold

    def reset(self) -> None:
        self.pending = []

    def delete(self) -> None:
        self.pending = []
        self.last_score = self.last_ok = None
        self.store.delete()
