import numpy as np
import pytest

from app.voice import recorder as rec_mod
from app.voice.recorder import MAX_SECONDS, MIN_SECONDS, Recorder, RecorderError, Recording, to_whisper_audio


class FakeStream:
    def __init__(self, callback, chunks, fail_start=None):
        self.callback, self.chunks, self.fail_start = callback, chunks, fail_start
        self.started = self.stopped = self.closed = False

    def start(self):
        if self.fail_start:
            raise self.fail_start
        self.started = True
        for chunk in self.chunks:
            self.callback(chunk.reshape(-1, 1), len(chunk), None, None)

    def stop(self):
        self.stopped = True

    def close(self):
        self.closed = True


def sine(seconds, rate, amp=0.3, freq=440.0):
    t = np.arange(int(seconds * rate)) / rate
    return (np.sin(2 * np.pi * freq * t) * amp * 32767).astype(np.int16)


def make(chunks, rate=16000, fail_start=None, device="Mic Uji"):
    seen = {}

    def open_stream(name, callback):
        seen["device"], seen["stream"] = name, FakeStream(callback, chunks, fail_start)
        return seen["stream"], rate

    return Recorder(device_name=lambda: device, open_stream=open_stream), seen


def test_rekam_dan_berhenti():
    r, seen = make([sine(0.5, 16000), sine(0.5, 16000)])
    assert not r.recording
    r.start()
    assert r.recording and seen["device"] == "Mic Uji" and seen["stream"].started
    out = r.stop()
    assert not r.recording and seen["stream"].stopped and seen["stream"].closed
    assert out.sample_rate == 16000 and out.samples.dtype == np.int16
    assert abs(out.seconds - 1.0) < 1e-6 and not out.too_short and not out.silent and not out.truncated
    assert 0.25 < out.peak < 0.35


def test_start_dua_kali_tidak_membuka_aliran_baru():
    r, seen = make([sine(0.2, 16000)])
    r.start()
    first = seen["stream"]
    r.start()
    assert seen["stream"] is first


def test_rekaman_baru_tidak_membawa_sisa_yang_lama():
    r, _ = make([sine(0.5, 16000)])
    r.start(); r.stop()
    r.start()
    assert abs(r.stop().seconds - 0.5) < 1e-6


def test_terlalu_pendek_dan_hening():
    short = Recording(sine(MIN_SECONDS / 2, 16000), 16000)
    assert short.too_short
    quiet = Recording(np.zeros(16000, dtype=np.int16), 16000)
    assert quiet.silent and quiet.peak == 0.0 and not quiet.too_short
    assert Recording(np.zeros(0, dtype=np.int16), 16000).too_short


def test_stop_tanpa_start_aman():
    r, _ = make([])
    out = r.stop()
    assert len(out.samples) == 0 and out.too_short


def test_dipotong_di_batas_maksimum(monkeypatch):
    monkeypatch.setattr(rec_mod, "MAX_SECONDS", 1)
    r, _ = make([sine(0.6, 1000), sine(0.6, 1000), sine(0.6, 1000)], rate=1000)
    r.start()
    out = r.stop()
    assert out.truncated and len(out.samples) == 1200  # potongan ketiga dibuang; tidak membengkak tanpa batas


def test_batas_bawaan_wajar():
    assert MAX_SECONDS == 30 and 0.2 <= MIN_SECONDS <= 1


@pytest.mark.parametrize(
    ("error", "contains"),
    [
        (RuntimeError("Error querying device -1: no default input device"), "tidak menemukan mikrofon"),
        (RuntimeError("Invalid device"), "tidak menemukan mikrofon"),
        (RuntimeError("Access is denied"), "Windows menolak akses mikrofon"),
        (RuntimeError("Permission denied by system"), "Windows menolak akses mikrofon"),
        (RuntimeError("sesuatu yang aneh"), "tidak bisa membuka mikrofon"),
    ],
)
def test_galat_perangkat_dipetakan_ke_pesan_indonesia(error, contains):
    r, _ = make([], fail_start=error)
    with pytest.raises(RecorderError, match=contains):
        r.start()
    assert not r.recording  # gagal start: tidak menggantung dalam keadaan merekam


def test_galat_saat_membuka_aliran():
    def boom(name, cb):
        raise OSError("device unavailable")

    r = Recorder(open_stream=boom)
    with pytest.raises(RecorderError, match="mikrofon"):
        r.start()


def test_abort_membuang_rekaman():
    r, seen = make([sine(0.5, 16000)])
    r.start()
    r.abort()
    assert not r.recording and seen["stream"].closed


def test_ke_audio_whisper_16k_langsung():
    audio = to_whisper_audio(Recording(sine(1, 16000), 16000))
    assert audio.dtype == np.float32 and len(audio) == 16000 and abs(audio).max() <= 1.0


@pytest.mark.parametrize("rate", [44100, 48000])
def test_ke_audio_whisper_resample_dari_laju_perangkat(rate):
    audio = to_whisper_audio(Recording(sine(1, rate), rate))
    assert audio.dtype == np.float32 and abs(len(audio) - 16000) < 400  # 1 detik tetap ±1 detik
    assert 0.85 < abs(audio).max() < 1.0  # volume dinormalkan ke ±0,9 (sinyal asli 0,3)


def test_suara_pelan_dinaikkan_ke_puncak_sekitar_0_9():
    quiet = Recording(sine(1, 16000, amp=0.03), 16000)  # mikrofon laptop yang pelan
    audio = to_whisper_audio(quiet)
    assert 0.85 < abs(audio).max() <= 0.9 + 1e-6
    resampled = to_whisper_audio(Recording(sine(1, 48000, amp=0.03), 48000))
    assert 0.8 < abs(resampled).max() < 1.0


def test_suara_keras_tidak_diubah_dan_derau_tidak_diperkeras():
    loud = Recording(sine(1, 16000, amp=0.95), 16000)
    assert abs(abs(to_whisper_audio(loud)).max() - 0.95) < 0.01
    noise = Recording((np.random.default_rng(1).standard_normal(16000) * 20).astype(np.int16), 16000)  # puncak ±0,003
    assert abs(to_whisper_audio(noise)).max() < 0.01


def test_daftar_perangkat_tidak_pernah_error(monkeypatch):
    assert isinstance(rec_mod.list_input_devices(), list)
    import sounddevice as sd

    monkeypatch.setattr(sd, "query_devices", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("tanpa PortAudio")))
    assert rec_mod.list_input_devices() == []
