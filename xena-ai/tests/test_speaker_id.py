"""Voiceprint: potong hening, ambang, penyimpanan, unduh model dengan pemeriksaan sidik jari, dan verifikasi."""
import hashlib
import json

import httpx
import numpy as np
import pytest

from app.voice import speaker_id as sid
from app.voice.speaker_id import (
    CONSISTENT, MAX_SAMPLES, MIN_SAMPLES, MODEL_NAME, MSG_NOT_YOU, MSG_TOO_SHORT_TO_VERIFY, SpeakerError, SpeakerModel,
    Voiceprint, VoiceprintStore, effective_threshold, model_path, similarity, speech_only, speech_seconds, suggest_threshold,
)

pytestmark = pytest.mark.anyio


def tone(seconds, freq=200.0, amp=0.3, rate=16000):
    t = np.arange(int(seconds * rate)) / rate
    return (np.sin(2 * np.pi * freq * t) * amp).astype(np.float32)


def silence(seconds, rate=16000):
    return np.zeros(int(seconds * rate), dtype=np.float32)


def vec(*values):
    v = np.zeros(8, dtype=np.float32)
    v[: len(values)] = values
    return v / np.linalg.norm(v)


# ── potong hening ───────────────────────────────────────────
def test_hening_dibuang_dan_suara_dipertahankan():
    audio = np.concatenate([silence(1.0), tone(1.0), silence(1.0)])
    voiced = speech_only(audio)
    assert 0.95 < len(voiced) / 16000 < 1.15 and abs(voiced).max() > 0.25


def test_rekaman_hening_tidak_punya_suara():
    assert len(speech_only(silence(2))) == 0 and len(speech_only(tone(2, amp=0.001))) == 0
    assert len(speech_only(tone(0.01))) == 0  # lebih pendek dari satu bingkai


def test_speech_seconds():
    assert abs(speech_seconds(tone(2.0)) - 2.0) < 0.05


# ── ambang ──────────────────────────────────────────────────
def test_ambang_mengikuti_konsistensi_sampel_dalam_batas():
    assert suggest_threshold([vec(1), vec(1), vec(1)]) == 0.55  # sangat konsisten: dibatasi atas
    assert suggest_threshold([vec(1), vec(0, 1), vec(1)]) == 0.35  # sangat bervariasi: dibatasi bawah
    mid = suggest_threshold([vec(1), vec(0.65, 0.76), vec(1)])
    assert 0.4 < mid < 0.5
    assert 0.35 <= suggest_threshold([vec(1)]) <= 0.55


def test_tingkat_ketat_menggeser_ambang():
    assert effective_threshold(0.45, "longgar") < effective_threshold(0.45, "normal") < effective_threshold(0.45, "ketat")
    assert effective_threshold(0.45, "aneh") == 0.45
    assert effective_threshold(0.2, "longgar") >= 0.2 and effective_threshold(0.75, "ketat") <= 0.75


def test_kemiripan():
    assert similarity(vec(1), vec(1)) == pytest.approx(1.0) and similarity(vec(1), vec(0, 1)) == pytest.approx(0.0)


# ── penyimpanan ─────────────────────────────────────────────
def test_simpan_muat_dan_hapus_permanen(tmp_path):
    store = VoiceprintStore(tmp_path)
    assert store.load() is None and not store.exists
    samples = [vec(1, 0.1), vec(1, 0.2), vec(1, 0.15)]
    threshold = store.save(samples)
    mean, base = store.load()
    assert base == threshold and similarity(mean, vec(1, 0.15)) > 0.999
    assert (tmp_path / "voiceprint.npy").exists() and json.loads((tmp_path / "voiceprint.json").read_text())["model"] == MODEL_NAME
    store.delete()
    assert not (tmp_path / "voiceprint.npy").exists() and not (tmp_path / "voiceprint.json").exists() and store.load() is None
    store.delete()  # kedua kalinya aman


