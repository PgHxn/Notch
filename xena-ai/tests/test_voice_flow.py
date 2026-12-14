import numpy as np
import pytest

from app.voice.flow import MSG_BUSY, MSG_NO_WORDS, MSG_SILENT, MSG_TOO_SHORT, MSG_TRUNCATED, VoiceFlow
from app.voice.recorder import RecorderError, Recording

pytestmark = pytest.mark.anyio


def sine(seconds=1.0, rate=16000, amp=0.3):
    t = np.arange(int(seconds * rate)) / rate
    return (np.sin(2 * np.pi * 300 * t) * amp * 32767).astype(np.int16)


class FakeRecorder:
    def __init__(self, rec=None, fail=None):
        self.rec, self.fail, self.recording, self.aborted = rec or Recording(sine(), 16000), fail, False, False

    def start(self):
        if self.fail:
            raise self.fail
        self.recording = True

    def stop(self):
        self.recording = False
        return self.rec

    def abort(self):
        self.recording, self.aborted = False, True


class FakeTranscriber:
    def __init__(self, text="atur volume ke tiga puluh", error=None, state="ready"):
        self.text, self.error_to_raise, self.state, self.error, self.heard = text, error, state, None, []

    async def transcribe(self, audio):
        self.heard.append(audio)
        if self.error_to_raise:
            raise self.error_to_raise
        return self.text


class Rig:
    def __init__(self, recorder=None, transcriber=None, state="idle"):
        self.state, self.sent, self.notices, self.submitted, self.states = state, [], [], [], []
        self.flow = VoiceFlow(
            recorder or FakeRecorder(),
            transcriber or FakeTranscriber(),
            get_state=lambda: self.state,
            set_state=self._set,
            broadcast=self._broadcast,
            submit=self.submitted.append,
            notify=self._notify,
        )

    async def _set(self, state):
        self.state = state
        self.states.append(state)

    async def _broadcast(self, payload):
        self.sent.append(payload)

    async def _notify(self, text):
        self.notices.append(text)


async def test_alur_sukses():
    r = Rig()
    await r.flow.ptt_start()
    assert r.state == "listening" and r.flow.recorder.recording
    await r.flow.ptt_stop()
    assert r.submitted == ["atur volume ke tiga puluh"] and r.state == "thinking"  # giliran dilanjutkan oleh run_chat
    assert {"type": "message", "role": "user", "text": "atur volume ke tiga puluh", "via": "voice"} in r.sent
    assert {"type": "transcript", "text": "atur volume ke tiga puluh"} in r.sent
    assert {"type": "transcript", "text": "Mengenali suara…"} in r.sent
    assert r.notices == []
    audio = r.flow.transcriber.heard[0]
    assert audio.dtype == np.float32 and len(audio) == 16000


async def test_event_ganda_diabaikan():
    r = Rig()
    await r.flow.ptt_start()
    await r.flow.ptt_start()  # tombol ditahan: event berulang
    assert r.states == ["listening"] and r.notices == []  # bukan "Xena masih sibuk"
    await r.flow.ptt_stop()
    await r.flow.ptt_stop()  # lepas dua kali
    assert len(r.submitted) == 1


async def test_lepas_tanpa_mulai_tidak_melakukan_apa_apa():
    r = Rig()
    await r.flow.ptt_stop()
    assert r.states == [] and r.submitted == [] and r.notices == []


@pytest.mark.parametrize("busy", ["thinking", "awaiting_approval", "listening", "speaking"])
async def test_tidak_merekam_saat_xena_sibuk(busy):
    r = Rig(state=busy)
    await r.flow.ptt_start()
    assert not r.flow.recorder.recording and r.notices == [MSG_BUSY] and r.states == []


async def test_mikrofon_bermasalah_memberi_pesan_dan_tetap_idle():
    r = Rig(recorder=FakeRecorder(fail=RecorderError("Xena tidak menemukan mikrofon.")))
    await r.flow.ptt_start()
    assert r.notices == ["Xena tidak menemukan mikrofon."] and r.states == [] and r.state == "idle"


