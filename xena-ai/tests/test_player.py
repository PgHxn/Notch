import threading
import time

import numpy as np
import pytest

from app.voice.player import Player, PlayerError

pytestmark = pytest.mark.anyio


class Halt(Exception):
    pass


class FakeStream:
    """Meniru sounddevice: memanggil callback berulang dari thread lain sampai callback memberi Halt."""

    def __init__(self, rate, callback, finished, block=100, interval=0.001, fail_start=None):
        self.callback, self.finished, self.block, self.interval, self.fail_start = callback, finished, block, interval, fail_start
        self.out: list[np.ndarray] = []
        self.started = self.stopped = self.closed = False
        self.thread = None

    def start(self):
        if self.fail_start:
            raise self.fail_start
        self.started = True
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()

    def _loop(self):
        while True:
            buf = np.zeros((self.block, 1), dtype=np.float32)
            try:
                self.callback(buf, self.block, None, None)
            except Halt:
                self.out.append(buf[:, 0].copy())
                self.finished()
                return
            self.out.append(buf[:, 0].copy())
            time.sleep(self.interval)

    def stop(self):
        self.stopped = True

    def close(self):
        self.closed = True


def make(**kw):
    streams = []

    def opener(rate, callback, finished):
        s = FakeStream(rate, callback, finished, **kw)
        streams.append(s)
        return s

    return Player(open_stream=opener, stop_exception=lambda: Halt), streams


async def test_memutar_sampai_habis():
    p, streams = make()
    audio = np.linspace(-0.5, 0.5, 1050, dtype=np.float32)
    assert await p.play(audio, 24000) is True
    played = np.concatenate(streams[0].out)
    assert np.allclose(played[:1050], audio) and np.all(played[1050:] == 0)  # sisa blok diisi hening
    assert streams[0].started and streams[0].stopped and streams[0].closed and not p.playing


async def test_stop_menghentikan_di_tengah_dan_mengembalikan_false():
    import asyncio

    p, streams = make(interval=0.005)
    audio = np.ones(200000, dtype=np.float32)
    task = asyncio.create_task(p.play(audio, 24000))
    await asyncio.sleep(0.05)
    assert p.playing
    p.stop()
    assert await asyncio.wait_for(task, 2) is False
    assert not p.playing and streams[0].closed
    assert sum(len(x) for x in streams[0].out) < len(audio)  # tidak memutar semuanya


async def test_audio_kosong_langsung_selesai():
    p, streams = make()
    assert await p.play(np.zeros(0, dtype=np.float32), 24000) is True and streams == []


async def test_perangkat_keluaran_bermasalah():
    def boom(rate, callback, finished):
        raise OSError("tidak ada speaker")

    with pytest.raises(PlayerError, match="speaker"):
        await Player(open_stream=boom, stop_exception=lambda: Halt).play(np.ones(100, dtype=np.float32), 24000)


async def test_galat_saat_start_stream():
    p, _ = make(fail_start=RuntimeError("gagal"))
    with pytest.raises(PlayerError):
        await p.play(np.ones(100, dtype=np.float32), 24000)
    assert not p.playing


async def test_bisa_dipakai_berulang_dan_stop_lama_tidak_mempengaruhi():
    p, _ = make()
    p.stop()  # stop sebelum play: tidak boleh membatalkan pemutaran berikutnya
    assert await p.play(np.ones(500, dtype=np.float32), 24000) is True
    assert await p.play(np.ones(500, dtype=np.float32), 24000) is True


async def test_pemutaran_sungguhan_membuka_perangkat_tanpa_bunyi():
    """Membuka OutputStream nyata dengan keheningan: membuktikan perangkat keluaran bisa dipakai, tanpa suara."""
    pytest.importorskip("sounddevice")
    try:
        ok = await Player().play(np.zeros(2400, dtype=np.float32), 24000)
    except PlayerError:
        pytest.skip("tidak ada perangkat keluaran audio di mesin ini")
    assert ok is True
