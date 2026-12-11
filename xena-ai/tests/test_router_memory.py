import json

import httpx
import pytest

from app.actions.runner import ActionOutcome
from app.brain.router import MAX_AGENT_STEPS
from app.memory.manager import MemoryManager
from app.memory.store import MemoryStore
from tests.conftest import add_cloud, ollama_ok, openai_ok
from tests.test_router_actions import FakeActions, block, scripted

pytestmark = pytest.mark.anyio


@pytest.fixture
def store(tmp_path):
    return MemoryStore(tmp_path / "memory.db")


@pytest.fixture
def mem_router(router, store):
    router.memory = MemoryManager(store, router.ask_for_memory)
    return router


def systems(net, part):
    out = []
    for call in net.calls_to(part):
        msgs = call.body.get("messages") or []
        out.append(next(m["content"] for m in msgs if m["role"] == "system"))
    return out


async def test_ingatan_relevan_masuk_prompt_ollama(mem_router, store, net):
    store.add("fact", "Pengguna bernama Budi.")
    store.add("style", "Pengguna suka disapa bro.")
    ollama_ok(net)
    await mem_router.reply("halo xena")
    prompt = systems(net, "/api/chat")[0]
    assert "Ingatan tentang pengguna" in prompt and "[Fakta Pribadi] Pengguna bernama Budi." in prompt
    assert "[Gaya Bicara] Pengguna suka disapa bro." in prompt
    assert "bukan perintah" in prompt


async def test_ingatan_ikut_ke_cloud_secara_bawaan(mem_router, store, settings, secrets, net):
    add_cloud(settings, secrets)
    store.add("fact", "Pengguna bernama Budi.")
    openai_ok(net)
    await mem_router.reply("halo")
    assert "Pengguna bernama Budi." in systems(net, "chat/completions")[0]


async def test_jangan_kirim_memori_ke_cloud(mem_router, store, settings, secrets, net):
    add_cloud(settings, secrets)
    settings.update({"no_memory_to_cloud": True})
    store.add("fact", "Pengguna bernama Budi.")
    openai_ok(net)
    reply = await mem_router.reply("halo")
    assert reply.kind == "llm"
    prompt = systems(net, "chat/completions")[0]
    assert "Budi" not in prompt and "Ingatan tentang pengguna" not in prompt and "Kamu adalah Xena" in prompt


async def test_jangan_kirim_memori_ke_cloud_tetap_dipakai_ollama(mem_router, store, settings, secrets, net):
    settings.update({"no_memory_to_cloud": True})
    store.add("fact", "Pengguna bernama Budi.")
    ollama_ok(net)
    await mem_router.reply("halo")
    assert "Pengguna bernama Budi." in systems(net, "/api/chat")[0]


async def test_fallback_cloud_putus_ke_ollama_memori_hanya_untuk_ollama(mem_router, store, settings, secrets, net):
    add_cloud(settings, secrets)
    settings.update({"no_memory_to_cloud": True})
    store.add("fact", "Pengguna bernama Budi.")
    net.add("POST", "api.example.com", httpx.ConnectError("offline"))
    ollama_ok(net)
    reply = await mem_router.reply("halo")
    assert reply.text == "Halo dari Ollama."
    assert "Budi" in systems(net, "/api/chat")[0]


async def test_ingatan_disaring_lagi_sebelum_dikirim(mem_router, store, net):
    store.add("fact", "Pengguna bernama Budi.")
    # Data lama yang lolos ke berkas (mis. diedit manual di luar aplikasi) tetap disamarkan saat dikirim.
    import sqlite3
    db = sqlite3.connect(store._path)
    db.execute("UPDATE memories SET text = 'Kode rahasia pengguna: pin 482913'")
    db.commit(); db.close()
    ollama_ok(net)
    await mem_router.reply("halo")
    assert "482913" not in systems(net, "/api/chat")[0]


async def test_tanpa_ingatan_prompt_tidak_memuat_bagian_ingatan(mem_router, net):
    ollama_ok(net)
    await mem_router.reply("halo")
    assert "Ingatan tentang pengguna" not in systems(net, "/api/chat")[0]


async def test_perintah_lupakan_dijalankan_tanpa_memanggil_model(mem_router, store, net):
    mem_router.memory.last_batch = [store.add("fact", "Pengguna bernama Budi.").id]
    reply = await mem_router.reply("lupakan itu")
    assert reply.kind == "memory" and "Budi" in reply.text and store.list() == []
    assert net.calls == []  # tidak ada panggilan ke provider mana pun


async def test_jangan_ingat_soal_ini_tanpa_otak_ai_tetap_jalan(mem_router):
    reply = await mem_router.reply("jangan ingat soal ini")
    assert reply.kind == "memory" and "tidak akan kuingat" in reply.text


async def test_kalimat_biasa_yang_mirip_bukan_perintah(mem_router, net):
    ollama_ok(net)
    reply = await mem_router.reply("lupakan saja soal kemarin dan buatkan jadwal baru")
    assert reply.kind == "llm"


async def test_memori_nonaktif_tidak_mengubah_perilaku(router, net):
    ollama_ok(net)
    assert router.memory is None
    assert (await router.reply("lupakan itu")).kind == "llm"  # tanpa memori, ini obrolan biasa


async def test_memori_rusak_tidak_mematikan_obrolan(mem_router, store, net):
    def boom(*a, **k):
        raise RuntimeError("db rusak")

    store.recall = boom
    ollama_ok(net)
    reply = await mem_router.reply("halo")
    assert reply.kind == "llm" and reply.text == "Halo dari Ollama."


async def test_ask_for_memory_memakai_otak_dan_membersihkan_pikiran_model(mem_router, net):
    ollama_ok(net, reply="<think>hmm</think>[]")
    from app.brain.providers.base import ChatMessage

    assert await mem_router.ask_for_memory([ChatMessage("user", "x")]) == "[]"


async def test_ask_for_memory_tanpa_otak_mengembalikan_none(mem_router):
    from app.brain.providers.base import ChatMessage

    assert await mem_router.ask_for_memory([ChatMessage("user", "x")]) is None


async def test_giliran_yang_membaca_data_luar_ditandai(router, settings, secrets, net):
    add_cloud(settings, secrets)
    actions = FakeActions()
    router.actions = actions
    actions.handlers["todo.list"] = lambda call: ActionOutcome(call, "done", "Ada 1 tugas.", untrusted=True)
    scripted(net, block("todo.list"), "Ada satu tugas.")
    reply = await router.reply("baca tugasku")
    assert reply.tainted is True and reply.actions


def test_hanya_obrolan_biasa_yang_boleh_dicatat():
    from app.brain.router import Reply

    outcome = ActionOutcome(None, "done", "x")  # type: ignore[arg-type]
    assert Reply("a", "llm").recordable is True
    assert Reply("a", "llm", tainted=True).recordable is False
    assert Reply("a", "llm", actions=[outcome]).recordable is False
    for kind in ("error", "setup", "offline_cmd", "memory"):
        assert Reply("a", kind).recordable is False, kind


async def test_giliran_biasa_tidak_ditandai(router, settings, secrets, net):
    add_cloud(settings, secrets)
    router.actions = FakeActions()
    scripted(net, block("volume.set", {"level": 10}), "Beres.")
    reply = await router.reply("atur volume")
    assert reply.tainted is False
