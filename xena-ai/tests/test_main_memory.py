"""Memori lewat WebSocket: Kelola Memori, pencatat otomatis setelah obrolan, dan perintah lupakan."""
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.memory.store import MemoryStore
from tests.conftest import GIB
from tests.test_main import TOKEN, open_ws, receive_until


@pytest.fixture
def store(tmp_path):
    return MemoryStore(tmp_path / "memory.db")


@pytest.fixture
def api(services, store):
    services.memory_store = store
    return TestClient(create_app(TOKEN, services))


def scripted_ollama(net, *replies):
    """Ollama palsu: tiap panggilan /api/chat mengambil balasan berikutnya."""
    queue = list(replies)
    net.add("GET", "/api/tags", {"models": [{"name": "qwen2.5:3b", "size": 2 * GIB}]})
    net.add("GET", "/api/ps", {"models": []})
    net.add("POST", "/api/chat", lambda r: httpx.Response(200, json={"message": {"role": "assistant", "content": queue.pop(0) if queue else "[]"}}))


def test_memory_get_awal_kosong(api):
    ws, c = open_ws(api)
    try:
        c.send_json({"type": "memory_get"})
        m = receive_until(c, "memory")
        assert m["items"] == [] and m["no_cloud"] is False and m["max_items"] > 0 and "fact" in m["labels"]
    finally:
        ws.__exit__(None, None, None)


def test_ubah_hapus_dan_tandai_dilihat_disiarkan_ke_semua_jendela(api, store):
    a = store.add("fact", "Pengguna bernama Budi.")
    b = store.add("habit", "Pengguna kerja jam 8.")
    ws1, c1 = open_ws(api)
    ws2, c2 = open_ws(api)
    try:
        c1.send_json({"type": "memory_update", "id": a.id, "text": "Pengguna bernama Budi Santoso."})
        for c in (c1, c2):
            texts = {i["text"] for i in receive_until(c, "memory")["items"]}
            assert "Pengguna bernama Budi Santoso." in texts and "Pengguna kerja jam 8." in texts
        c1.send_json({"type": "memory_delete", "id": b.id})
        for c in (c1, c2):
            assert [i["id"] for i in receive_until(c, "memory")["items"]] == [a.id]
        c1.send_json({"type": "memory_seen"})
        c1.send_json({"type": "memory_get"})
        assert receive_until(c1, "memory")["items"][0]["is_new"] is False
    finally:
        ws2.__exit__(None, None, None)
        ws1.__exit__(None, None, None)


def test_hapus_kategori_dan_semua(api, store):
    store.add("fact", "Pengguna bernama Budi.")
    store.add("style", "Pengguna suka disapa bro.")
    store.add("style", "Pengguna suka bahasa santai.")
    ws, c = open_ws(api)
    try:
        c.send_json({"type": "memory_delete_category", "category": "style"})
        assert [i["category"] for i in receive_until(c, "memory")["items"]] == ["fact"]
        c.send_json({"type": "memory_delete_all"})
        assert receive_until(c, "memory")["items"] == [] and store.list() == []
    finally:
        ws.__exit__(None, None, None)


@pytest.mark.parametrize(
    ("msg", "context"),
    [
        ({"type": "memory_update", "id": 999, "text": "Teks yang valid."}, "memory_update"),
        ({"type": "memory_update", "id": 1, "text": "PIN saya 482913"}, "memory_update"),
        ({"type": "memory_delete_category", "category": "lain"}, "memory_delete"),
    ],
)
def test_aksi_tidak_valid_menghasilkan_error_dan_tidak_menghapus(api, store, msg, context):
    store.add("fact", "Pengguna bernama Budi.")
    ws, c = open_ws(api)
    try:
        c.send_json(msg)
        err = receive_until(c, "error")
        assert err["context"] == context and err["message"]
        assert len(store.list()) == 1
    finally:
        ws.__exit__(None, None, None)


def test_hapus_item_yang_tidak_ada_tidak_error(api):
    ws, c = open_ws(api)
    try:
        c.send_json({"type": "memory_delete", "id": 12345})
        assert receive_until(c, "memory")["items"] == []
    finally:
        ws.__exit__(None, None, None)


