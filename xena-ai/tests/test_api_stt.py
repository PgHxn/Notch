import io
import wave

import httpx
import numpy as np
import pytest

from app.voice.api_stt import ApiError, ApiTarget, ApiTranscriber, wav_bytes

pytestmark = pytest.mark.anyio

KEY = "kunci_rahasia_uji_1234567890abcdef"
URL = "https://kenari.id/v1/audio/transcriptions"


def sine(seconds=1.0):
    t = np.arange(int(seconds * 16000)) / 16000
    return (np.sin(2 * np.pi * 300 * t) * 0.5).astype(np.float32)


def make(handler, name="Kenari", model="whisper-1", url=URL, target_error=None):
    calls = []

    def wrapped(request):
        calls.append(request)
        return handler(request)

    def target():
        if target_error:
            raise target_error
        return ApiTarget(name, url, KEY, model)

    client = httpx.AsyncClient(transport=httpx.MockTransport(wrapped))
    return ApiTranscriber(client, target), calls


def ok(text="halo xena"):
    return lambda r: httpx.Response(200, json={"text": text})


async def test_permintaan_berbentuk_benar():
    api, calls = make(ok(" atur volume ke 30 persen "), model="whisper-large-v3-turbo")
    assert await api.transcribe(sine(1.5)) == "atur volume ke 30 persen"
    req = calls[0]
    assert str(req.url) == URL and req.method == "POST"
    assert req.headers["authorization"] == f"Bearer {KEY}"
    body = req.content
    assert b'name="model"' in body and b"whisper-large-v3-turbo" in body
    assert b'name="language"' in body and b"\r\nid\r\n" in body
    assert b'name="temperature"' in body and b'name="response_format"' in body and b"Xena" in body
    assert b'filename="suara.wav"' in body and b"RIFF" in body
    assert KEY.encode() not in body  # kunci hanya di header


async def test_nama_provider_dan_model_diambil_dari_target():
    api, calls = make(ok(), name="Groq", model="whisper-large-v3-turbo", url="https://api.groq.com/openai/v1/audio/transcriptions")
    await api.transcribe(sine())
    assert str(calls[0].url).startswith("https://api.groq.com/") and api.provider_name == "Groq"


def test_wav_sah_16k_mono_16bit_dan_di_memori():
    with wave.open(io.BytesIO(wav_bytes(sine(0.5)))) as w:
        assert (w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()) == (1, 2, 16000, 8000)


def test_wav_memotong_nilai_di_luar_rentang():
    pcm = np.frombuffer(wave.open(io.BytesIO(wav_bytes(np.array([2.0, -2.0, 0.0], dtype=np.float32)))).readframes(3), dtype=np.int16)
    assert list(pcm) == [32767, -32767, 0]


async def test_konfigurasi_belum_lengkap_tidak_menghubungi_jaringan():
    api, calls = make(ok(), target_error=ApiError("no_config", "Pilih provider untuk pengenal suara API di tab Suara."))
    assert api.problem() == "Pilih provider untuk pengenal suara API di tab Suara." and api.provider_name is None
    with pytest.raises(ApiError) as e:
        await api.transcribe(sine())
    assert e.value.kind == "no_config" and calls == []


def test_problem_none_bila_siap():
    api, _ = make(ok())
    assert api.problem() is None


@pytest.mark.parametrize(
    ("status", "kind", "contains"),
    [
        (401, "auth", "Kunci Kenari ditolak"), (403, "auth", "ditolak"), (429, "rate", "Batas pemakaian Kenari"),
        (402, "rate", "Saldo Kenari tidak cukup"),
        (404, "server", "tidak punya model suara 'whisper-1'"), (500, "server", "kode 500"), (503, "server", "kode 503"),
        (400, "server", "kode 400"), (413, "server", "kode 413"),
    ],
)
async def test_status_http_dipetakan(status, kind, contains):
    api, _ = make(lambda r: httpx.Response(status, json={"error": {"message": f"detail rahasia {KEY}"}}))
    with pytest.raises(ApiError) as e:
        await api.transcribe(sine())
    assert e.value.kind == kind and contains in e.value.message
    assert KEY not in e.value.message and "detail rahasia" not in e.value.message  # isi galat server tidak diteruskan


@pytest.mark.parametrize(
    ("exc", "contains"),
    [(httpx.ConnectError("x"), "menjangkau Kenari"), (httpx.ReadTimeout("x"), "terlalu lama"), (httpx.ConnectTimeout("x"), "terlalu lama")],
)
async def test_galat_jaringan(exc, contains):
    def boom(request):
        raise exc

    api, _ = make(boom)
    with pytest.raises(ApiError) as e:
        await api.transcribe(sine())
    assert e.value.kind == "network" and contains in e.value.message


@pytest.mark.parametrize("content", [b"bukan json", b'{"tanpa": "teks"}', b'{"text": 5}', b"[]", b"null"])
async def test_balasan_aneh(content):
    api, _ = make(lambda r: httpx.Response(200, content=content))
    with pytest.raises(ApiError) as e:
        await api.transcribe(sine())
    assert e.value.kind == "server" and "Kenari" in e.value.message


async def test_teks_kosong_dan_kalimat_khayalan():
    api, _ = make(ok(""))
    assert await api.transcribe(sine()) == ""
    api2, _ = make(ok("Terima kasih telah menonton!"))
    assert await api2.transcribe(sine()) == ""
