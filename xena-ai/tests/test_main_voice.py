"""Suara lewat WebSocket: Push-to-Talk dari notch, pengaturan suara, dan penyiapan model."""
import json

import numpy as np
import pytest
from fastapi.testclient import TestClient

import app.main as main_mod
from app.main import create_app
from app.voice.recorder import RecorderError, Recording
from tests.conftest import ollama_ok
from tests.test_main import TOKEN, receive_until


def sine(seconds=1.0):
    t = np.arange(int(seconds * 16000)) / 16000
    return (np.sin(2 * np.pi * 300 * t) * 0.3 * 32767).astype(np.int16)


class FakeRecorder:
    last = None

    def __init__(self, *, device_name=lambda: None, **kw):
        self.device_name, self.recording, self.aborted, self.fail = device_name, False, False, None
        self.rec = Recording(sine(), 16000)
        FakeRecorder.last = self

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
    instances: list = []
    text = "halo xena"

    def __init__(self, name="base", *, on_status=None, **kw):
        self.name, self._on_status, self.state, self.error, self.downloaded = name, on_status, "idle", None, False
        FakeTranscriber.instances.append(self)

    async def ensure_ready(self):
        self.state = "downloading"
        if self._on_status:
            await self._on_status()
        self.state, self.downloaded = "ready", True
        if self._on_status:
            await self._on_status()

    async def transcribe(self, audio):
        await self.ensure_ready() if self.state != "ready" else None
        return FakeTranscriber.text


@pytest.fixture(autouse=True)
def _fakes(monkeypatch):
    FakeTranscriber.instances, FakeTranscriber.text = [], "halo xena"
    monkeypatch.setattr(main_mod, "Recorder", FakeRecorder)
    monkeypatch.setattr(main_mod, "Transcriber", FakeTranscriber)
    monkeypatch.setattr(main_mod, "list_input_devices", lambda: ["Mic Realtek", "Mic USB"])


@pytest.fixture
def api(services):
    services.use_voice = True
    return TestClient(create_app(TOKEN, services))


def open_role(api, role):
    ws = api.websocket_connect("/ws")
    c = ws.__enter__()
    c.send_json({"type": "auth", "token": TOKEN, "role": role})
    assert c.receive_json()["type"] == "ready"
    assert c.receive_json()["type"] == "brain_status"
    return ws, c


def test_voice_get_berisi_pengaturan_dan_perangkat(api):
    ws, c = open_role(api, "settings")
    try:
        c.send_json({"type": "voice_get"})
        v = receive_until(c, "voice")
        assert v["shortcut"] == "Ctrl+Alt+Space" and v["mic"] is None and v["stt_model"] == "base"
        assert v["stt_models"] == ["tiny", "base", "small"] and v["devices"] == ["Mic Realtek", "Mic USB"]
        assert v["enabled"] is True and v["stt"]["state"] == "idle" and v["ptt_error"] is None
    finally:
        ws.__exit__(None, None, None)


def test_ptt_dari_notch_merekam_mengenali_dan_menjawab(api, net):
    ollama_ok(net, reply="Siap, Budi.")
    ws, c = open_role(api, "notch")
    try:
        c.send_json({"type": "ptt_start"})
        assert receive_until(c, "state")["state"] == "listening"
        assert FakeRecorder.last.recording
        c.send_json({"type": "ptt_stop"})
        user = receive_until(c, "message", limit=30)
        assert user["role"] == "user" and user["text"] == "halo xena" and user["via"] == "voice"
        reply = receive_until(c, "message", limit=30)
        assert reply["role"] == "assistant" and reply["text"] == "Siap, Budi."
        assert any("halo xena" in str(x.body) for x in net.calls_to("/api/chat"))  # transkrip sampai ke model
    finally:
        ws.__exit__(None, None, None)


@pytest.mark.parametrize("role", ["ui", "settings"])
def test_ptt_dari_jendela_selain_notch_diabaikan(api, role):
    ws, c = open_role(api, role)
    try:
        c.send_json({"type": "ptt_start"})
        c.send_json({"type": "ping"})
        assert receive_until(c, "pong")
        assert FakeRecorder.last is None or not FakeRecorder.last.recording
    finally:
        ws.__exit__(None, None, None)


def test_mikrofon_bermasalah_disiarkan_sebagai_pemberitahuan(api):
    ws, c = open_role(api, "notch")
    try:
        c.send_json({"type": "voice_get"})
        receive_until(c, "voice")
        FakeRecorder.last.fail = RecorderError("Xena tidak menemukan mikrofon.")
        c.send_json({"type": "ptt_start"})
        assert receive_until(c, "notice")["text"] == "Xena tidak menemukan mikrofon."
    finally:
        ws.__exit__(None, None, None)


