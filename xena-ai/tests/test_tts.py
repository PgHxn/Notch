import asyncio
import io
import wave

import httpx
import numpy as np
import pytest

from app.secrets_store import MemorySecretStore, provider_key_id
from app.settings_store import SettingsStore, provider_from_input
from app.voice.tts import (
    EDGE_PITCH, EDGE_RATE, TtsError, TtsTarget, api_synthesize, decode_audio_bytes, default_tts_model, edge_synthesize, resolve_tts_target,
)

pytestmark = pytest.mark.anyio

KEY = "kunci_rahasia_tts_1234567890"


def wav(seconds=0.5, rate=24000):
    t = np.arange(int(seconds * rate)) / rate
    pcm = (np.sin(2 * np.pi * 330 * t) * 0.3 * 32767).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate); w.writeframes(pcm.tobytes())
    return buf.getvalue()


class FakeCommunicate:
    seen = {}

    def __init__(self, text, voice, rate=None, pitch=None, chunks=None, delay=0.0, boom=None):
        FakeCommunicate.seen = {"text": text, "voice": voice, "rate": rate, "pitch": pitch}
        self.chunks, self.delay, self.boom = chunks, delay, boom

    async def stream(self):
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.boom:
            raise self.boom
        for c in self.chunks if self.chunks is not None else [{"type": "WordBoundary", "text": "x"}, {"type": "audio", "data": b"AB"}, {"type": "audio", "data": b"CD"}]:
            yield c


def comm(**kw):
    return lambda text, voice, rate=None, pitch=None: FakeCommunicate(text, voice, rate, pitch, **kw)


# ── edge-tts ────────────────────────────────────────────────
async def test_edge_mengumpulkan_hanya_potongan_audio_dengan_suara_tenang():
    out = await edge_synthesize("Halo.", "id-ID-GadisNeural", communicate=comm())
    assert out == b"ABCD"
    assert FakeCommunicate.seen == {"text": "Halo.", "voice": "id-ID-GadisNeural", "rate": EDGE_RATE, "pitch": EDGE_PITCH}
    assert EDGE_RATE.startswith("-")  # sedikit lebih pelan: tenang


async def test_edge_tanpa_audio():
    with pytest.raises(TtsError) as e:
        await edge_synthesize("x", "v", communicate=comm(chunks=[{"type": "WordBoundary"}]))
    assert e.value.kind == "server"


async def test_edge_galat_jaringan_dipetakan_tanpa_membocorkan_detail():
    with pytest.raises(TtsError) as e:
        await edge_synthesize("x", "v", communicate=comm(boom=ConnectionError("dns gagal host-rahasia.internal")))
    assert e.value.kind == "network" and "host-rahasia" not in e.value.message


async def test_edge_terlalu_lama(monkeypatch):
    monkeypatch.setattr("app.voice.tts.EDGE_TIMEOUT", 0.05)
    with pytest.raises(TtsError) as e:
        await edge_synthesize("x", "v", communicate=comm(delay=1.0))
    assert e.value.kind == "network" and "terlalu lama" in e.value.message


async def test_edge_dibatalkan_tidak_ditelan():
    task = asyncio.create_task(edge_synthesize("x", "v", communicate=comm(delay=5.0)))
    await asyncio.sleep(0.01)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


# ── dekode audio ────────────────────────────────────────────
def test_dekode_wav_ke_float32_mono_24k():
    audio, rate = decode_audio_bytes(wav(0.5, 24000))
    assert rate == 24000 and audio.dtype == np.float32 and abs(len(audio) - 12000) < 200 and 0.2 < abs(audio).max() < 0.4


def test_dekode_menyesuaikan_laju_lain():
    audio, rate = decode_audio_bytes(wav(0.5, 16000))
    assert rate == 24000 and abs(len(audio) - 12000) < 400


@pytest.mark.parametrize("data", [b"", b"bukan audio sama sekali", b"\x00" * 50])
def test_dekode_data_rusak(data):
    with pytest.raises(TtsError) as e:
        decode_audio_bytes(data)
    assert e.value.kind == "server"


# ── API provider ────────────────────────────────────────────
def target(**kw):
    base = {"name": "Kenari", "url": "https://kenari.id/v1/audio/speech", "key": KEY, "model": "tts-uji", "voice": "suara-a"}
    return TtsTarget(**{**base, **kw})


def client_with(handler):
    calls = []

    def wrapped(request):
        calls.append(request)
        return handler(request)

    return httpx.AsyncClient(transport=httpx.MockTransport(wrapped)), calls


