"""ElevenLabs dan Cartesia: bentuk permintaan, galat, daftar suara, cadangan, dan jalur server."""
import json

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.voice.synth import Synth
from app.voice.tts import TtsError
from app.voice.tts_vendors import CARTESIA_VERSION, vendor_key_id, vendor_synthesize, vendor_voices
from tests.test_main import TOKEN, receive_until
from tests.test_main_tts import _fakes, settle  # noqa: F401 - fixture pemutar palsu
from tests.test_main_voice import open_role

pytestmark = pytest.mark.anyio
KEY = "sk_uji_rahasia_123"


def client_for(status=200, content=b"MP3", payload=None, seen=None, exc=None):
    def handler(request):
        if seen is not None:
            seen.append(request)
        if exc:
            raise exc
        if payload is not None:
            return httpx.Response(status, json=payload)
        return httpx.Response(status, content=content)

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


async def test_permintaan_elevenlabs():
    seen = []
    data = await vendor_synthesize(client_for(seen=seen), "elevenlabs", KEY, "eleven_flash_v2_5", "Abc123", "halo")
    req = seen[0]
    assert data == b"MP3" and req.method == "POST"
    assert str(req.url) == "https://api.elevenlabs.io/v1/text-to-speech/Abc123?output_format=mp3_44100_128"
    assert req.headers["xi-api-key"] == KEY and "authorization" not in req.headers
    assert json.loads(req.content) == {"text": "halo", "model_id": "eleven_flash_v2_5", "language_code": "id"}
    seen.clear()
    await vendor_synthesize(client_for(seen=seen), "elevenlabs", KEY, "eleven_multilingual_v2", "Abc123", "halo")
    assert "language_code" not in json.loads(seen[0].content)


async def test_id_suara_elevenlabs_tidak_boleh_mengubah_jalur():
    seen = []
    with pytest.raises(TtsError):
        await vendor_synthesize(client_for(seen=seen), "elevenlabs", KEY, "m", "../user", "halo")
    assert seen == []


async def test_permintaan_cartesia():
    seen = []
    await vendor_synthesize(client_for(seen=seen), "cartesia", KEY, "sonic-3.6", "uuid-1", "halo")
    req = seen[0]
    assert str(req.url) == "https://api.cartesia.ai/tts/bytes"
    assert req.headers["authorization"] == f"Bearer {KEY}" and req.headers["cartesia-version"] == CARTESIA_VERSION
    assert json.loads(req.content) == {
        "model_id": "sonic-3.6", "transcript": "halo", "voice": {"id": "uuid-1"}, "language": "id",
        "output_format": {"container": "mp3", "sample_rate": 44100, "bit_rate": 128000},
    }


@pytest.mark.parametrize(("status", "body", "kind", "contains"), [
    (402, {"detail": {"code": "insufficient_credits"}}, "rate", "Kredit"),
    (402, {}, "rate", "Kredit"),
    (401, {"detail": {"status": "quota_exceeded"}}, "rate", "Kredit"),
    (429, {}, "rate", "membatasi"),
    (401, {"detail": {"code": "invalid_api_key"}}, "auth", "ditolak"),
    (403, {}, "auth", "tidak mengizinkan"),
    (404, {}, "server", "tidak ditemukan"),
    (500, {"detail": f"bocor {KEY}"}, "server", "kode 500"),
])
async def test_galat_layanan_tanpa_membocorkan_isi(status, body, kind, contains):
    with pytest.raises(TtsError) as caught:
        await vendor_synthesize(client_for(status, payload=body), "elevenlabs", KEY, "m", "Abc", "halo")
    assert caught.value.kind == kind and contains in caught.value.message and KEY not in caught.value.message


@pytest.mark.parametrize("kw", [{"exc": httpx.ConnectError("x")}, {"content": b""}])
async def test_tidak_terjangkau_atau_kosong(kw):
    with pytest.raises(TtsError):
        await vendor_synthesize(client_for(**kw), "cartesia", KEY, "m", "v", "halo")


async def test_daftar_suara_indonesia_di_atas():
    seen = []
    payload = {"voices": [
        {"voice_id": "a", "name": "Adam"}, {"voice_id": "b", "name": "Sari", "verified_languages": [{"language": "id"}]},
        {"name": "tanpa id"}, {"voice_id": "c", "name": "Budi", "labels": {"language": "id"}},
    ]}
    got = await vendor_voices(client_for(payload=payload, seen=seen), "elevenlabs", KEY)
    assert got == [{"id": "c", "name": "Budi (Indonesia)"}, {"id": "b", "name": "Sari (Indonesia)"}, {"id": "a", "name": "Adam"}]
    assert str(seen[0].url) == "https://api.elevenlabs.io/v2/voices?page_size=100"
    seen.clear()
    got = await vendor_voices(client_for(payload={"data": [{"id": "u", "name": "Dewi"}]}, seen=seen), "cartesia", KEY)
    assert got == [{"id": "u", "name": "Dewi (Indonesia)"}] and "language=id" in str(seen[0].url)