def test_notch_terputus_saat_merekam_membuang_rekaman(api):
    ws, c = open_role(api, "notch")
    c.send_json({"type": "ptt_start"})
    receive_until(c, "state")
    recorder = FakeRecorder.last
    ws.__exit__(None, None, None)
    ws2, c2 = open_role(api, "settings")  # beri waktu server memproses pemutusan
    try:
        c2.send_json({"type": "ping"})
        receive_until(c2, "pong")
        assert recorder.aborted
    finally:
        ws2.__exit__(None, None, None)


def test_ubah_tombol_mikrofon_dan_model_disiarkan_dan_disimpan(api, settings):
    ws, c = open_role(api, "settings")
    try:
        c.send_json({"type": "voice_update", "values": {"ptt_shortcut": "Ctrl+Shift+F9", "mic_device": "Mic USB", "stt_model": "small"}})
        v = receive_until(c, "voice")
        assert (v["shortcut"], v["mic"], v["stt_model"]) == ("Ctrl+Shift+F9", "Mic USB", "small")
        s = settings.settings
        assert (s.ptt_shortcut, s.mic_device, s.stt_model) == ("Ctrl+Shift+F9", "Mic USB", "small")
        assert FakeTranscriber.instances[-1].name == "small"  # model baru dipakai tanpa restart
        c.send_json({"type": "voice_update", "values": {"mic_device": None}})
        assert receive_until(c, "voice")["mic"] is None
    finally:
        ws.__exit__(None, None, None)


@pytest.mark.parametrize("values", [{"ptt_shortcut": "Space"}, {"ptt_shortcut": "Ctrl+"}, {"ptt_shortcut": 5}, {"stt_model": "raksasa"}])
def test_pengaturan_suara_tidak_valid_ditolak(api, settings, values):
    ws, c = open_role(api, "settings")
    try:
        c.send_json({"type": "voice_update", "values": values})
        err = receive_until(c, "error")
        assert err["context"] == "voice_update" and err["message"]
        assert settings.settings.ptt_shortcut == "Ctrl+Alt+Space" and settings.settings.stt_model == "base"
    finally:
        ws.__exit__(None, None, None)


def test_kunci_asing_di_voice_update_diabaikan(api, settings):
    ws, c = open_role(api, "settings")
    try:
        c.send_json({"type": "voice_update", "values": {"onboarding_dismissed": True, "ptt_shortcut": "Alt+F2"}})
        assert receive_until(c, "voice")["shortcut"] == "Alt+F2"
        assert settings.settings.onboarding_dismissed is False  # voice_update hanya untuk pengaturan suara
    finally:
        ws.__exit__(None, None, None)


def test_galat_pemasangan_tombol_dari_notch_disiarkan_lalu_dihapus_saat_diganti(api):
    ws, c = open_role(api, "notch")
    ws2, c2 = open_role(api, "settings")
    try:
        # Klien uji Starlette punya event loop sendiri-sendiri: baca dari pengirim lebih dulu, lalu jendela lain.
        c.send_json({"type": "ptt_status", "ok": False, "error": "Kombinasi itu tidak bisa dipakai."})
        assert receive_until(c, "voice")["ptt_error"] == "Kombinasi itu tidak bisa dipakai."
        assert receive_until(c2, "voice")["ptt_error"] == "Kombinasi itu tidak bisa dipakai."
        c.send_json({"type": "voice_update", "values": {"ptt_shortcut": "Alt+F3"}})
        assert receive_until(c, "voice")["ptt_error"] is None
        assert receive_until(c2, "voice")["ptt_error"] is None
    finally:
        ws2.__exit__(None, None, None)
        ws.__exit__(None, None, None)


def test_ptt_status_hanya_dipercaya_dari_notch(api):
    ws, c = open_role(api, "settings")
    try:
        c.send_json({"type": "ptt_status", "ok": False, "error": "palsu"})
        c.send_json({"type": "voice_get"})
        assert receive_until(c, "voice")["ptt_error"] is None
    finally:
        ws.__exit__(None, None, None)


def test_siapkan_model_mengabarkan_kemajuan(api):
    ws, c = open_role(api, "settings")
    try:
        c.send_json({"type": "voice_prepare"})
        states = []
        while "ready" not in states:
            v = receive_until(c, "voice")
            states.append(v["stt"]["state"])
        assert states[0] == "downloading" and states[-1] == "ready"
        c.send_json({"type": "voice_get"})
        assert receive_until(c, "voice")["stt"]["downloaded"] is True
    finally:
        ws.__exit__(None, None, None)