async def test_terlalu_singkat():
    r = Rig(recorder=FakeRecorder(Recording(sine(0.1), 16000)))
    await r.flow.ptt_start()
    await r.flow.ptt_stop()
    assert r.notices == [MSG_TOO_SHORT] and r.state == "idle" and r.submitted == [] and r.flow.transcriber.heard == []


async def test_hening_tidak_dikirim_ke_pengenal_suara():
    r = Rig(recorder=FakeRecorder(Recording(np.zeros(16000, dtype=np.int16), 16000)))
    await r.flow.ptt_start()
    await r.flow.ptt_stop()
    assert r.notices == [MSG_SILENT] and r.state == "idle" and r.flow.transcriber.heard == []
    assert {"type": "transcript", "text": ""} in r.sent  # HUD dibersihkan


async def test_tidak_ada_kata_yang_dikenali():
    r = Rig(transcriber=FakeTranscriber(text=""))
    await r.flow.ptt_start()
    await r.flow.ptt_stop()
    assert r.notices == [MSG_NO_WORDS] and r.state == "idle" and r.submitted == []


async def test_galat_pengenalan_memakai_pesan_transcriber_atau_umum():
    t = FakeTranscriber(error=RuntimeError("rusak"))
    t.error = "Model suara belum terunduh dan Xena tidak bisa terhubung ke internet untuk mengunduhnya."
    r = Rig(transcriber=t)
    await r.flow.ptt_start()
    await r.flow.ptt_stop()
    assert r.notices == [t.error] and r.state == "idle" and r.submitted == []
    r2 = Rig(transcriber=FakeTranscriber(error=RuntimeError("rusak sekali")))
    await r2.flow.ptt_start()
    await r2.flow.ptt_stop()
    assert "gagal mengenali suara" in r2.notices[0]


async def test_rekaman_terpotong_diberitahukan_tapi_tetap_diproses():
    r = Rig(recorder=FakeRecorder(Recording(sine(1), 16000, truncated=True)))
    await r.flow.ptt_start()
    await r.flow.ptt_stop()
    assert MSG_TRUNCATED in r.notices and r.submitted


async def test_resample_dari_laju_perangkat():
    r = Rig(recorder=FakeRecorder(Recording(sine(1, 48000), 48000)))
    await r.flow.ptt_start()
    await r.flow.ptt_stop()
    assert abs(len(r.flow.transcriber.heard[0]) - 16000) < 400


async def test_cancel_membuang_rekaman():
    r = Rig()
    await r.flow.ptt_start()
    await r.flow.cancel()
    assert r.flow.recorder.aborted and r.state == "idle" and r.submitted == []
    await r.flow.cancel()  # tanpa rekaman: tidak ada efek
    assert r.states == ["listening", "idle"]


# ── Voiceprint di alur tombol bicara ────────────────────────
class Verdictish:
    def __init__(self, ok, message=""):
        self.ok, self.message = ok, message


def with_verify(rig, verdict, seen=None):
    async def verify(audio):
        if seen is not None:
            seen.append(len(audio))
        return verdict

    rig.flow._verify = verify
    return rig


async def test_suara_orang_lain_berhenti_sebelum_stt_dan_ai():
    seen = []
    r = with_verify(Rig(), Verdictish(False, "Suara ini tidak dikenali sebagai suaramu, jadi diabaikan."), seen)
    await r.flow.ptt_start()
    await r.flow.ptt_stop()
    assert seen == [16000] and r.flow.transcriber.heard == [] and r.submitted == []
    assert r.notices == ["Suara ini tidak dikenali sebagai suaramu, jadi diabaikan."] and r.state == "idle"


async def test_suara_pemilik_diteruskan():
    r = with_verify(Rig(), Verdictish(True))
    await r.flow.ptt_start()
    await r.flow.ptt_stop()
    assert r.submitted == ["atur volume ke tiga puluh"]


async def test_ptt_tidak_menghentikan_rekaman_pendaftaran_voiceprint():
    r = Rig()
    r.flow.recorder.recording = True  # pendaftaran voiceprint sedang merekam (bukan tombol bicara)
    await r.flow.ptt_stop()
    await r.flow.cancel()
    assert r.flow.recorder.recording and r.flow.transcriber.heard == [] and r.submitted == [] and not r.flow.recorder.aborted
