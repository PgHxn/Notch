"""Jawaban siap pakai dan simpanan audionya."""
from datetime import datetime

import numpy as np
import pytest
from fastapi.testclient import TestClient

import app.main as main_mod
from app.brain.quick import REPLIES, QuickReplies, fixed_phrases, match
from app.main import create_app
from app.voice.cache import PhraseCache
from app.voice.spoken import chunk_for_speech
from app.voice.synth import Synth
from app.voice.tts import TtsError
from tests.conftest import ollama_ok
from tests.test_main import TOKEN
from tests.test_main_tts import Edge, FakePlayer, _fakes, settle, speak_via_voice, spoke, until  # noqa: F401 - fixture pemutar palsu
from tests.test_main_voice import FakeTranscriber, open_role

pytestmark = pytest.mark.anyio


@pytest.mark.parametrize(("text", "intent"), [
    ("Hai Xena", "sapa"), ("halo, xena!", "sapa"), ("Xena", "sapa"), ("hey sena", "sapa"), ("hai hai", "sapa"),
    ("Selamat pagi Xena", "pagi"), ("pagi", "pagi"), ("selamat siang", "siang"), ("halo selamat sore", "sore"), ("selamat malam ya", "malam"),
    ("selamat tidur", "tidur"), ("aku mau tidur dulu", "tidur"), ("Apa kabar, Xena?", "kabar"), ("kamu di sana?", "hadir"),
    ("Xena, kamu dengar gak?", "hadir"), ("tes tes", "hadir"), ("makasih ya", "makasih"), ("oke terima kasih banyak", "makasih"),
    ("siapa kamu?", "siapa"), ("Jam berapa sekarang?", "jam"), ("sekarang tanggal berapa", "tanggal"), ("hari apa ini", "tanggal"),
])
def test_ucapan_umum_dikenali(text, intent):
    assert match(text) == intent


@pytest.mark.parametrize("text", [
    "hai xena, buka proyek widget", "selamat pagi, apa jadwalku hari ini", "makasih, sekarang kecilkan volume", "jam berapa rapatnya besok",
    "hari apa kemerdekaan Indonesia", "siapa presiden pertama", "halo dunia itu apa", "pagi ini aku sibuk", "ya", "tidak", "", "?!",
    "hai " * 30,
])
def test_kalimat_lain_diteruskan_ke_ai(text):
    assert match(text) is None


def test_variasi_tidak_mengulang_yang_barusan():
    quick = QuickReplies(choose=lambda options: options[0])
    got = [quick.answer("hai") for _ in range(4)]
    assert all(a != b for a, b in zip(got, got[1:])) and set(got) <= set(REPLIES["sapa"])
    assert all(len(group) >= 4 for group in REPLIES.values())


@pytest.mark.parametrize(("when", "text", "want"), [
    (datetime(2026, 12, 14, 14, 5), "jam berapa", "Sekarang jam 14 lewat 5 menit."),
    (datetime(2026, 12, 14, 9, 0), "jam berapa", "Sekarang jam 9 tepat."),
    (datetime(2026, 12, 14, 9, 0), "hari apa", "Hari ini Senin, 14 Desember 2026."),
])
def test_jam_dan_tanggal_dihitung(when, text, want):
    assert QuickReplies(now=lambda: when).answer(text) == want


# ── simpanan audio ──────────────────────────────────────────
class Player:
    def __init__(self):
        self.played = 0

    async def play(self, audio, rate):
        self.played += 1
        return True


def make_synth(tmp_path, calls, *, voice=None, engine="edge", fail=False, broken=()):
    voice = voice or {"v": "gadis"}

    async def edge(text, used):
        calls.append((text, used))
        if fail:
            raise TtsError("network", "mati")
        return f"{used}:{text}".encode()

    def decode(data):
        if data in broken:
            raise TtsError("server", "rusak")
        return np.ones(10, dtype=np.float32), 24000

    async def notify(text):
        pass

    cache = PhraseCache(tmp_path / "voice_cache", ["Aku di sini.", "Sama-sama."], identity=lambda e: voice["v"])
    synth = Synth(
        get_engine=lambda: engine, get_voice=lambda: voice["v"], edge=edge, api=None, api_problem=lambda: "tidak ada", decode=decode,
        player=Player(), offline=None, usage=None, get_limit_chars=lambda: 0, notify=notify, cache=cache,
    )
    return synth, voice


def files(tmp_path):
    return list((tmp_path / "voice_cache").glob("*"))