def test_tanpa_suara_aktif_fitur_nonaktif(services):
    services.use_voice = False
    ws, c = open_role(TestClient(create_app(TOKEN, services)), "notch")
    try:
        c.send_json({"type": "ptt_start"})
        c.send_json({"type": "voice_get"})
        v = receive_until(c, "voice")
        assert v["enabled"] is False and v["stt"]["state"] == "idle"
    finally:
        ws.__exit__(None, None, None)


@pytest.mark.parametrize("role", ["ui", "settings"])
def test_ptt_stop_dari_jendela_selain_notch_tidak_menghentikan_rekaman(api, role):
    ws, c = open_role(api, "notch")
    ws2, c2 = open_role(api, role)
    try:
        c.send_json({"type": "ptt_start"})
        receive_until(c, "state")
        assert FakeRecorder.last.recording
        c2.send_json({"type": "ptt_stop"})
        c2.send_json({"type": "ping"})
        assert receive_until(c2, "pong")
        assert FakeRecorder.last.recording  # hanya notch yang boleh melepas tombol bicara
    finally:
        ws2.__exit__(None, None, None)
        ws.__exit__(None, None, None)


# ── Mesin API (provider kompatibel OpenAI, mis. Kenari) ─────
def add_api(settings, secrets, name="Kenari", base_url="https://kenari.id/v1", key="kunci_kenari_uji_rahasia", model="stt-id-1"):
    from app.secrets_store import provider_key_id
    from app.settings_store import provider_from_input

    cfg = provider_from_input(
        {"kind": "openai_compat", "name": name, "base_url": base_url, "model": "llm", "needs_key": True}, {p.id for p in settings.settings.providers}
    )
    settings.upsert_provider(cfg)
    secrets.set(provider_key_id(cfg.id), key)
    settings.update({"stt_provider_id": cfg.id, "stt_api_model": model})
    return cfg, key


def test_payload_suara_memuat_mesin_dan_status_api(api, settings, secrets):
    ws, c = open_role(api, "settings")
    try:
        c.send_json({"type": "voice_get"})
        v = receive_until(c, "voice")
        assert v["engine"] == "local" and v["api_daily_minutes"] == 30 and v["api_provider"] is None and v["api_providers"] == []
        assert v["api"]["ready"] is False and "Pilih provider" in v["api"]["problem"] and v["api"]["limit_seconds"] == 1800
        cfg, key = add_api(settings, secrets)
        c.send_json({"type": "voice_get"})
        v2 = receive_until(c, "voice")
        assert v2["api"]["ready"] is True and v2["api"]["provider"] == "Kenari" and v2["api_model"] == "stt-id-1"
        assert v2["api_providers"] == [{"id": cfg.id, "name": "Kenari"}]
        assert key not in json.dumps(v2)  # kunci tidak pernah dikirim ke UI
    finally:
        ws.__exit__(None, None, None)


def test_pilih_mesin_provider_model_dan_batas(api, settings, secrets):
    cfg, _ = add_api(settings, secrets, model="")
    ws, c = open_role(api, "settings")
    try:
        c.send_json({"type": "voice_update", "values": {"stt_engine": "api", "api_daily_minutes": 60, "stt_api_model": "stt-baru"}})
        v = receive_until(c, "voice")
        assert v["engine"] == "api" and v["api_daily_minutes"] == 60 and v["api"]["limit_seconds"] == 3600 and v["api_model"] == "stt-baru"
        for bad in ({"stt_engine": "groq"}, {"api_daily_minutes": 0}, {"stt_provider_id": "tidak-ada"}):
            c.send_json({"type": "voice_update", "values": bad})
            assert receive_until(c, "error")["context"] == "voice_update"
        assert settings.settings.stt_engine == "api" and settings.settings.stt_provider_id == cfg.id
    finally:
        ws.__exit__(None, None, None)