def test_opsi_jangan_kirim_memori_ke_cloud_disiarkan(api, settings):
    ws, c = open_ws(api)
    try:
        c.send_json({"type": "settings_update", "values": {"no_memory_to_cloud": True}})
        assert receive_until(c, "settings")["no_memory_to_cloud"] is True
        assert receive_until(c, "memory")["no_cloud"] is True
        assert settings.settings.no_memory_to_cloud is True
    finally:
        ws.__exit__(None, None, None)


def test_obrolan_dicatat_otomatis_di_latar_belakang(api, store, net):
    scripted_ollama(net, "Salam kenal, Budi.", json.dumps([{"category": "fact", "text": "Pengguna bernama Budi."}]))
    ws, c = open_ws(api)
    try:
        c.send_json({"type": "user_message", "text": "halo, namaku Budi dan aku suka kopi"})
        assert receive_until(c, "message")["text"] == "Salam kenal, Budi."
        m = receive_until(c, "memory", limit=20)
        assert [i["text"] for i in m["items"]] == ["Pengguna bernama Budi."] and m["items"][0]["is_new"] is True
        assert [x.text for x in store.list()] == ["Pengguna bernama Budi."]
    finally:
        ws.__exit__(None, None, None)


def test_ingatan_dipakai_di_obrolan_berikutnya_dan_lupakan_itu(api, store, net):
    scripted_ollama(net, "Salam kenal.", json.dumps([{"category": "fact", "text": "Pengguna bernama Budi."}]), "Halo Budi!")
    ws, c = open_ws(api)
    try:
        c.send_json({"type": "user_message", "text": "halo, namaku Budi dan aku suka kopi"})
        receive_until(c, "message")
        receive_until(c, "memory", limit=20)
        c.send_json({"type": "user_message", "text": "siapa namaku?"})
        receive_until(c, "message")
        calls = net.calls_to("/api/chat")
        last_chat = next(x for x in reversed(calls) if "Pengguna bernama Budi." in json.dumps(x.body))
        assert last_chat is not None  # ingatan terkirim sebagai konteks
        c.send_json({"type": "user_message", "text": "lupakan itu"})
        reply = receive_until(c, "message", limit=30)
        assert reply["role"] == "assistant"
    finally:
        ws.__exit__(None, None, None)


def test_perintah_lupakan_menghapus_dan_memberi_tahu(api, store, net):
    scripted_ollama(net, "Siap.", json.dumps([{"category": "style", "text": "Pengguna suka disapa bro."}]))
    ws, c = open_ws(api)
    try:
        c.send_json({"type": "user_message", "text": "panggil aku bro ya, aku suka gaya santai"})
        receive_until(c, "message")
        receive_until(c, "memory", limit=20)
        before = len(net.calls_to("/api/chat"))
        c.send_json({"type": "user_message", "text": "hapus yang tadi kamu catat"})
        out = receive_until(c, "message", limit=30)
        assert "kulupakan" in out["text"] and "bro" in out["text"]
        assert store.list() == [] and len(net.calls_to("/api/chat")) == before  # tanpa panggilan model
    finally:
        ws.__exit__(None, None, None)


def test_giliran_dengan_aksi_atau_error_tidak_dicatat(api, store, net):
    ws, c = open_ws(api)  # tanpa otak AI: balasan 'setup', bukan 'llm'
    try:
        c.send_json({"type": "user_message", "text": "halo, namaku Budi dan aku suka kopi"})
        receive_until(c, "message")
        c.send_json({"type": "ping"})
        assert receive_until(c, "pong")
        assert store.list() == []
    finally:
        ws.__exit__(None, None, None)


def test_tanpa_penyimpanan_memori_fitur_nonaktif(services):
    services.memory_store = None
    ws, c = open_ws(TestClient(create_app(TOKEN, services)))
    try:
        c.send_json({"type": "memory_get"})
        assert receive_until(c, "memory")["items"] == []
        c.send_json({"type": "memory_delete_all"})
        assert "tidak aktif" in receive_until(c, "error")["message"]
    finally:
        ws.__exit__(None, None, None)
