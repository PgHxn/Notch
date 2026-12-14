"""Alur Push-to-Talk: tahan = rekam, lepas = kenali suara lalu kirim sebagai pesan."""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import Any

from .recorder import Recorder, RecorderError, to_whisper_audio
from .stt import Transcriber

log = logging.getLogger("xena.voice")

MSG_TOO_SHORT = "Tahan tombol bicara selama kamu berbicara, lepas kalau sudah selesai."
MSG_SILENT = (
    "Xena tidak mendengar suara. Periksa mikrofon, dan pastikan Windows mengizinkan aplikasi desktop memakai mikrofon "
    "(Pengaturan › Privasi › Mikrofon)."
)
MSG_NO_WORDS = "Xena tidak menangkap kata-kata. Coba ucapkan lagi lebih dekat ke mikrofon."
MSG_BUSY = "Xena masih sibuk. Coba lagi sebentar."
MSG_TRUNCATED = "Rekaman dipotong di 30 detik."


class VoiceFlow:
    def __init__(
        self,
        recorder: Recorder,
        transcriber: Transcriber,
        *,
        get_state: Callable[[], str],
        set_state: Callable[[str], Awaitable[None]],
        broadcast: Callable[[dict], Awaitable[None]],
        submit: Callable[[str], None],  # menerima teks yang dikenali dari suara
        notify: Callable[[str], Awaitable[None]],
        stop_speech: Callable[[], Awaitable[bool]] | None = None,
        verify: Callable[..., Awaitable[Any]] | None = None,  # voiceprint: (audio16k) -> Verdict
    ) -> None:
        self.recorder = recorder
        self.transcriber = transcriber
        self._get_state = get_state
        self._set_state = set_state
        self._broadcast = broadcast
        self._submit = submit
        self._notify = notify
        self._stop_speech = stop_speech
        self._verify = verify
        self._holding = False  # rekaman ini milik tombol bicara (bukan pendaftaran voiceprint)

    async def ptt_start(self) -> None:
        if self.recorder.recording:
            return  # event ganda dari tombol yang ditahan
        if self._get_state() == "speaking" and self._stop_speech is not None:
            await self._stop_speech()  # tombol bicara ditekan saat Xena bicara = hentikan bacaan
            return
        if self._get_state() != "idle":
            await self._notify(MSG_BUSY)
            return
        try:
            self.recorder.start()
        except RecorderError as exc:
            await self._notify(str(exc))
            return
        self._holding = True
        await self._set_state("listening")

    async def ptt_stop(self) -> None:
        if not self._holding or not self.recorder.recording:
            return
        self._holding = False
        rec = await asyncio.to_thread(self.recorder.stop)
        if rec.too_short:
            await self._finish(MSG_TOO_SHORT)
            return
        if rec.silent:
            await self._finish(MSG_SILENT)
            return
        if rec.truncated:
            await self._notify(MSG_TRUNCATED)
        await self._set_state("thinking")
        await self._broadcast({"type": "transcript", "text": "Mengenali suara…"})
        try:
            audio = await asyncio.to_thread(to_whisper_audio, rec)
            if self._verify is not None:
                verdict = await self._verify(audio)  # suara orang lain/TV berhenti di sini, tidak sampai ke STT atau AI
                if not verdict.ok:
                    await self._finish(verdict.message)
                    return
            text = await self.transcriber.transcribe(audio)
        except Exception as exc:  # noqa: BLE001
            log.exception("Pengenalan suara gagal")
            await self._finish(self.transcriber.error or f"Xena gagal mengenali suara ({str(exc)[:60]}).")
            return
        if not text:
            await self._finish(MSG_NO_WORDS)
            return
        await self._broadcast({"type": "message", "role": "user", "text": text, "via": "voice"})
        await self._broadcast({"type": "transcript", "text": text})
        self._submit(text)

    async def cancel(self) -> None:
        """Notch terputus atau server berhenti: buang rekaman yang sedang berjalan."""
        if self._holding and self.recorder.recording:
            self._holding = False
            await asyncio.to_thread(self.recorder.abort)
            await self._set_state("idle")

    async def _finish(self, notice: str) -> None:
        await self._set_state("idle")
        await self._broadcast({"type": "transcript", "text": ""})
        await self._notify(notice)
