"""Voiceprint lewat server: pendaftaran dari Pengaturan, penyaringan tombol bicara, dan hapus permanen."""
import asyncio
import time

import numpy as np
import pytest
from fastapi.testclient import TestClient

import app.main as main_mod
from app.main import create_app
from app.voice.recorder import Recording
from app.voice.speaker_id import VoiceprintStore
from tests.conftest import ollama_ok
from tests.test_main import TOKEN, receive_until
from tests.test_main_voice import FakeRecorder, FakeTranscriber, open_role


def tone(seconds, freq, amp=0.3):
    t = np.arange(int(seconds * 16000)) / 16000
    return (np.sin(2 * np.pi * freq * t) * amp * 32767).astype(np.int16)


class FakeModel:
    state, error, downloaded = "idle", None, False

    def __init__(self, *a, on_status=None, **kw):
        self._on_status = on_status

    async def ensure_ready(self):
        self.state, self.downloaded = "ready", True
        if self._on_status:
            await self._on_status()

    async def embed(self, audio):
        await self.ensure_ready() if self.state != "ready" else None
        v = np.zeros(8, dtype=np.float32)
        v[0 if np.argmax(np.abs(np.fft.rfft(audio[:8000]))) * 2 < 500 else 1] = 1
        return v


@pytest.fixture(autouse=True)
def _fakes(monkeypatch):
    FakeTranscriber.instances, FakeTranscriber.text = [], "halo xena"
    monkeypatch.setattr(main_mod, "Recorder", FakeRecorder)
    monkeypatch.setattr(main_mod, "Transcriber", FakeTranscriber)
    monkeypatch.setattr(main_mod, "SpeakerModel", FakeModel)
    monkeypatch.setattr(main_mod, "list_input_devices", lambda: ["Mic Uji"])


@pytest.fixture
def api(services):
    services.use_voice = True
    return TestClient(create_app(TOKEN, services))


def voice_until(c, pred, limit=40):
    for _ in range(limit):
        m = c.receive_json()
        if m["type"] == "voice" and pred(m["voiceprint"]):
            return m["voiceprint"]
    raise AssertionError("kondisi voiceprint tidak tercapai")


def record(c, freq=200, seconds=2.0):
    c.send_json({"type": "voiceprint", "action": "record_start"})
    voice_until(c, lambda v: v["recording"])
    FakeRecorder.last.rec = Recording(tone(seconds, freq), 16000)
    c.send_json({"type": "voiceprint", "action": "record_stop"})


def enroll(c, n=3):
    for i in range(n):
        record(c)
        voice_until(c, lambda v: v["pending"] == i + 1)
    c.send_json({"type": "voiceprint", "action": "save"})
    return voice_until(c, lambda v: v["enrolled"])


def test_payload_awal(api):
    ws, c = open_role(api, "settings")
    try:
        c.send_json({"type": "voice_get"})
        v = receive_until(c, "voice")["voiceprint"]
        assert v["available"] is True and v["enrolled"] is False and v["enabled"] is False and v["pending"] == 0
        assert (v["min_samples"], v["max_samples"], v["strictness"], v["recording"]) == (3, 5, "normal", False)
    finally:
        ws.__exit__(None, None, None)


def test_daftar_tiga_sampel_lalu_aktif(api, settings, tmp_path):
    ws, c = open_role(api, "settings")
    try:
        v = enroll(c)
        assert v["enabled"] is True and v["pending"] == 0 and v["threshold"] is not None
        assert "hanya menerima suaramu" in v["message"]
        assert settings.settings.voiceprint_enabled is True and VoiceprintStore().exists
    finally:
        ws.__exit__(None, None, None)


def test_tombol_bicara_menerima_suaraku_menolak_suara_lain(api, net):
    ollama_ok(net, reply="Siap.")
    ws, c = open_role(api, "settings")
    wsn, notch = open_role(api, "notch")
    try:
        enroll(c)
        FakeRecorder.last.rec = Recording(tone(2.0, 900), 16000)  # orang lain / TV
        notch.send_json({"type": "ptt_start"})
        receive_until(notch, "state", limit=40)
        notch.send_json({"type": "ptt_stop"})
        notice = receive_until(notch, "notice", limit=40)
        assert "tidak dikenali sebagai suaramu" in notice["text"]
        assert net.calls_to("/api/chat") == []  # tidak sampai ke AI
        FakeRecorder.last.rec = Recording(tone(2.0, 205), 16000)  # suaraku
        notch.send_json({"type": "ptt_start"})
        receive_until(notch, "state", limit=40)
        notch.send_json({"type": "ptt_stop"})
        for _ in range(60):
            m = notch.receive_json()
            if m["type"] == "message" and m["role"] == "user":
                assert m["text"] == "halo xena"
                break
        else:
            raise AssertionError("suaraku tidak diteruskan")
    finally:
        wsn.__exit__(None, None, None)
        ws.__exit__(None, None, None)