async def test_api_permintaan_dan_hasil():
    client, calls = client_with(lambda r: httpx.Response(200, content=b"MP3DATA"))
    assert await api_synthesize(client, target(), "Halo Xena.") == b"MP3DATA"
    req = calls[0]
    assert str(req.url) == "https://kenari.id/v1/audio/speech" and req.headers["authorization"] == f"Bearer {KEY}"
    import json

    body = json.loads(req.content)
    assert body == {"model": "tts-uji", "input": "Halo Xena.", "response_format": "mp3", "voice": "suara-a"}


async def test_api_tanpa_nama_suara_tidak_mengirim_field_voice():
    client, calls = client_with(lambda r: httpx.Response(200, content=b"x"))
    await api_synthesize(client, target(voice=""), "Halo.")
    import json

    assert "voice" not in json.loads(calls[0].content)


@pytest.mark.parametrize(
    ("status", "kind", "contains"),
    [(401, "auth", "Kunci Kenari ditolak"), (402, "rate", "Saldo Kenari tidak cukup"), (429, "rate", "Batas pemakaian"),
     (404, "server", "tts-uji"), (500, "server", "kode 500"), (400, "server", "kode 400")],
)
async def test_api_status_dipetakan(status, kind, contains):
    client, _ = client_with(lambda r: httpx.Response(status, json={"error": f"detail rahasia {KEY}"}))
    with pytest.raises(TtsError) as e:
        await api_synthesize(client, target(), "x")
    assert e.value.kind == kind and contains in e.value.message and KEY not in e.value.message and "detail rahasia" not in e.value.message


@pytest.mark.parametrize(("exc", "contains"), [(httpx.ConnectError("x"), "menjangkau Kenari"), (httpx.ReadTimeout("x"), "terlalu lama")])
async def test_api_galat_jaringan(exc, contains):
    def boom(request):
        raise exc

    client, _ = client_with(boom)
    with pytest.raises(TtsError) as e:
        await api_synthesize(client, target(), "x")
    assert e.value.kind == "network" and contains in e.value.message


async def test_api_balasan_kosong():
    client, _ = client_with(lambda r: httpx.Response(200, content=b""))
    with pytest.raises(TtsError) as e:
        await api_synthesize(client, target(), "x")
    assert "tidak mengirim suara" in e.value.message


# ── memilih target dari pengaturan ──────────────────────────
def env(tmp_path):
    return SettingsStore(tmp_path / "s.json"), MemorySecretStore()


def provider(settings, secrets, name="Kenari", base="https://kenari.id/v1", key="k", kind="openai_compat"):
    cfg = provider_from_input({"kind": kind, "name": name, "base_url": base, "model": "m", "needs_key": True}, {p.id for p in settings.settings.providers})
    settings.upsert_provider(cfg)
    if key:
        secrets.set(provider_key_id(cfg.id), key)
    return cfg


def problem(settings, secrets):
    with pytest.raises(TtsError) as e:
        resolve_tts_target(settings, secrets)
    assert e.value.kind == "no_config"
    return e.value.message


def test_target_belum_lengkap(tmp_path):
    settings, secrets = env(tmp_path)
    assert "Pilih provider" in problem(settings, secrets)
    gem = provider(settings, secrets, kind="gemini", name="Gemini")
    settings.settings.tts_provider_id = gem.id
    assert "Pilih provider" in problem(settings, secrets)
    cfg = provider(settings, secrets, key=None)
    settings.settings.tts_provider_id = cfg.id
    assert "Kunci Kenari belum diisi" in problem(settings, secrets)
    secrets.set(provider_key_id(cfg.id), "kunci")
    assert "nama model suara" in problem(settings, secrets)


def test_target_lengkap_dan_model_bawaan_openai(tmp_path):
    settings, secrets = env(tmp_path)
    cfg = provider(settings, secrets)
    settings.settings.tts_provider_id, settings.settings.tts_api_model, settings.settings.tts_api_voice = cfg.id, " kokoro-tts ", " af_heart "
    t = resolve_tts_target(settings, secrets)
    assert (t.name, t.url, t.key, t.model, t.voice) == ("Kenari", "https://kenari.id/v1/audio/speech", "k", "kokoro-tts", "af_heart")
    oa = provider(settings, secrets, name="OpenAI", base="https://api.openai.com/v1/")
    settings.settings.tts_provider_id, settings.settings.tts_api_model = oa.id, ""
    assert resolve_tts_target(settings, secrets).model == "tts-1" == default_tts_model("https://api.openai.com/v1")
