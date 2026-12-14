"""Suara balasan lewat server: dibacakan hanya bila masuknya lewat suara, ringkas, bisa dihentikan, dan cadangan."""
import asyncio
import json

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient

import app.main as main_mod
from app.main import create_app
from app.voice.tts import TtsError
from tests.conftest import ollama_ok
from tests.test_main import TOKEN, receive_until
from tests.test_main_voice import FakeRecorder, FakeTranscriber, open_role


class FakePlayer:
    plays: list = []
    slow = False
    cancelled = 0

    def __init__(self):
        self.stopped = 0

    async def play(self, audio, rate):
        FakePlayer.plays.append((len(audio), rate))
        if FakePlayer.slow:
            try:
                await asyncio.sleep(4)  # cukup lama untuk membedakan "dihentikan" dari "selesai sendiri"
            except asyncio.CancelledError:
                FakePlayer.cancelled += 1
                raise
        return True

    def stop(self):
        self.stopped += 1


class FakeOffline:
    _checked, _voice = True, None

    async def voice(self):
        return None

    async def speak(self, text):
        raise TtsError("unavailable", "Suara offline berbahasa Indonesia belum terpasang di Windows.")

    def stop(self):
        pass


class Edge:
    texts: list = []
    error = None


async def fake_edge(text, voice):
    Edge.texts.append((text, voice))
    if Edge.error:
        raise Edge.error
    return b"mp3"


@pytest.fixture(autouse=True)
def _fakes(monkeypatch):
    FakePlayer.plays, FakePlayer.slow, FakePlayer.cancelled, Edge.texts, Edge.error = [], False, 0, [], None
    FakeTranscriber.instances, FakeTranscriber.text = [], "halo xena"
    monkeypatch.setattr(main_mod, "Recorder", FakeRecorder)
    monkeypatch.setattr(main_mod, "Transcriber", FakeTranscriber)
    monkeypatch.setattr(main_mod, "list_input_devices", lambda: ["Mic Uji"])
    monkeypatch.setattr(main_mod, "Player", FakePlayer)
    monkeypatch.setattr(main_mod, "OfflineVoice", FakeOffline)
    monkeypatch.setattr(main_mod, "edge_synthesize", fake_edge)
    monkeypatch.setattr(main_mod, "decode_audio_bytes", lambda data: (np.ones(2400, dtype=np.float32), 24000))


@pytest.fixture
def api(services):
    services.use_voice = True
    return TestClient(create_app(TOKEN, services))


def until(c, pred, limit=80):
    seen = []
    for _ in range(limit):
        m = c.receive_json()
        seen.append(m)
        if pred(m):
            return seen
    raise AssertionError(f"tidak tercapai; frame: {[x['type'] for x in seen][-12:]}")


def speak_via_voice(c, reply_wait=True):
    c.send_json({"type": "ptt_start"})
    receive_until(c, "state")
    c.send_json({"type": "ptt_stop"})


def finished_speaking(m):
    return m["type"] == "state" and m["state"] == "idle"


def spoke(c):
    """Tunggu sampai Xena selesai bicara (speaking lalu idle)."""
    frames = until(c, lambda m: m["type"] == "state" and m["state"] == "speaking")
    until(c, finished_speaking)
    return frames


def settle(c):
    c.send_json({"type": "ping"})
    until(c, lambda m: m["type"] == "pong")


# ── payload dan pengaturan ──────────────────────────────────
def test_payload_suara_memuat_bagian_tts(api):
    ws, c = open_role(api, "settings")
    try:
        c.send_json({"type": "voice_get"})
        t = receive_until(c, "voice")["tts"]
        assert (t["muted"], t["engine"], t["voice"], t["read_all"]) == (False, "edge", "id-ID-GadisNeural", False)
        assert t["voices"] == ["id-ID-GadisNeural", "id-ID-ArdiNeural"] and t["daily_chars"] == 5000
        assert t["api"]["ready"] is False and "Pilih provider" in t["api"]["problem"]
        assert set(t["offline"]) == {"checked", "voice"}
    finally:
        ws.__exit__(None, None, None)