async def test_kalimat_tetap_disintesis_sekali_saja(tmp_path):
    calls = []
    synth, voice = make_synth(tmp_path, calls)
    assert await synth.speak("Aku di sini.") and await synth.speak("Aku di sini.")
    assert len(calls) == 1 and len(files(tmp_path)) == 1
    voice["v"] = "ardi"  # ganti suara: audio lama tidak dipakai
    await synth.speak("Aku di sini.")
    assert calls[-1] == ("Aku di sini.", "ardi") and len(calls) == 2


async def test_jawaban_ai_tidak_pernah_disimpan(tmp_path):
    calls = []
    synth, _ = make_synth(tmp_path, calls)
    await synth.speak("Jadwalmu besok rapat jam sembilan.")
    await synth.speak("Jadwalmu besok rapat jam sembilan.")
    assert len(calls) == 2 and files(tmp_path) == []


async def test_berkas_rusak_dibuat_ulang(tmp_path):
    calls = []
    synth, _ = make_synth(tmp_path, calls, broken=(b"sampah",))
    await synth.speak("Sama-sama.")
    files(tmp_path)[0].write_bytes(b"sampah")
    assert await synth.speak("Sama-sama.") and len(calls) == 2
    assert files(tmp_path)[0].read_bytes() == b"gadis:Sama-sama."


async def test_prewarm_hanya_edge_dan_berhenti_bila_gagal(tmp_path):
    calls = []
    synth, _ = make_synth(tmp_path, calls)
    await synth.prewarm(["Aku di sini.", "Sama-sama."])
    await synth.prewarm(["Aku di sini.", "Sama-sama."])
    assert len(calls) == 2 and len(files(tmp_path)) == 2
    for engine in ("api", "offline"):
        other = []
        await make_synth(tmp_path / engine, other, engine=engine)[0].prewarm(["Aku di sini."])
        assert other == []
    failed = []
    await make_synth(tmp_path / "x", failed, fail=True)[0].prewarm(["Aku di sini.", "Sama-sama."])
    assert len(failed) == 1


def test_semua_balasan_tetap_jadi_potongan_yang_bisa_disimpan():
    assert all(chunk_for_speech(p) for p in fixed_phrases())


# ── lewat server ────────────────────────────────────────────
@pytest.fixture
def quick_api(services):
    services.use_voice = services.quick_replies = True
    return TestClient(create_app(TOKEN, services))


def reply_of(c):
    return until(c, lambda m: m["type"] == "message" and m["role"] == "assistant")[-1]["text"]


def test_sapaan_dijawab_tanpa_ai_dan_tetap_masuk_riwayat(quick_api, net, services):
    ollama_ok(net, reply="Dari AI.")
    ws, c = open_role(quick_api, "ui")
    try:
        c.send_json({"type": "user_message", "text": "hai xena"})
        assert reply_of(c) in REPLIES["sapa"] and net.calls_to("/api/chat") == []
        assert [m.role for m in services.router.history] == ["user", "assistant"]
        c.send_json({"type": "user_message", "text": "hai xena, apa itu rust?"})
        assert reply_of(c) == "Dari AI." and len(net.calls_to("/api/chat")) == 1
    finally:
        ws.__exit__(None, None, None)


def test_sapaan_jalan_walau_belum_ada_otak_ai(quick_api):
    ws, c = open_role(quick_api, "ui")
    try:
        c.send_json({"type": "user_message", "text": "makasih"})
        assert reply_of(c) in REPLIES["makasih"]
    finally:
        ws.__exit__(None, None, None)


def test_sapaan_suara_dibacakan_dari_simpanan(quick_api, net):
    FakeTranscriber.text = "Hai, Xena."
    ws, c = open_role(quick_api, "notch")
    try:
        for _ in range(200):  # tunggu audio disiapkan
            settle(c)
            if len(Edge.texts) >= len(fixed_phrases()):
                break
        prepared = len(Edge.texts)
        assert prepared >= len(fixed_phrases())
        speak_via_voice(c)
        spoke(c)
        assert len(Edge.texts) == prepared and FakePlayer.plays  # tidak ada sintesis baru
        assert net.calls_to("/api/chat") == []
    finally:
        ws.__exit__(None, None, None)


def test_tanpa_tanda_quick_replies_semua_ke_ai(net, services):
    ollama_ok(net, reply="Dari AI.")
    ws, c = open_role(TestClient(create_app(TOKEN, services)), "ui")
    try:
        c.send_json({"type": "user_message", "text": "hai xena"})
        assert reply_of(c) == "Dari AI."
    finally:
        ws.__exit__(None, None, None)
