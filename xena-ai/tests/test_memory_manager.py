import asyncio
import json

import pytest

from app.memory.manager import MemoryManager
from app.memory.store import MemoryStore

pytestmark = pytest.mark.anyio


def js(*items):
    return json.dumps([{"category": c, "text": t} for c, t in items], ensure_ascii=False)


class Rig:
    def __init__(self, tmp_path, reply=None):
        self.store = MemoryStore(tmp_path / "memory.db")
        self.reply = reply
        self.asked: list = []
        self.changes = 0
        self.gate: asyncio.Event | None = None
        self.error: Exception | None = None
        self.mgr = MemoryManager(self.store, self._ask, self._changed)

    async def _ask(self, messages):
        self.asked.append(messages)
        if self.gate is not None:
            await self.gate.wait()
        if self.error:
            raise self.error
        return self.reply

    async def _changed(self):
        self.changes += 1

    async def record(self, user="nama saya Budi dan saya suka kopi", assistant="Salam kenal, Budi."):
        task = self.mgr.schedule(user, assistant)
        if task is not None:
            await asyncio.wait({task})
        return task


async def test_mencatat_di_latar_belakang_dan_memberi_tahu_perubahan(tmp_path):
    r = Rig(tmp_path, js(("fact", "Pengguna bernama Budi."), ("style", "Pengguna suka kopi.")))
    await r.record()
    assert [m.text for m in r.store.list()] == ["Pengguna suka kopi.", "Pengguna bernama Budi."]
    assert r.changes == 1 and len(r.mgr.last_batch) == 2
    assert r.asked[0][0].role == "system"


async def test_pesan_pendek_tidak_diekstraksi(tmp_path):
    r = Rig(tmp_path, js(("fact", "Pengguna bernama Budi.")))
    assert await r.record(user="oke") is None
    assert r.asked == [] and r.store.list() == []


async def test_hanya_satu_pencatatan_pada_satu_waktu(tmp_path):
    r = Rig(tmp_path, "[]")
    r.gate = asyncio.Event()
    first = r.mgr.schedule("nama saya Budi dan saya suka kopi", "ok")
    await asyncio.sleep(0)
    assert r.mgr.pending and r.mgr.schedule("pesan panjang kedua lagi ya", "ok") is None
    r.gate.set()
    await asyncio.wait({first})
    assert len(r.asked) == 1 and not r.mgr.pending


async def test_data_sensitif_dan_duplikat_dibuang(tmp_path):
    r = Rig(tmp_path, js(("fact", "PIN pengguna 482913"), ("fact", "Pengguna bernama Budi."), ("fact", "pengguna bernama budi.")))
    await r.record()
    assert [m.text for m in r.store.list()] == ["Pengguna bernama Budi."]


@pytest.mark.parametrize("reply", [None, "", "bukan json", "[]", '{"x":1}'])
async def test_jawaban_model_kosong_atau_rusak_tidak_mengubah_apa_apa(tmp_path, reply):
    r = Rig(tmp_path, reply)
    await r.record()
    assert r.store.list() == [] and r.changes == 0 and r.mgr.last_batch == []


async def test_error_model_tidak_merusak_apa_apa(tmp_path):
    r = Rig(tmp_path)
    r.error = RuntimeError("jaringan putus")
    task = await r.record()
    assert task.exception() is None and r.store.list() == []


async def test_lupakan_itu_menghapus_catatan_terakhir_lalu_habis(tmp_path):
    r = Rig(tmp_path, js(("fact", "Pengguna bernama Budi.")))
    await r.record()
    out = await r.mgr.forget_last()
    assert out == "Oke, kulupakan: Pengguna bernama Budi." and r.store.list() == [] and r.changes == 2
    assert "Belum ada yang baru" in await r.mgr.forget_last()


async def test_lupakan_hanya_yang_terakhir_dicatat(tmp_path):
    r = Rig(tmp_path, js(("fact", "Pengguna bernama Budi.")))
    await r.record()
    r.reply = js(("habit", "Pengguna kerja jam 8."))
    await r.record(user="aku mulai kerja jam delapan pagi")
    await r.mgr.forget_last()
    assert [m.text for m in r.store.list()] == ["Pengguna bernama Budi."]


async def test_pencatatan_kosong_tidak_menggeser_batch_terakhir(tmp_path):
    r = Rig(tmp_path, js(("fact", "Pengguna bernama Budi.")))
    await r.record()
    r.reply = "[]"
    await r.record(user="terima kasih banyak ya xena")
    assert "Budi" in await r.mgr.forget_last()


async def test_lupakan_membatalkan_pencatatan_yang_sedang_berjalan(tmp_path):
    r = Rig(tmp_path, js(("fact", "Pengguna bernama Budi.")))
    r.gate = asyncio.Event()
    r.mgr.schedule("nama saya Budi dan saya suka kopi", "ok")
    await asyncio.sleep(0)
    assert r.mgr.pending
    out = await r.mgr.forget_last()
    assert "tidak kucatat" in out and not r.mgr.pending
    r.gate.set()
    await asyncio.sleep(0.05)
    assert r.store.list() == []  # tidak ada yang masuk setelah dibatalkan


async def test_lupakan_tidak_menyentuh_ingatan_lama_atau_buatan_pengguna(tmp_path):
    r = Rig(tmp_path, js(("fact", "Pengguna bernama Budi.")))
    manual = r.store.add("fact", "Pengguna tinggal di Semarang.", source="user")
    await r.record()
    await r.mgr.forget_last()
    assert [m.id for m in r.store.list()] == [manual.id]


async def test_jangan_ingat_soal_ini(tmp_path):
    r = Rig(tmp_path, js(("fact", "Pengguna bernama Budi.")))
    await r.record()
    out = await r.mgr.run_command("dont_remember")
    assert out.startswith("Baik, soal itu tidak akan kuingat.") and "Budi" in out and r.store.list() == []
    assert await r.mgr.run_command("aneh") == "Perintah memori tidak dikenal."