def test_ubah_pengaturan_suara_balasan(api, settings, secrets):
    from tests.test_main_voice import add_api

    cfg, _ = add_api(settings, secrets)
    ws, c = open_role(api, "settings")
    try:
        c.send_json({"type": "voice_update", "values": {
            "tts_engine": "api", "tts_voice": "id-ID-ArdiNeural", "tts_read_all": True, "tts_provider_id": cfg.id,
            "tts_api_model": "kokoro-tts", "tts_api_voice": "af_heart", "tts_api_daily_chars": 8000, "tts_muted": True,
        }})
        t = receive_until(c, "voice")["tts"]
        assert (t["engine"], t["voice"], t["read_all"], t["provider"], t["model"], t["api_voice"], t["daily_chars"], t["muted"]) == (
            "api", "id-ID-ArdiNeural", True, cfg.id, "kokoro-tts", "af_heart", 8000, True)
        assert t["api"]["ready"] is True and t["api"]["limit_chars"] == 8000
    finally:
        ws.__exit__(None, None, None)


@pytest.mark.parametrize("bad", [{"tts_engine": "awan"}, {"tts_voice": "en-US-GuyNeural"}, {"tts_api_daily_chars": 100}, {"tts_provider_id": "tidak-ada"}])
def test_pengaturan_suara_balasan_tidak_valid(api, settings, bad):
    ws, c = open_role(api, "settings")
    try:
        c.send_json({"type": "voice_update", "values": bad})
        assert receive_until(c, "error")["context"] == "voice_update"
        s = settings.settings
        assert (s.tts_engine, s.tts_voice, s.tts_api_daily_chars, s.tts_provider_id) == ("edge", "id-ID-GadisNeural", 5000, None)
    finally:
        ws.__exit__(None, None, None)


# ── masuk lewat suara = dijawab lewat suara ─────────────────
def test_jawaban_untuk_ucapan_dibacakan(api, net):
    ollama_ok(net, reply="Siap, Budi.")
    ws, c = open_role(api, "notch")
    try:
        speak_via_voice(c)
        until(c, lambda m: m["type"] == "message" and m["role"] == "assistant")
        frames = spoke(c)
        assert Edge.texts == [("Siap, Budi.", "id-ID-GadisNeural")] and FakePlayer.plays == [(2400, 24000)]
    finally:
        ws.__exit__(None, None, None)


def test_pesan_ketikan_tidak_dibacakan(api, net):
    ollama_ok(net, reply="Halo juga.")
    ws, c = open_role(api, "notch")
    try:
        c.send_json({"type": "user_message", "text": "halo xena apa kabar"})
        until(c, lambda m: m["type"] == "message" and m["role"] == "assistant")
        settle(c)
        assert Edge.texts == [] and FakePlayer.plays == []
    finally:
        ws.__exit__(None, None, None)


def test_dibisukan_tidak_dibacakan(api, net, settings):
    settings.update({"tts_muted": True})
    ollama_ok(net, reply="Siap.")
    ws, c = open_role(api, "notch")
    try:
        speak_via_voice(c)
        until(c, lambda m: m["type"] == "message" and m["role"] == "assistant")
        settle(c)
        assert Edge.texts == [] and FakePlayer.plays == []
    finally:
        ws.__exit__(None, None, None)


def test_jawaban_panjang_diringkas_lalu_menunjuk_panel(api, net):
    long = ("Ini kalimat penjelasan yang cukup panjang supaya jawabannya melewati batas bacaan. " * 8)
    ollama_ok(net, reply=long)
    ws, c = open_role(api, "notch")
    try:
        speak_via_voice(c)
        panel = until(c, lambda m: m["type"] == "message" and m["role"] == "assistant")[-1]
        assert panel["text"] == long.strip() or panel["text"].startswith("Ini kalimat")  # panel tetap lengkap
        spoke(c)
        said = " ".join(t[0] for t in Edge.texts)  # dibacakan potongan demi potongan
        assert said.endswith("Selengkapnya ada di panel.") and len(said) < len(long)
    finally:
        ws.__exit__(None, None, None)