@pytest.mark.parametrize("break_it", ["npy", "json", "model", "shape"])
def test_berkas_rusak_atau_model_lain_dianggap_belum_ada(tmp_path, break_it):
    store = VoiceprintStore(tmp_path)
    store.save([vec(1), vec(1), vec(1)])
    if break_it == "npy":
        (tmp_path / "voiceprint.npy").write_bytes(b"rusak")
    elif break_it == "json":
        (tmp_path / "voiceprint.json").write_text("{", encoding="utf-8")
    elif break_it == "model":
        meta = json.loads((tmp_path / "voiceprint.json").read_text())
        meta["model"] = "model-lain.onnx"  # sidik suara dari model berbeda tidak bisa dibandingkan
        (tmp_path / "voiceprint.json").write_text(json.dumps(meta))
    else:
        np.save(tmp_path / "voiceprint.npy", vec(1))
    assert store.load() is None


def test_penyimpanan_tidak_memakai_pickle(tmp_path):
    store = VoiceprintStore(tmp_path)
    np.save(tmp_path / "voiceprint.npy", np.array([{"x": 1}], dtype=object), allow_pickle=True)
    (tmp_path / "voiceprint.json").write_text(json.dumps({"model": MODEL_NAME, "threshold": 0.4}))
    assert store.load() is None  # berkas berisi objek pickle ditolak, tidak dijalankan


# ── model: unduh + periksa sidik jari ───────────────────────
DATA = b"isi-model-palsu" * 100


def model(tmp_path, content=DATA, status=200, sha=None, statuses=None, loader=None, exc=None):
    calls = []

    def handler(request):
        calls.append(str(request.url))
        if exc:
            raise exc
        return httpx.Response(status, content=content)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))

    async def on_status():
        if statuses is not None:
            statuses.append(m.state)

    m = SpeakerModel(client, root=tmp_path, url="https://contoh.com/m.onnx", sha256=sha or hashlib.sha256(DATA).hexdigest(),
                     loader=loader or (lambda p: "ekstraktor"), on_status=on_status)
    return m, calls


async def test_unduh_sekali_lalu_dimuat(tmp_path):
    states = []
    m, calls = model(tmp_path, statuses=states)
    assert not m.downloaded
    await m.ensure_ready()
    await m.ensure_ready()
    assert states == ["downloading", "loading", "ready"] and calls == ["https://contoh.com/m.onnx"]
    assert m.downloaded and m.path == model_path(tmp_path) and m.path.read_bytes() == DATA
    assert not list(m.path.parent.glob("*.part"))


async def test_sidik_jari_tidak_cocok_ditolak_dan_tidak_disimpan(tmp_path):
    m, _ = model(tmp_path, content=b"isi lain (dimanipulasi)")
    with pytest.raises(SpeakerError, match="sidik jari"):
        await m.ensure_ready()
    assert m.state == "error" and not m.downloaded and not list(model_path(tmp_path).parent.glob("*"))


@pytest.mark.parametrize(("kw", "contains"), [({"status": 404}, "kode 404"), ({"exc": httpx.ConnectError("x")}, "internet")])
async def test_unduh_gagal(tmp_path, kw, contains):
    m, _ = model(tmp_path, **kw)
    with pytest.raises(SpeakerError, match=contains):
        await m.ensure_ready()
    assert m.state == "error" and contains in m.error and not m.downloaded


async def test_model_gagal_dimuat(tmp_path):
    def boom(path):
        raise RuntimeError("onnx rusak")

    m, _ = model(tmp_path, loader=boom)
    with pytest.raises(SpeakerError, match="gagal dimuat"):
        await m.ensure_ready()
    assert m.state == "error"


