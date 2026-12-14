"""Pemutar audio ke speaker bawaan Windows. Audio hanya di RAM; bisa dihentikan seketika."""
from __future__ import annotations

import asyncio
import threading
from collections.abc import Callable
from typing import Any

import numpy as np


def _callback_stop() -> type[Exception]:
    import sounddevice as sd

    return sd.CallbackStop


def _open_sd(rate: int, callback: Callable[..., None], finished: Callable[[], None]) -> Any:
    import sounddevice as sd

    return sd.OutputStream(samplerate=rate, channels=1, dtype="float32", callback=callback, finished_callback=finished)


class PlayerError(Exception):
    """Pesan siap tampil ke pengguna."""


class Player:
    def __init__(self, *, open_stream: Callable[..., Any] = _open_sd, stop_exception: Callable[[], type[Exception]] = _callback_stop) -> None:
        self._open = open_stream
        self._stop_exception = stop_exception
        self._stop = threading.Event()
        self._stream: Any = None
        self.playing = False

    async def play(self, audio: np.ndarray, rate: int) -> bool:
        """Putar sampai habis (True) atau sampai `stop()` (False)."""
        samples = np.asarray(audio, dtype=np.float32).reshape(-1)
        if len(samples) == 0:
            return True
        self._stop = stop = threading.Event()
        done = threading.Event()
        position = {"i": 0}
        halt = self._stop_exception()

        def callback(outdata, frames, time_info, status) -> None:  # noqa: ARG001 - tanda tangan sounddevice
            if stop.is_set():
                outdata[:] = 0
                raise halt
            i = position["i"]
            chunk = samples[i : i + frames]
            outdata[: len(chunk), 0] = chunk
            if len(chunk) < frames:
                outdata[len(chunk) :, 0] = 0
                position["i"] = len(samples)
                raise halt
            position["i"] = i + frames

        try:
            stream = self._open(rate, callback, done.set)
            stream.start()
        except Exception as exc:  # noqa: BLE001 - PortAudioError, dst.
            raise PlayerError("Xena tidak bisa memutar suara. Periksa speaker atau perangkat keluaran Windows.") from exc
        self._stream = stream
        self.playing = True
        try:
            await asyncio.to_thread(done.wait)
        finally:
            self.playing = False
            self._stream = None
            try:
                stream.stop()
                stream.close()
            except Exception:  # noqa: BLE001
                pass
        return position["i"] >= len(samples) and not stop.is_set()

    def stop(self) -> None:
        self._stop.set()