def test_mode_baca_lengkap(api, net, settings):
    settings.update({"tts_read_all": True})
    long = "Kalimat penjelasan nomor satu yang panjang sekali. " * 10
    ollama_ok(net, reply=long)
    ws, c = open_role(api, "notch")
    try:
        speak_via_voice(c)
        until(c, lambda m: m["type"] == "message" and m["role"] == "assistant")
        spoke(c)
        said = " ".join(t[0] for t in Edge.texts)
        assert "Selengkapnya ada di panel" not in said and len(said) > 300 and len(Edge.texts) > 1
    finally:
        ws.__exit__(None, None, None)


def test_suara_gagal_memberi_pemberitahuan_dan_teks_tetap_ada(api, net):
    Edge.error = TtsError("network", "Layanan suara online tidak bisa dijangkau.")
    ollama_ok(net, reply="Siap.")
    ws, c = open_role(api, "notch")
    try:
        speak_via_voice(c)
        until(c, lambda m: m["type"] == "message" and m["role"] == "assistant")
        notice = until(c, lambda m: m["type"] == "notice")[-1]
        assert "Suara balasan tidak tersedia" in notice["text"] and "tidak bisa dijangkau" in notice["text"] and "tetap tampil di panel" in notice["text"]
        until(c, finished_speaking)
    finally:
        ws.__exit__(None, None, None)


# ── menghentikan bacaan ─────────────────────────────────────
def test_tombol_bicara_saat_xena_bicara_menghentikan_bacaan(api, net):
    FakePlayer.slow = True
    ollama_ok(net, reply="Jawaban yang sedang dibacakan.")
    ws, c = open_role(api, "notch")
    try:
        speak_via_voice(c)
        until(c, lambda m: m["type"] == "message" and m["role"] == "assistant")
        until(c, lambda m: m["type"] == "state" and m["state"] == "speaking")
        recorder = FakeRecorder.last
        c.send_json({"type": "ptt_start"})  # tekan lagi = hentikan
        until(c, lambda m: m["type"] == "state" and m["state"] == "idle")
        assert not recorder.recording  # tidak sekaligus mulai merekam
        assert FakePlayer.cancelled == 1  # bacaan benar-benar dibatalkan, bukan menunggu selesai sendiri
        settle(c)
    finally:
        ws.__exit__(None, None, None)


def test_pesan_baru_memotong_bacaan(api, net):
    FakePlayer.slow = True
    ollama_ok(net, reply="Jawaban yang sedang dibacakan.")
    ws, c = open_role(api, "notch")
    try:
        speak_via_voice(c)
        until(c, lambda m: m["type"] == "state" and m["state"] == "speaking")
        FakePlayer.slow = False
        c.send_json({"type": "user_message", "text": "pesan baru yang memotong bacaan"})
        until(c, lambda m: m["type"] == "state" and m["state"] == "thinking")
        until(c, lambda m: m["type"] == "message" and m["role"] == "assistant")
    finally:
        ws.__exit__(None, None, None)


def test_bisukan_saat_berbicara_menghentikan_bacaan(api, net):
    FakePlayer.slow = True
    ollama_ok(net, reply="Jawaban yang sedang dibacakan.")
    ws, c = open_role(api, "notch")
    try:
        speak_via_voice(c)
        until(c, lambda m: m["type"] == "state" and m["state"] == "speaking")
        c.send_json({"type": "tts_mute", "muted": True})
        frames = until(c, lambda m: m["type"] == "voice")
        assert frames[-1]["tts"]["muted"] is True
        assert any(finished_speaking(m) for m in frames)  # bacaan berhenti sebelum status dikabarkan
        c.send_json({"type": "tts_mute", "muted": False})
        assert until(c, lambda m: m["type"] == "voice")[-1]["tts"]["muted"] is False
    finally:
        ws.__exit__(None, None, None)