def test_dimatikan_berarti_semua_suara_diterima(api, net, settings):
    ollama_ok(net, reply="Siap.")
    ws, c = open_role(api, "settings")
    wsn, notch = open_role(api, "notch")
    try:
        enroll(c)
        c.send_json({"type": "voice_update", "values": {"voiceprint_enabled": False}})
        voice_until(c, lambda v: v["enabled"] is False)
        FakeRecorder.last.rec = Recording(tone(2.0, 900), 16000)
        notch.send_json({"type": "ptt_start"})
        receive_until(notch, "state", limit=40)
        notch.send_json({"type": "ptt_stop"})
        for _ in range(60):
            m = notch.receive_json()
            if m["type"] == "message" and m["role"] == "user":
                break
        else:
            raise AssertionError("pesan tidak diteruskan")
    finally:
        wsn.__exit__(None, None, None)
        ws.__exit__(None, None, None)


def test_sampel_hening_ditolak_dan_batal(api):
    ws, c = open_role(api, "settings")
    try:
        c.send_json({"type": "voiceprint", "action": "record_start"})
        voice_until(c, lambda v: v["recording"])
        FakeRecorder.last.rec = Recording(np.zeros(32000, dtype=np.int16), 16000)
        c.send_json({"type": "voiceprint", "action": "record_stop"})
        v = voice_until(c, lambda v: not v["recording"])
        assert "Tidak ada suara" in v["message"] and v["pending"] == 0
        c.send_json({"type": "voiceprint", "action": "record_start"})
        voice_until(c, lambda v: v["recording"])
        c.send_json({"type": "voiceprint", "action": "record_cancel"})
        assert "dibatalkan" in voice_until(c, lambda v: not v["recording"])["message"]
    finally:
        ws.__exit__(None, None, None)


def test_simpan_kurang_sampel_dan_reset(api):
    ws, c = open_role(api, "settings")
    try:
        record(c)
        voice_until(c, lambda v: v["pending"] == 1)
        c.send_json({"type": "voiceprint", "action": "save"})
        assert "minimal 3" in voice_until(c, lambda v: v["message"] and "minimal" in v["message"])["message"]
        c.send_json({"type": "voiceprint", "action": "reset"})
        assert voice_until(c, lambda v: v["pending"] == 0)["enrolled"] is False
    finally:
        ws.__exit__(None, None, None)


def test_hapus_voiceprint_permanen_dan_menonaktifkan(api, settings):
    ws, c = open_role(api, "settings")
    try:
        enroll(c)
        c.send_json({"type": "voiceprint", "action": "delete"})
        v = voice_until(c, lambda v: not v["enrolled"])
        assert v["enabled"] is False and settings.settings.voiceprint_enabled is False and not VoiceprintStore().exists
    finally:
        ws.__exit__(None, None, None)


@pytest.mark.parametrize("role", ["notch", "ui"])
def test_pendaftaran_hanya_dari_jendela_pengaturan(api, role):
    ws, c = open_role(api, role)
    try:
        c.send_json({"type": "voiceprint", "action": "record_start"})
        c.send_json({"type": "voiceprint", "action": "delete"})
        c.send_json({"type": "ping"})
        receive_until(c, "pong")
        assert FakeRecorder.last is None or not FakeRecorder.last.recording
    finally:
        ws.__exit__(None, None, None)


def test_ptt_tidak_bisa_memotong_rekaman_pendaftaran(api):
    ws, c = open_role(api, "settings")
    wsn, notch = open_role(api, "notch")
    try:
        c.send_json({"type": "voiceprint", "action": "record_start"})
        voice_until(c, lambda v: v["recording"])
        notch.send_json({"type": "ptt_start"})
        notch.send_json({"type": "ptt_stop"})
        notch.send_json({"type": "ping"})
        receive_until(notch, "pong", limit=40)
        assert FakeRecorder.last.recording  # rekaman pendaftaran tetap jalan
    finally:
        wsn.__exit__(None, None, None)
        ws.__exit__(None, None, None)


def test_jendela_ditutup_saat_merekam_membuang_rekaman(api):
    ws, c = open_role(api, "settings")
    c.send_json({"type": "voiceprint", "action": "record_start"})
    voice_until(c, lambda v: v["recording"])
    recorder = FakeRecorder.last
    ws.__exit__(None, None, None)
    ws2, c2 = open_role(api, "settings")
    try:
        for _ in range(100):  # pemutusan koneksi lama diproses di loop lain: tunggu sampai selesai
            c2.send_json({"type": "voice_get"})
            v = receive_until(c2, "voice", limit=40)["voiceprint"]
            if recorder.aborted and not v["recording"]:
                break
            time.sleep(0.02)
        assert recorder.aborted and v["recording"] is False and v["pending"] == 0
    finally:
        ws2.__exit__(None, None, None)