def test_ptt_memakai_api_bila_dipilih(api, net, settings, secrets):
    import httpx

    cfg, key = add_api(settings, secrets)
    settings.update({"stt_engine": "api"})
    bodies = []

    def transcribe(request):
        bodies.append(request.content)
        return httpx.Response(200, json={"text": "halo dari kenari"})

    net.add("POST", "kenari.id/v1/audio/transcriptions", transcribe)
    ollama_ok(net, reply="Siap.")
    ws, c = open_role(api, "notch")
    try:
        c.send_json({"type": "ptt_start"})
        receive_until(c, "state")
        c.send_json({"type": "ptt_stop"})
        user = receive_until(c, "message", limit=30)
        assert user["text"] == "halo dari kenari" and user["via"] == "voice"
        sent = net.calls_to("audio/transcriptions")
        assert len(sent) == 1 and sent[0].headers["authorization"] == f"Bearer {key}" and b"stt-id-1" in bodies[0] and key.encode() not in bodies[0]
        assert key not in json.dumps([m for m in net.calls_to("/api/chat")], default=str)  # kunci tidak bocor ke model
    finally:
        ws.__exit__(None, None, None)


def test_api_ditolak_jatuh_ke_lokal_dengan_pemberitahuan(api, net, settings, secrets):
    import httpx

    add_api(settings, secrets)
    settings.update({"stt_engine": "api"})
    net.add("POST", "audio/transcriptions", lambda r: httpx.Response(429, json={"error": "batas"}))
    ollama_ok(net, reply="Siap.")
    ws, c = open_role(api, "notch")
    try:
        c.send_json({"type": "ptt_start"})
        receive_until(c, "state")
        c.send_json({"type": "ptt_stop"})
        notice = receive_until(c, "notice", limit=30)
        assert "Batas pemakaian Kenari tercapai" in notice["text"] and "lokal" in notice["text"]
        assert receive_until(c, "message", limit=30)["text"] == "halo xena"  # hasil pengenal lokal (palsu)
    finally:
        ws.__exit__(None, None, None)


def test_api_belum_dikonfigurasi_jatuh_ke_lokal_dengan_alasan_jelas(api, net, settings):
    settings.update({"stt_engine": "api"})  # belum ada provider terpilih
    ollama_ok(net, reply="Siap.")
    ws, c = open_role(api, "notch")
    try:
        c.send_json({"type": "ptt_start"})
        receive_until(c, "state")
        c.send_json({"type": "ptt_stop"})
        assert "Pilih provider" in receive_until(c, "notice", limit=30)["text"]
        assert receive_until(c, "message", limit=30)["text"] == "halo xena"
    finally:
        ws.__exit__(None, None, None)


def test_cari_model_menyaring_model_suara(api, net, settings, secrets):
    import httpx

    cfg, _ = add_api(settings, secrets)
    net.add("GET", "kenari.id/v1/models", lambda r: httpx.Response(200, json={"data": [{"id": "gpt-4o"}, {"id": "whisper-large-v3"}, {"id": "stt-id-1"}, {"id": "tts-1"}]}))
    ws, c = open_role(api, "settings")
    try:
        c.send_json({"type": "voice_api_models", "provider_id": cfg.id})
        m = receive_until(c, "voice_models")
        assert m["filtered"] is True and sorted(m["models"]) == ["stt-id-1", "whisper-large-v3"] and m["message"] is None
    finally:
        ws.__exit__(None, None, None)


def test_cari_model_tanpa_hasil_saringan_menampilkan_semua(api, net, settings, secrets):
    import httpx

    cfg, _ = add_api(settings, secrets)
    net.add("GET", "kenari.id/v1/models", lambda r: httpx.Response(200, json={"data": [{"id": "model-a"}, {"id": "model-b"}]}))
    ws, c = open_role(api, "settings")
    try:
        c.send_json({"type": "voice_api_models", "provider_id": cfg.id})
        m = receive_until(c, "voice_models")
        assert m["filtered"] is False and sorted(m["models"]) == ["model-a", "model-b"]
    finally:
        ws.__exit__(None, None, None)


@pytest.mark.parametrize("pid", [None, "tidak-ada", 5])
def test_cari_model_provider_tidak_valid(api, pid):
    ws, c = open_role(api, "settings")
    try:
        c.send_json({"type": "voice_api_models", "provider_id": pid})
        m = receive_until(c, "voice_models")
        assert m["models"] == [] and m["message"] == "Pilih provider dulu."
    finally:
        ws.__exit__(None, None, None)


def test_cari_model_galat_provider_diteruskan(api, net, settings, secrets):
    import httpx

    cfg, key = add_api(settings, secrets)
    net.add("GET", "kenari.id/v1/models", lambda r: httpx.Response(401, json={"error": "x"}))
    ws, c = open_role(api, "settings")
    try:
        c.send_json({"type": "voice_api_models", "provider_id": cfg.id})
        m = receive_until(c, "voice_models")
        assert m["models"] == [] and m["message"] and key not in json.dumps(m)
    finally:
        ws.__exit__(None, None, None)