def test_perintah_stop_dari_ketikan(api, net):
    FakePlayer.slow = True
    ollama_ok(net, reply="Jawaban yang sedang dibacakan.")
    ws, c = open_role(api, "notch")
    try:
        speak_via_voice(c)
        until(c, lambda m: m["type"] == "state" and m["state"] == "speaking")
        c.send_json({"type": "user_message", "text": "stop"})
        until(c, finished_speaking)
        assert len(net.calls_to("/api/chat")) == 1  # "stop" tidak dikirim ke model
        assert FakePlayer.cancelled == 1
    finally:
        ws.__exit__(None, None, None)


# ── perintah cara membaca ───────────────────────────────────
def test_bacakan_semua_membacakan_jawaban_terakhir_lengkap(api, net):
    long = "Kalimat penjelasan nomor satu yang panjang sekali. " * 10
    ollama_ok(net, reply=long)
    ws, c = open_role(api, "notch")
    try:
        c.send_json({"type": "user_message", "text": "jelaskan panjang"})
        until(c, lambda m: m["type"] == "message" and m["role"] == "assistant")
        settle(c)
        assert Edge.texts == []
        before = len(net.calls_to("/api/chat"))
        c.send_json({"type": "user_message", "text": "bacakan semua"})
        ack = until(c, lambda m: m["type"] == "message" and m["role"] == "assistant")[-1]
        assert "kubacakan lengkap" in ack["text"]
        spoke(c)
        said = " ".join(t[0] for t in Edge.texts)
        assert len(said) > 300 and "Selengkapnya" not in said
        assert len(net.calls_to("/api/chat")) == before  # perintah tidak dikirim ke model
    finally:
        ws.__exit__(None, None, None)


def test_bacakan_semua_tiga_kali_mengubah_kebiasaan_dan_dicatat_di_memori(api, net, settings, services, tmp_path):
    from app.memory.store import MemoryStore

    services.memory_store = MemoryStore(tmp_path / "memory.db")
    ollama_ok(net, reply="Kalimat penjelasan yang cukup panjang. " * 12)
    ws, c = open_role(api, "notch")
    try:
        c.send_json({"type": "user_message", "text": "jelaskan panjang sekali"})
        until(c, lambda m: m["type"] == "message" and m["role"] == "assistant")
        for i in range(3):
            c.send_json({"type": "user_message", "text": "bacakan semua"})
            ack = until(c, lambda m: m["type"] == "message" and m["role"] == "assistant")[-1]
            spoke(c)
        assert "mulai sekarang jawaban kubacakan lengkap" in ack["text"]
        assert settings.settings.tts_read_all is True
        assert any("dibacakan lengkap" in m.text for m in services.memory_store.list("style"))
        c.send_json({"type": "user_message", "text": "ringkas saja"})
        back = until(c, lambda m: m["type"] == "message" and m["role"] == "assistant")[-1]
        assert "ringkasnya saja" in back["text"] and settings.settings.tts_read_all is False
    finally:
        ws.__exit__(None, None, None)


def test_bacakan_semua_tanpa_jawaban(api):
    ws, c = open_role(api, "notch")
    try:
        c.send_json({"type": "user_message", "text": "bacakan semua"})
        assert "Belum ada jawaban" in until(c, lambda m: m["type"] == "message")[-1]["text"]
        settle(c)
        assert Edge.texts == []
    finally:
        ws.__exit__(None, None, None)


