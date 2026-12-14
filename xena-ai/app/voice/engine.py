"""Pemilih mesin pengenal suara: API provider (akurat, audio dikirim ke internet) atau lokal (privat). API gagal = lokal."""
from __future__ import annotations

import json
import os
import time
from collections.abc import Awaitable, Callable
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np

from ..secrets_store import SecretStore, SecretStoreError, provider_key_id
from ..settings_store import SettingsStore
from .api_stt import MIN_BILLED_SECONDS, ApiError, ApiTarget, ApiTranscriber
from .recorder import TARGET_RATE

COOLDOWN_SECONDS = 300  # setelah provider menolak karena batas: jangan dicoba lagi selama ini

_DEFAULT_MODELS = (("api.groq.com", "whisper-large-v3-turbo"), ("api.openai.com", "whisper-1"))


def default_stt_model(base_url: str) -> str:
    """Model transkripsi yang lazim untuk provider yang dikenal; kosong = pengguna harus mengisi."""
    for host, model in _DEFAULT_MODELS:
        if host in base_url:
            return model
    return ""


def resolve_api_target(settings: SettingsStore, secrets: SecretStore) -> ApiTarget:
    """Provider + kunci + model yang dipilih untuk STT API. ApiError("no_config") bila belum lengkap."""
    s = settings.settings
    cfg = settings.get_provider(s.stt_provider_id) if s.stt_provider_id else None
    if cfg is None or cfg.kind != "openai_compat":
        raise ApiError("no_config", "Pilih provider untuk pengenal suara API di tab Suara.")
    try:
        key = secrets.get(provider_key_id(cfg.id))
    except SecretStoreError:
        key = None
    if cfg.needs_key and not key:
        raise ApiError("no_config", f"Kunci {cfg.name} belum diisi. Tambahkan di tab Otak AI.")
    model = s.stt_api_model.strip() or default_stt_model(cfg.base_url)
    if not model:
        raise ApiError("no_config", f"Isi nama model suara untuk {cfg.name} di tab Suara (lihat daftar model dengan tombol Cari model).")
    return ApiTarget(cfg.name, cfg.base_url.rstrip("/") + "/audio/transcriptions", key or "", model)


class UsageStore:
    """Detik audio yang sudah dikirim ke provider API hari ini (menyimpan angka saja, bukan audionya)."""

    def __init__(self, path: Path, today: Callable[[], str] = lambda: date.today().isoformat()) -> None:
        self._path = path
        self._today = today

    def used_seconds(self) -> float:
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return 0.0
        if not isinstance(raw, dict) or raw.get("date") != self._today():
            return 0.0
        seconds = raw.get("seconds")
        return float(seconds) if isinstance(seconds, (int, float)) and not isinstance(seconds, bool) and seconds > 0 else 0.0

    def add(self, seconds: float) -> None:
        payload = {"date": self._today(), "seconds": round(self.used_seconds() + seconds, 2)}
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(payload), encoding="utf-8")
        os.replace(tmp, self._path)


class SpeechEngine:
    """Antarmuka sama dengan Transcriber lokal (state, error, downloaded, ensure_ready, transcribe)."""

    def __init__(
        self,
        local: Any,
        api: ApiTranscriber,
        *,
        get_engine: Callable[[], str],
        usage: UsageStore,
        get_limit_seconds: Callable[[], float],
        notify: Callable[[str], Awaitable[None]],
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.local = local
        self.api = api
        self._get_engine = get_engine
        self._usage = usage
        self._get_limit = get_limit_seconds
        self._notify = notify
        self._clock = clock
        self._cooldown_until = 0.0
        self._told: set[str] = set()  # pemberitahuan yang sudah muncul (agar tidak berulang tiap ucapan)

    # Delegasi ke pengenal suara lokal
    @property
    def state(self) -> str:
        return self.local.state

    @property
    def error(self) -> str | None:
        return self.local.error

    @property
    def downloaded(self) -> bool:
        return self.local.downloaded

    async def ensure_ready(self) -> None:
        await self.local.ensure_ready()

    @property
    def api_status(self) -> dict:
        problem = self.api.problem()
        return {
            "ready": problem is None,
            "provider": self.api.provider_name,
            "problem": problem,
            "used_seconds": int(self._usage.used_seconds()),
            "limit_seconds": int(self._get_limit()),
            "cooldown": self._clock() < self._cooldown_until,
        }

    async def transcribe(self, audio: np.ndarray) -> str:
        if self._get_engine() == "api":
            text = await self._try_api(audio)
            if text is not None:
                return text
        return await self.local.transcribe(audio)

    async def _once(self, tag: str, message: str) -> None:
        if tag not in self._told:
            self._told.add(tag)
            await self._notify(message)

    async def _try_api(self, audio: np.ndarray) -> str | None:
        now = self._clock()
        if now < self._cooldown_until:
            await self._once("cooldown", "Provider suara sedang tidak bisa dipakai (batas atau saldo habis), Xena memakai pengenal suara lokal untuk sementara.")
            return None
        self._told.discard("cooldown")
        billed = max(len(audio) / TARGET_RATE, MIN_BILLED_SECONDS)
        limit = self._get_limit()
        if self._usage.used_seconds() + billed > limit:
            await self._once("daily", f"Batas harian pengenal suara API ({int(limit // 60)} menit) tercapai. Xena memakai pengenal suara lokal sampai besok.")
            return None
        self._told.discard("daily")
        try:
            text = await self.api.transcribe(audio)
        except ApiError as exc:
            if exc.kind == "rate":
                self._cooldown_until = now + COOLDOWN_SECONDS
            await self._notify(f"{exc.message} Memakai pengenal suara lokal.")
            return None
        self._usage.add(billed)
        return text