# ── verifikasi dan pendaftaran ──────────────────────────────
class FakeModel:
    """Sidik suara ditentukan oleh nada dominan: 200 Hz = 'aku', 900 Hz = 'orang lain'."""

    state, error, downloaded = "ready", None, True

    def __init__(self, fail=None):
        self.fail, self.embedded = fail, []

    async def embed(self, audio):
        if self.fail:
            raise self.fail
        self.embedded.append(len(audio))
        spectrum = np.abs(np.fft.rfft(audio[:8000]))
        return vec(1, 0.05) if np.argmax(spectrum) * 2 < 500 else vec(0, 1)


def voiceprint(tmp_path, strictness="normal", fail=None):
    vp = Voiceprint(FakeModel(fail), VoiceprintStore(tmp_path), get_strictness=lambda: strictness)
    return vp


async def enroll(vp, n=3):
    for _ in range(n):
        await vp.add_sample(tone(2.0, 200))
    vp.save()


async def test_belum_ada_voiceprint_semua_diterima(tmp_path):
    v = await voiceprint(tmp_path).verify(tone(2.0, 900))
    assert v.ok and v.score is None


async def test_suaraku_diterima_suara_lain_ditolak(tmp_path):
    vp = voiceprint(tmp_path)
    await enroll(vp)
    mine = await vp.verify(tone(2.0, 210))
    assert mine.ok and mine.score > 0.9 and vp.last_ok is True and vp.threshold is not None
    other = await vp.verify(tone(2.0, 900))
    assert not other.ok and other.message == MSG_NOT_YOU and vp.last_ok is False and vp.last_score < 0.2


async def test_ucapan_terlalu_pendek_ditolak_tanpa_memanggil_model(tmp_path):
    vp = voiceprint(tmp_path)
    await enroll(vp)
    before = len(vp.model.embedded)
    v = await vp.verify(np.concatenate([silence(1), tone(0.4), silence(1)]))
    assert not v.ok and v.message == MSG_TOO_SHORT_TO_VERIFY and len(vp.model.embedded) == before


async def test_model_gagal_berarti_ditolak_bukan_diloloskan(tmp_path):
    vp = voiceprint(tmp_path)
    await enroll(vp)
    vp.model.fail = SpeakerError("Model voiceprint gagal dimuat.")
    v = await vp.verify(tone(2.0, 200))
    assert not v.ok and "tidak bisa diperiksa" in v.message and "Hanya suaraku" in v.message


async def test_sampel_pendaftaran_pendek_beda_dan_penuh_ditolak(tmp_path):
    vp = voiceprint(tmp_path)
    with pytest.raises(SpeakerError, match="terlalu pendek"):
        await vp.add_sample(np.concatenate([tone(1.0), silence(2)]))
    await vp.add_sample(tone(2.0, 200))
    with pytest.raises(SpeakerError, match="terdengar berbeda"):
        await vp.add_sample(tone(2.0, 900))  # orang lain di tengah pendaftaran
    assert len(vp.pending) == 1
    for _ in range(MAX_SAMPLES - 1):
        await vp.add_sample(tone(2.0, 200))
    with pytest.raises(SpeakerError, match="Sudah 5 sampel"):
        await vp.add_sample(tone(2.0, 200))
    assert CONSISTENT < 0.5


async def test_simpan_butuh_minimal_tiga_dan_reset_serta_hapus(tmp_path):
    vp = voiceprint(tmp_path)
    for _ in range(MIN_SAMPLES - 1):
        await vp.add_sample(tone(2.0))
    with pytest.raises(SpeakerError, match="minimal 3"):
        vp.save()
    vp.reset()
    assert vp.pending == []
    await enroll(vp)
    assert vp.store.exists and vp.pending == []
    vp.delete()
    assert not vp.store.exists and vp.last_score is None


async def test_tingkat_ketat_mempengaruhi_keputusan(tmp_path):
    vp = voiceprint(tmp_path)
    await enroll(vp)
    base = vp.store.load()[1]
    assert Voiceprint(vp.model, vp.store, get_strictness=lambda: "ketat").threshold > base > Voiceprint(
        vp.model, vp.store, get_strictness=lambda: "longgar").threshold
