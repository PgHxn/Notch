import asyncio
from pathlib import Path

import numpy as np
import pytest

from app.voice import stt
from app.voice.stt import DEFAULT_MODEL, INITIAL_PROMPT, Transcriber, is_downloaded

pytestmark = pytest.mark.anyio


class Seg:
    def __init__(self, text):
        self.text = text


class FakeModel:
    def __init__(self, texts):
        self.texts, self.calls = texts, []

    def transcribe(self, audio, **kw):
        self.calls.append((audio, kw))
        return iter([Seg(t) for t in self.texts]), None


def fake_download(root, name):
    snap = root / f"models--Systran--faster-whisper-{name}" / "snapshots" / "abc123"
    snap.mkdir(parents=True)
    (snap / "model.bin").write_bytes(b"x")


def make(tmp_path, texts=("halo xena",), **kw):
    model = FakeModel(list(texts))
    loads = []

    def loader(name, root):
        loads.append((name, root))
        return model

    states = []
    t = Transcriber(kw.pop("name", "base"), root=tmp_path, loader=loader, on_status=None, **kw)

    async def on_status():
        states.append(t.state)

    t._on_status = on_status
    return t, model, loads, states


def test_is_downloaded(tmp_path):
    assert not is_downloaded("base", tmp_path)
    fake_download(tmp_path, "base")
    assert is_downloaded("base", tmp_path) and not is_downloaded("tiny", tmp_path)


async def test_belum_diunduh_maka_status_downloading_lalu_siap(tmp_path):
    t, _, loads, states = make(tmp_path)
    assert t.state == "idle" and not t.downloaded
    await t.ensure_ready()
    assert states == ["downloading", "ready"] and t.state == "ready" and loads == [("base", tmp_path)]


async def test_sudah_diunduh_maka_status_loading(tmp_path):
    fake_download(tmp_path, "base")
    t, _, _, states = make(tmp_path)
    await t.ensure_ready()
    assert states == ["loading", "ready"]


async def test_ensure_ready_idempoten_dan_aman_bersamaan(tmp_path):
    t, _, loads, _ = make(tmp_path)
    await asyncio.gather(t.ensure_ready(), t.ensure_ready(), t.ensure_ready())
    await t.ensure_ready()
    assert len(loads) == 1


async def test_gagal_memuat_menghasilkan_pesan_dan_boleh_dicoba_lagi(tmp_path):
    calls = {"n": 0}

    def loader(name, root):
        calls["n"] += 1
        if calls["n"] == 1:
            raise OSError("Cannot connect to huggingface.co")
        return FakeModel(["ok"])

    t = Transcriber(root=tmp_path, loader=loader)
    with pytest.raises(OSError):
        await t.ensure_ready()
    assert t.state == "error" and "tidak bisa terhubung ke internet" in t.error
    await t.ensure_ready()  # percobaan kedua berhasil
    assert t.state == "ready" and t.error is None


@pytest.mark.parametrize(("error", "contains"), [("out of memory", "RAM tidak cukup"), ("aneh sekali", "gagal dimuat")])
async def test_pesan_galat_lain(tmp_path, error, contains):
    def loader(name, root):
        raise RuntimeError(error)

    t = Transcriber(root=tmp_path, loader=loader)
    with pytest.raises(RuntimeError):
        await t.ensure_ready()
    assert contains in t.error


async def test_transcribe_menyambung_segmen_dan_memakai_bahasa_indonesia(tmp_path):
    t, model, _, _ = make(tmp_path, texts=(" atur volume ", "ke tiga puluh "))
    audio = np.zeros(16000, dtype=np.float32)
    assert await t.transcribe(audio) == "atur volume ke tiga puluh"
    _, kw = model.calls[0]
    assert kw["language"] == "id" and kw["vad_filter"] is True and kw["initial_prompt"] == INITIAL_PROMPT
    assert kw["condition_on_previous_text"] is False and "Xena" in INITIAL_PROMPT and kw["beam_size"] == 5


async def test_transcribe_memuat_model_otomatis(tmp_path):
    t, _, loads, _ = make(tmp_path)
    await t.transcribe(np.zeros(100, dtype=np.float32))
    assert len(loads) == 1


@pytest.mark.parametrize(
    "hallucination", ["Terima kasih telah menonton!", "Thanks for watching", "Subtitle by Amara.org", "Sampai jumpa di video berikutnya"]
)
async def test_kalimat_khayalan_whisper_dibuang(tmp_path, hallucination):
    t, _, _, _ = make(tmp_path, texts=(hallucination,))
    assert await t.transcribe(np.zeros(100, dtype=np.float32)) == ""


async def test_ucapan_biasa_yang_mirip_tidak_dibuang(tmp_path):
    t, _, _, _ = make(tmp_path, texts=("terima kasih ya xena",))
    assert await t.transcribe(np.zeros(100, dtype=np.float32)) == "terima kasih ya xena"


async def test_tanpa_ucapan_menghasilkan_kosong(tmp_path):
    t, _, _, _ = make(tmp_path, texts=())
    assert await t.transcribe(np.zeros(100, dtype=np.float32)) == ""


def test_nama_model_tidak_dikenal_jatuh_ke_bawaan(tmp_path):
    assert Transcriber("raksasa", root=tmp_path).name == DEFAULT_MODEL
    assert Transcriber("small", root=tmp_path).name == "small"


def test_folder_model_ada_di_data_pengguna(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    path = stt.models_dir()
    assert path == Path(tmp_path) / "WindowsIsland" / "xena" / "models" and path.is_dir()
