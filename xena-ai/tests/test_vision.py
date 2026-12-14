"""Mata Xena: pemicu eksplisit, penghitaman data rahasia, dan pengiriman satu gambar tanpa jejak."""
import base64
import contextlib
import io

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

from app.brain.providers.base import ChatMessage
from app.brain.providers.gemini import _parts
from app.brain.providers.openai_compat import OpenAICompatProvider
from app.brain.ram_guard import GIB
from app.brain.redactor import sensitive_spans
from app.brain.router import _VISION_MODEL
from app.main import create_app
from app.vision.command import wants_screen
from app.vision.screen import MAX_SIDE, ScreenReader, Shot, VisionError, Word, visual_lines, windows_ocr
from tests.conftest import ollama_ok
from tests.test_main import TOKEN
from tests.test_main_voice import open_role

pytestmark = pytest.mark.anyio


@pytest.mark.parametrize("text", [
    "lihat layarku", "Xena, lihat layar saya", "tolong baca error di layar ini", "coba cek layar ini kenapa merah", "lihat layar",
    "baca layar dong", "apa yang ada di layarku?", "ada error apa di layar", "jelaskan kode di layar ini", "terjemahkan tulisan di layarku",
    "bisa liat screen saya",
    "kamu bisa melihat layar saya?", "coba lagi lihat layarku", "apa yang kamu lihat di layarku", "liatin layarku dong", "tengok layar ini",
])
def test_perintah_eksplisit_dikenali(text):
    assert wants_screen(text)


@pytest.mark.parametrize("text", [
    "jangan lihat layarku", "cek kecerahan layar", "lihat layar lebar di toko", "cara screenshot layar gimana", "layarku retak",
    "aku mau beli layar baru", "kemarin aku bilang lihat layarku", "apa itu layar sentuh", "baca file layar.tsx", "halo xena", "",
])
def test_kalimat_lain_tidak_mengambil_layar(text):
    assert not wants_screen(text)


@pytest.mark.parametrize("text", [
    "password: Rahasia#2026", "PIN ATM 482913", "4539 1488 0343 6467", "sk-abcdefghijklmnopqrstuvwxyz123456", "4539 1488 O343 6467",
])
def test_posisi_data_rahasia(text):
    assert sensitive_spans(text)


def test_teks_biasa_tidak_ditandai():
    assert sensitive_spans("TypeError: x is not a function at app.tsx:42\nTotal 1200 baris") == []


def word(text, left, top):
    return Word(text, left, top, 40, 16)


def test_baris_disusun_menurut_posisi():
    words = [word("6467", 180, 100), word("lain", 0, 140), word("4539", 0, 101), word("0343", 120, 99), word("1488", 60, 100)]
    assert [[w.text for w in line] for line in visual_lines(words)] == [["4539", "1488", "0343", "6467"], ["lain"]]


