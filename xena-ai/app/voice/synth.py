"""Suara balasan Xena: rantai edge-tts / API / offline dengan cadangan otomatis, dan pembicara yang bisa dihentikan."""
from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import numpy as np

from .cache import PhraseCache
from .player import PlayerError
from .spoken import chunk_for_speech
from .tts import TtsError

log = logging.getLogger("xena.speak")

COOLDOWN_SECONDS = 300  # API menolak karena saldo/batas: jangan dicoba lagi selama ini
WARN_EVERY = 600  # pemberitahuan "suara tidak tersedia" paling sering sekali per ini (detik)
# Urutan percobaan per mesin pilihan. Gagal = lanjut ke berikutnya.
CHAINS = {
    "edge": ("edge", "offline"), "api": ("api", "edge", "offline"), "offline": ("offline",),
    "elevenlabs": ("elevenlabs", "edge", "offline"), "cartesia": ("cartesia", "edge", "offline"),
}

Decode = Callable[[bytes], tuple[np.ndarray, int]]


class Synth:
    def __init__(
        self,
        *,
        get_engine: Callable[[], str],
        get_voice: Callable[[], str],
        edge: Callable[[str, str], Awaitable[bytes]],
        api: Callable[[str], Awaitable[bytes]],
        api_problem: Callable[[], str | None],
        decode: Decode,
        player: Any,
        offline: Any,
        usage: Any,
        get_limit_chars: Callable[[], int],
        notify: Callable[[str], Awaitable[None]],
        clock: Callable[[], float] = time.monotonic,
        cache: PhraseCache | None = None,
        vendor: Callable[[str, str], Awaitable[bytes]] | None = None,
        vendor_problem: Callable[[str], str | None] | None = None,
    ) -> None:
        self._vendor, self._vendor_problem = vendor, vendor_problem
        self._get_engine, self._get_voice = get_engine, get_voice
        self._edge, self._api, self._api_problem = edge, api, api_problem
        self._decode, self.player, self.offline = decode, player, offline
        self._usage, self._get_limit, self._notify, self._clock = usage, get_limit_chars, notify, clock
        self._cache = cache
        self._cooldowns: dict[str, float] = {}  # per layanan berbayar: saldo habis di satu tidak menjeda yang lain
        self._last_warn = -WARN_EVERY

    @property
    def api_status(self) -> dict:
        problem = self._api_problem()
        return {
            "ready": problem is None,
            "problem": problem,
            "used_chars": int(self._usage.used_seconds()),
            "limit_chars": int(self._get_limit()),
            "cooldown": self.cooling("api"),
        }

    def cooling(self, name: str) -> bool:
        return self._clock() < self._cooldowns.get(name, 0.0)

    def reset_cooldown(self, name: str) -> None:
        self._cooldowns.pop(name, None)

    @property
    def used_chars(self) -> int:
        return int(self._usage.used_seconds())

    def _problem(self, name: str) -> str | None:
        return self._api_problem() if name == "api" else self._vendor_problem(name)

    async def speak(self, text: str) -> bool:
        """Bacakan `text`. True = sampai terdengar. False = dihentikan atau semua cara gagal."""
        order = CHAINS.get(self._get_engine(), CHAINS["edge"])
        failures: list[str] = []
        for name in order:
            progress = {"spoken": 0}
            try:
                if name == "offline":
                    await self.offline.speak(text)
                    return True
                return await self._speak_chunks(name, text, progress)
            except (TtsError, PlayerError) as exc:
                failures.append(exc.message if isinstance(exc, TtsError) else str(exc))
                log.info("Suara %s gagal: %s", name, failures[-1])
                if progress["spoken"]:
                    # Sudah terdengar sebagian: jangan mengulang dari awal dengan suara lain.
                    await self._warn(f"Suara terputus di tengah. {failures[-1]} Jawabannya tetap tampil di panel.")
                    return False
        if failures:
            detail = failures[0] + (f" Cadangan juga gagal: {failures[-1]}" if len(failures) > 1 else "")
            await self._warn(f"Suara balasan tidak tersedia. {detail} Jawabannya tetap tampil di panel.")
        return False

    async def _warn(self, message: str) -> None:
        now = self._clock()
        if now - self._last_warn >= WARN_EVERY:  # tidak berisik tiap jawaban
            self._last_warn = now
            await self._notify(message)

    async def _speak_chunks(self, name: str, text: str, progress: dict) -> bool:
        """Putar potongan demi potongan; potongan berikutnya sudah disintesis selagi yang ini diputar."""
        chunks = chunk_for_speech(text) or [text]
        if name != "edge":  # layanan berbayar: konfigurasi dan batas harian dulu
            problem = self._problem(name)
            if problem:
                raise TtsError("no_config", problem)
            if self._usage.used_seconds() + len(text) > self._get_limit():
                raise TtsError("rate", "Batas harian karakter suara tercapai.")
        pending = asyncio.create_task(self._synth(name, chunks[0]))
        try:
            for i in range(len(chunks)):
                audio, rate = await pending
                pending = asyncio.create_task(self._synth(name, chunks[i + 1])) if i + 1 < len(chunks) else None
                if not await self.player.play(audio, rate):
                    return False  # dihentikan pengguna
                progress["spoken"] += 1
            return True
        finally:
            if pending is not None and not pending.done():
                pending.cancel()
                await asyncio.gather(pending, return_exceptions=True)

    async def prewarm(self, phrases: list[str]) -> None:
        """Siapkan audio kalimat tetap di latar belakang. Hanya edge-tts (gratis); API tidak pernah dipanggil diam-diam."""
        if self._cache is None or self._get_engine() != "edge":
            return
        for phrase in phrases:
            for chunk in chunk_for_speech(phrase):
                voice = self._get_voice()
                path = self._cache.path("edge", chunk)
                if path is None or self._cache.get(path) is not None:
                    continue
                try:
                    self._cache.put(path, await self._edge(chunk, voice))
                except TtsError:
                    return  # tanpa internet: dicoba lagi saat kalimatnya benar-benar dipakai

    async def _synth(self, name: str, text: str) -> tuple[np.ndarray, int]:
        voice = self._get_voice()
        path = self._cache.path(name, text) if self._cache else None
        if path is not None:
            cached = self._cache.get(path)
            if cached is not None:
                try:
                    return self._decode(cached)
                except TtsError:
                    self._cache.drop(path)  # berkas rusak: buat ulang
        if name == "edge":
            return self._keep(path, await self._edge(text, voice))
        # Berbayar: jeda setelah ditolak, lalu catat karakter yang terpakai
        if self.cooling(name):
            raise TtsError("rate", "Suara berbayar dijeda sementara (batas atau kredit).")
        try:
            data = await (self._api(text) if name == "api" else self._vendor(name, text))
        except TtsError as exc:
            if exc.kind == "rate":
                self._cooldowns[name] = self._clock() + COOLDOWN_SECONDS
            raise
        self._usage.add(len(text))
        return self._keep(path, data)

    def _keep(self, path: Path | None, data: bytes) -> tuple[np.ndarray, int]:
        audio = self._decode(data)  # disimpan hanya kalau bisa didekode
        if path is not None:
            self._cache.put(path, data)
        return audio

    def stop(self) -> None:
        self.player.stop()
        self.offline.stop()


