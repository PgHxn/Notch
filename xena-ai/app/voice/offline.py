"""Suara cadangan offline: suara Windows (SAPI) berbahasa Indonesia, hanya bila terpasang di PC."""
from __future__ import annotations

import asyncio
import os
import subprocess
from collections.abc import Callable
from typing import Any

from .tts import TtsError

_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
MAX_CHARS = 1500

_FIND = (
    "Add-Type -AssemblyName System.Speech; "
    "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
    "($s.GetInstalledVoices() | Where-Object { $_.Enabled -and $_.VoiceInfo.Culture.Name -eq 'id-ID' } "
    "| Select-Object -First 1).VoiceInfo.Name"
)
# Teks dan nama suara dikirim lewat variabel lingkungan, bukan disisipkan ke perintah (aman dari injeksi).
_SPEAK = (
    "Add-Type -AssemblyName System.Speech; "
    "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
    "$s.SelectVoice($env:XENA_SAPI_VOICE); $s.Rate = -1; $s.Speak($env:XENA_SAPI_TEXT)"
)


def _find_voice() -> str | None:
    try:
        out = subprocess.run(  # noqa: S603,S607
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", _FIND],
            capture_output=True, text=True, timeout=15, creationflags=_CREATE_NO_WINDOW,
        )
    except Exception:  # noqa: BLE001
        return None
    name = out.stdout.strip().splitlines()[-1].strip() if out.returncode == 0 and out.stdout.strip() else ""
    return name or None


def _spawn(voice: str, text: str) -> subprocess.Popen:
    env = {**os.environ, "XENA_SAPI_VOICE": voice, "XENA_SAPI_TEXT": text[:MAX_CHARS]}
    return subprocess.Popen(  # noqa: S603,S607
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", _SPEAK],
        env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=_CREATE_NO_WINDOW,
    )


class OfflineVoice:
    def __init__(self, *, find_voice: Callable[[], str | None] = _find_voice, spawn: Callable[[str, str], Any] = _spawn) -> None:
        self._find = find_voice
        self._spawn = spawn
        self._voice: str | None = None
        self._checked = False
        self._proc: Any = None

    async def voice(self) -> str | None:
        """Nama suara Indonesia yang terpasang, atau None. Dicek sekali lalu diingat."""
        if not self._checked:
            self._voice = await asyncio.to_thread(self._find)
            self._checked = True
        return self._voice

    async def speak(self, text: str) -> None:
        voice = await self.voice()
        if voice is None:
            raise TtsError("unavailable", "Suara offline berbahasa Indonesia belum terpasang di Windows.")
        self._proc = await asyncio.to_thread(self._spawn, voice, text)
        try:
            await asyncio.to_thread(self._proc.wait)
        except asyncio.CancelledError:
            self.stop()
            raise

    def stop(self) -> None:
        proc, self._proc = self._proc, None
        if proc is not None and proc.poll() is None:
            try:
                subprocess.run(  # noqa: S603,S607
                    ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=_CREATE_NO_WINDOW, timeout=10,
                )
            except Exception:  # noqa: BLE001
                proc.kill()