def test_bacakan_semua_saat_dibisukan_menolak_dengan_penjelasan(api, net, settings):
    ollama_ok(net, reply="Jawaban pertama yang ada di riwayat.")
    ws, c = open_role(api, "notch")
    try:
        c.send_json({"type": "user_message", "text": "halo xena apa kabar"})
        until(c, lambda m: m["type"] == "message" and m["role"] == "assistant")
        settings.update({"tts_muted": True})
        c.send_json({"type": "user_message", "text": "tolong bacakan lengkap"})
        assert "dibisukan" in until(c, lambda m: m["type"] == "message" and m["role"] == "assistant")[-1]["text"]
        settle(c)
        assert Edge.texts == []
    finally:
        ws.__exit__(None, None, None)


# ── tes suara ───────────────────────────────────────────────
def test_tes_suara_membacakan_contoh(api):
    ws, c = open_role(api, "settings")
    try:
        c.send_json({"type": "tts_test"})
        until(c, lambda m: m["type"] == "state" and m["state"] == "speaking")
        until(c, finished_speaking)
        assert "aku Xena" in Edge.texts[0][0]
    finally:
        ws.__exit__(None, None, None)


# ── suara lewat API provider ────────────────────────────────
def test_suara_api_dipakai_dan_kunci_tidak_bocor(api, net, settings, secrets):
    from tests.test_main_voice import add_api

    cfg, key = add_api(settings, secrets)
    settings.update({"tts_engine": "api", "tts_provider_id": cfg.id, "tts_api_model": "kokoro-tts", "tts_api_voice": "af_heart"})
    bodies = []

    def speech(request):
        bodies.append((request.headers["authorization"], json.loads(request.content)))
        return httpx.Response(200, content=b"mp3-dari-api")

    net.add("POST", "kenari.id/v1/audio/speech", speech)
    ollama_ok(net, reply="Siap, Budi.")
    ws, c = open_role(api, "notch")
    try:
        speak_via_voice(c)
        until(c, lambda m: m["type"] == "message" and m["role"] == "assistant")
        spoke(c)
        assert bodies == [(f"Bearer {key}", {"model": "kokoro-tts", "input": "Siap, Budi.", "response_format": "mp3", "voice": "af_heart"})]
        assert Edge.texts == [] and FakePlayer.plays == [(2400, 24000)]
        assert key not in json.dumps([c.body for c in net.calls_to("/api/chat")], default=str)
    finally:
        ws.__exit__(None, None, None)


def test_suara_api_saldo_habis_jatuh_ke_edge(api, net, settings, secrets):
    from tests.test_main_voice import add_api

    cfg, _ = add_api(settings, secrets)
    settings.update({"tts_engine": "api", "tts_provider_id": cfg.id, "tts_api_model": "kokoro-tts"})
    net.add("POST", "kenari.id/v1/audio/speech", lambda r: httpx.Response(402, json={"error": "insufficient_balance"}))
    ollama_ok(net, reply="Siap.")
    ws, c = open_role(api, "notch")
    try:
        speak_via_voice(c)
        until(c, lambda m: m["type"] == "message" and m["role"] == "assistant")
        spoke(c)
        assert [t[0] for t in Edge.texts] == ["Siap."]  # suara bawaan menggantikan
    finally:
        ws.__exit__(None, None, None)


def test_cari_model_suara_menyaring_model_tts(api, net, settings, secrets):
    from tests.test_main_voice import add_api

    cfg, _ = add_api(settings, secrets)
    net.add("GET", "kenari.id/v1/models", lambda r: httpx.Response(200, json={"data": [{"id": "gpt-4o"}, {"id": "whisper-large-v3"}, {"id": "kokoro-tts"}, {"id": "gemini-lite-tts"}]}))
    ws, c = open_role(api, "settings")
    try:
        c.send_json({"type": "voice_api_models", "provider_id": cfg.id, "kind": "tts"})
        m = receive_until(c, "voice_models")
        assert m["kind"] == "tts" and sorted(m["models"]) == ["gemini-lite-tts", "kokoro-tts"] and m["filtered"] is True
        c.send_json({"type": "voice_api_models", "provider_id": cfg.id})
        assert receive_until(c, "voice_models")["kind"] == "stt"
    finally:
        ws.__exit__(None, None, None)