class Speaker:
    """Membacakan balasan di latar belakang dan mengatur status 'speaking'."""

    def __init__(
        self,
        synth: Synth,
        *,
        get_state: Callable[[], str],
        set_state: Callable[[str], Awaitable[None]],
        broadcast: Callable[[dict], Awaitable[None]],
    ) -> None:
        self.synth = synth
        self._get_state, self._set_state, self._broadcast = get_state, set_state, broadcast
        self._task: asyncio.Task | None = None

    @property
    def speaking(self) -> bool:
        return self._task is not None and not self._task.done()

    def speak(self, text: str) -> asyncio.Task | None:
        if not text.strip() or self._get_state() != "idle":
            return None
        self._task = asyncio.create_task(self._run(text))
        return self._task

    async def _run(self, text: str) -> None:
        await self._set_state("speaking")
        await self._broadcast({"type": "transcript", "text": text})
        try:
            await self.synth.speak(text)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            log.exception("Suara balasan gagal tak terduga")
        finally:
            if self._get_state() == "speaking":
                await self._set_state("idle")
                await self._broadcast({"type": "transcript", "text": ""})

    async def stop(self) -> bool:
        """Hentikan bacaan sekarang. True bila memang sedang membaca."""
        task = self._task
        if task is None or task.done():
            return False
        self.synth.stop()
        task.cancel()
        await asyncio.wait({task})
        if self._get_state() == "speaking":
            await self._set_state("idle")
            await self._broadcast({"type": "transcript", "text": ""})
        return True