@pytest.mark.parametrize("payload", [{}, [], {"voices": [None]}])
async def test_daftar_suara_tak_terbaca(payload):
    with pytest.raises(TtsError, match="tidak bisa dibaca"):
        await vendor_voices(client_for(payload=payload), "elevenlabs", KEY)


# ── rantai cadangan dan batas ───────────────────────────────
class Usage:
    def __init__(self):
        self.used = 0

    def used_seconds(self):
        return self.used

    def add(self, n):
        self.used += n


class Player:
    async def play(self, audio, rate):
        return True


def synth(engine, *, error=None, problem=None, limit=1000, usage=None):
    calls, notices = [], []

    async def vendor(name, text):
        calls.append(name)
        if error:
            raise error
        return b"v"

    async def edge(text, voice):
        calls.append("edge")
        return b"e"

    async def notify(text):
        notices.append(text)

    s = Synth(
        get_engine=lambda: engine, get_voice=lambda: "gadis", edge=edge, api=None, api_problem=lambda: "x",
        decode=lambda d: (np.ones(4, dtype=np.float32), 24000), player=Player(), offline=None, usage=usage or Usage(),
        get_limit_chars=lambda: limit, notify=notify, vendor=vendor, vendor_problem=lambda name: problem,
    )
    return s, calls


@pytest.mark.parametrize("engine", ["elevenlabs", "cartesia"])
async def test_vendor_dipakai_dan_karakter_dihitung(engine):
    usage = Usage()
    s, calls = synth(engine, usage=usage)
    assert await s.speak("Halo semua.") and calls == [engine] and usage.used == len("Halo semua.")


@pytest.mark.parametrize("kw", [{"problem": "belum ada kunci"}, {"limit": 3}])
async def test_belum_siap_atau_lewat_batas_pakai_edge_tanpa_memanggil_vendor(kw):
    s, calls = synth("cartesia", **kw)
    assert await s.speak("Halo semua.") and calls == ["edge"]


async def test_kredit_habis_menjeda_vendor_itu_saja():
    s, calls = synth("elevenlabs", error=TtsError("rate", "habis"))
    await s.speak("Halo.")
    await s.speak("Halo.")
    assert calls == ["elevenlabs", "edge", "edge"] and s.cooling("elevenlabs") and not s.cooling("cartesia")
    s.reset_cooldown("elevenlabs")
    assert not s.cooling("elevenlabs")


# ── lewat server ────────────────────────────────────────────
@pytest.fixture
def api(services):
    services.use_voice = True
    return TestClient(create_app(TOKEN, services))


def test_simpan_kunci_tidak_pernah_dikirim_balik(api, settings, secrets):
    ws, c = open_role(api, "settings")
    try:
        c.send_json({"type": "tts_key", "vendor": "elevenlabs", "api_key": KEY})
        voice = receive_until(c, "voice")
        info = voice["tts"]["vendors"]["elevenlabs"]
        assert info["has_key"] is True and "belum dipilih" in info["problem"] and info["model"] == "eleven_flash_v2_5"
        assert secrets.get(vendor_key_id("elevenlabs")) == KEY and KEY not in json.dumps(voice)
        c.send_json({"type": "voice_update", "values": {"tts_engine": "elevenlabs", "tts_eleven_voice": "Abc123"}})
        voice = receive_until(c, "voice")
        assert voice["tts"]["engine"] == "elevenlabs" and voice["tts"]["vendors"]["elevenlabs"]["problem"] is None
        assert settings.settings.tts_eleven_voice == "Abc123"
        assert KEY not in settings._path.read_text(encoding="utf-8")
        c.send_json({"type": "tts_key", "vendor": "elevenlabs", "clear": True})
        assert receive_until(c, "voice")["tts"]["vendors"]["elevenlabs"]["has_key"] is False
    finally:
        ws.__exit__(None, None, None)


def test_daftar_suara_lewat_server(api, net):
    ws, c = open_role(api, "settings")
    try:
        c.send_json({"type": "tts_voices", "vendor": "cartesia"})
        assert "Simpan kunci" in receive_until(c, "tts_voices")["message"]
    finally:
        ws.__exit__(None, None, None)


@pytest.mark.parametrize("role", ["notch", "ui"])
def test_kunci_hanya_dari_jendela_pengaturan(api, secrets, role):
    secrets.set(vendor_key_id("cartesia"), "lama")
    ws, c = open_role(api, role)
    try:
        c.send_json({"type": "tts_key", "vendor": "cartesia", "api_key": "baru"})
        c.send_json({"type": "tts_key", "vendor": "cartesia", "clear": True})
        settle(c)
        assert secrets.get(vendor_key_id("cartesia")) == "lama"
    finally:
        ws.__exit__(None, None, None)