def reader(words_by_scale, size=(800, 400)):
    calls = []

    async def ocr(image):
        calls.append(image.size)
        return words_by_scale(image.width // size[0])

    return ScreenReader(grab=lambda: Image.new("RGB", size, (255, 255, 255)), ocr=ocr), calls


def pixel(shot, x, y):
    return Image.open(io.BytesIO(shot.jpeg)).convert("L").getpixel((x, y))


async def test_baris_rahasia_dihitamkan_yang_lain_utuh():
    r, calls = reader(lambda k: [word("PIN", 20 * k, 50 * k), word("482913", 70 * k, 50 * k), word("halo", 20, 200) if k == 1 else word("halo", 40, 400)])
    shot = await r.capture()
    assert calls == [(800, 400), (1600, 800)] and shot.hidden_lines == 1
    assert pixel(shot, 40, 58) < 20 and pixel(shot, 90, 58) < 20 and pixel(shot, 40, 208) > 235


async def test_temuan_dari_satu_skala_saja_tetap_dihitamkan():
    r, _ = reader(lambda k: [] if k == 1 else [word("password:", 200, 100), word("abc123", 300, 100)])
    shot = await r.capture()
    assert shot.hidden_lines == 1 and pixel(shot, 160, 54) < 20  # koordinat skala 2 dikembalikan ke gambar asli


async def test_gambar_diperkecil():
    shot = await ScreenReader(grab=lambda: Image.new("RGB", (3840, 2160)), ocr=lambda image: _none()).capture()
    assert max(Image.open(io.BytesIO(shot.jpeg)).size) == MAX_SIDE


async def _none():
    return []


@pytest.mark.parametrize("error", [RuntimeError("boom"), VisionError("OCR tidak tersedia")])
async def test_ocr_gagal_berarti_tidak_ada_gambar(error):
    async def ocr(image):
        raise error

    with pytest.raises(VisionError):
        await ScreenReader(grab=lambda: Image.new("RGB", (10, 10)), ocr=ocr).capture()


async def test_gagal_tangkap():
    def grab():
        raise OSError("terkunci")

    with pytest.raises(VisionError, match="tidak bisa ditangkap"):
        await ScreenReader(grab=grab).capture()


async def test_ocr_windows_sungguhan_menghitamkan_gambar_buatan():
    pytest.importorskip("winrt.windows.media.ocr")
    try:
        font = ImageFont.truetype("consola.ttf", 16)
    except OSError:
        pytest.skip("font tidak ada")
    image = Image.new("RGB", (900, 300), (255, 255, 255))
    draw = ImageDraw.Draw(image)
    for i, line in enumerate(["password: Rahasia#2026", "4539 1488 0343 6467", "PIN ATM 482913", "halo ini baris biasa saja"]):
        draw.text((40, 30 + i * 60), line, font=font, fill=(0, 0, 0))
    shot = await ScreenReader(grab=lambda: image, ocr=windows_ocr).capture()
    assert shot.hidden_lines == 3
    result = Image.open(io.BytesIO(shot.jpeg)).convert("L")
    dark = [float((np.asarray(result.crop((40, 30 + i * 60, 180, 46 + i * 60))) < 30).mean()) for i in range(4)]
    assert min(dark[:3]) > 0.9 and dark[3] < 0.4


# ── provider ────────────────────────────────────────────────
MESSAGES = [ChatMessage("system", "s"), ChatMessage("user", "lihat", image=b"JPEG")]
B64 = base64.b64encode(b"JPEG").decode()


async def test_bentuk_gambar_per_provider(client, net):
    net.add("POST", "/chat/completions", {"choices": [{"message": {"content": "ok"}}]})
    await OpenAICompatProvider(client=client, name="X", base_url="https://x.test/v1", model="m", api_key="k").chat(MESSAGES)
    body = net.calls[-1].body
    assert body["messages"][0]["content"] == "s"
    assert body["messages"][1]["content"][1] == {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{B64}"}}


def test_bentuk_gambar_gemini():
    assert _parts(MESSAGES[1])[1] == {"inline_data": {"mime_type": "image/jpeg", "data": B64}}
    assert _parts(MESSAGES[0]) == [{"text": "s"}]


def test_pola_model_vision():
    assert all(_VISION_MODEL.search(m) for m in ("llava:7b", "qwen2.5vl:3b", "llama3.2-vision", "gemma3:4b", "moondream"))
    assert not any(_VISION_MODEL.search(m) for m in ("qwen2.5:3b", "llama3.1:8b", "mistral"))


# ── lewat server ────────────────────────────────────────────
class FakeScreen:
    def __init__(self, hidden=0, error=None):
        self.hidden, self.error, self.captures = hidden, error, 0

    async def capture(self, around):
        async with around():
            self.captures += 1
        if self.error:
            raise VisionError(self.error)
        return Shot(b"GAMBAR", self.hidden)


def chat(services, texts, screen):
    services.screen = screen
    ws, c = open_role(TestClient(create_app(TOKEN, services)), "ui")
    replies, notices = [], []
    try:
        for text in texts:
            c.send_json({"type": "user_message", "text": text})
            for _ in range(60):
                m = c.receive_json()
                if m["type"] == "notice":
                    notices.append(m["text"])
                if m["type"] == "message" and m["role"] == "assistant":
                    replies.append(m["text"])
                    break
    finally:
        ws.__exit__(None, None, None)
    return replies, notices


def sent(net):
    return [c.body["messages"] for c in net.calls_to("/api/chat")]


def test_gambar_dikirim_sekali_dan_tidak_masuk_riwayat(services, net, settings):
    ollama_ok(net, reply="Ada galat di baris 42.", models=(("llava:7b", 2 * GIB),))
    settings.update({"ollama_model": "llava:7b"})
    screen = FakeScreen(hidden=2)
    replies, notices = chat(services, ["lihat layarku", "terima kasih, apa lagi?"], screen)
    first, second = sent(net)
    assert screen.captures == 1 and replies[0] == "Ada galat di baris 42."
    assert "<aksi>" not in first[0]["content"] and "<aksi>" in second[0]["content"]  # isi layar tidak bisa memicu aksi
    assert first[-1]["images"] == [base64.b64encode(b"GAMBAR").decode()]
    assert not any("images" in m for m in second) and any("[melihat layar]" in m["content"] for m in second)
    assert "Mengambil 1 cuplikan layar..." in notices and any("2 baris" in n for n in notices)
    assert all(b"GAMBAR" not in m.content.encode() for m in services.router.history)


def test_model_tanpa_vision_tidak_menerima_gambar(services, net):
    ollama_ok(net, reply="x")
    replies, _ = chat(services, ["lihat layarku"], FakeScreen())
    assert "tidak bisa melihat gambar" in replies[0] and sent(net) == []


def test_tanpa_otak_ai_layar_tidak_diambil(services):
    screen = FakeScreen()
    replies, _ = chat(services, ["lihat layarku"], screen)
    assert screen.captures == 0 and "tidak kuambil" in replies[0]


def test_gagal_memeriksa_layar_tidak_memanggil_ai(services, net):
    ollama_ok(net, reply="x")
    replies, _ = chat(services, ["lihat layarku"], FakeScreen(error="Layar tidak bisa diperiksa."))
    assert replies == ["Layar tidak bisa diperiksa."] and sent(net) == []


def test_obrolan_biasa_tidak_mengambil_layar(services, net):
    ollama_ok(net, reply="Halo.")
    screen = FakeScreen()
    chat(services, ["jelaskan apa itu layar sentuh"], screen)
    assert screen.captures == 0 and "images" not in sent(net)[0][-1]


def test_model_diberi_tahu_cara_meminta_layar(services, net, settings):
    ollama_ok(net, reply="Ada.", models=(("llava:7b", 2 * GIB),))
    settings.update({"ollama_model": "llava:7b"})
    chat(services, ["kamu punya mata?", "lihat layarku"], FakeScreen())
    normal, vision = sent(net)
    assert "bilang \"lihat layarku\"" in normal[0]["content"] and "lihat layarku\"." not in vision[0]["content"]


def test_tanpa_pembaca_layar_tidak_disebut(services, net):
    ollama_ok(net, reply="x")
    chat(services, ["kamu punya mata?"], None)
    assert "melihat layar" not in sent(net)[0][0]["content"]


def test_notch_dibuat_tembus_hanya_selama_menangkap(services, net, settings):
    ollama_ok(net, reply="Ada.", models=(("llava:7b", 2 * GIB),))
    settings.update({"ollama_model": "llava:7b"})
    seen = []

    class Screen(FakeScreen):
        async def capture(self, around):
            async with around():
                seen.append("tangkap")
            return Shot(b"G", 0)

    services.screen = Screen()
    ws, notch = open_role(TestClient(create_app(TOKEN, services)), "notch")
    try:
        notch.send_json({"type": "user_message", "text": "lihat layarku"})
        for _ in range(80):
            m = notch.receive_json()
            if m["type"] == "action_request":
                seen.append((m["action"], m["args"]["on"]))
                notch.send_json({"type": "action_result", "id": m["id"], "ok": True, "data": {}})
            if m["type"] == "message" and m["role"] == "assistant":
                break
    finally:
        ws.__exit__(None, None, None)
    assert seen == [("screen.exclude", True), "tangkap", ("screen.exclude", False)]


async def test_tangkapan_dibungkus_dan_pemulihan_jalan_walau_gagal():
    events = []

    @contextlib.asynccontextmanager
    async def around():
        events.append("mulai")
        try:
            yield
        finally:
            events.append("selesai")

    def grab():
        raise OSError("x")

    with pytest.raises(VisionError):
        await ScreenReader(grab=grab).capture(around)
    assert events == ["mulai", "selesai"]
