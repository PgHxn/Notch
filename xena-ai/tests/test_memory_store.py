import sqlite3
from pathlib import Path

import pytest

from app.memory import store as store_mod
from app.memory.store import CATEGORIES, MAX_TEXT, MemoryError_, MemoryStore, clean_text, is_sensitive


@pytest.fixture
def store(tmp_path):
    return MemoryStore(tmp_path / "memory.db")


def test_tambah_dan_daftar_terbaru_dulu(store):
    a = store.add("fact", "Pengguna bernama Budi.")
    b = store.add("habit", "Pengguna mulai kerja jam 8 pagi.")
    assert a.is_new and a.source == "auto" and a.category == "fact"
    assert [m.id for m in store.list()] == [b.id, a.id]
    assert [m.text for m in store.list("fact")] == ["Pengguna bernama Budi."]


def test_empat_kategori(store):
    for cat in CATEGORIES:
        assert store.add(cat, f"Ingatan untuk {cat}.")
    assert {m.category for m in store.list()} == set(CATEGORIES)
    with pytest.raises(MemoryError_, match="Kategori"):
        store.add("rahasia", "Pengguna suka kopi.")


def test_teks_sama_tidak_disimpan_dua_kali(store):
    assert store.add("fact", "Pengguna suka kopi.")
    assert store.add("fact", "  pengguna   SUKA kopi. ") is None
    assert store.add("habit", "Pengguna suka kopi.") is None  # lintas kategori juga
    assert len(store.list()) == 1


def test_penyimpanan_penuh(store, monkeypatch):
    monkeypatch.setattr(store_mod, "MAX_ITEMS", 2)
    store.add("fact", "Satu butir.")
    store.add("fact", "Dua butir.")
    assert store.add("fact", "Tiga butir.") is None


@pytest.mark.parametrize(
    "text",
    [
        "PIN saya 482913", "Pengguna punya PIN ATM", "password: rahasia123", "kata sandi wifi adalah kopi",
        "token=abcdef123456", "API key pengguna sk-abcdefghijklmnopqrstuvwxyz", "kartu kredit 4111 1111 1111 1111",
        "Pengguna memakai OTP dari bank", "private key ada di folder lama", "nomor kartu disimpan di notes",
        "isi [disembunyikan] di sini",
    ],
)
def test_data_sensitif_tidak_pernah_disimpan(store, text):
    assert is_sensitive(text)
    with pytest.raises(MemoryError_, match="sensitif"):
        store.add("fact", text)
    assert store.list() == []


@pytest.mark.parametrize("text", ["Pengguna bernama Budi.", "Pengguna mengerjakan proyek Widget.", "Suka dipanggil bro 😎", "Tinggal di Semarang"])
def test_teks_biasa_boleh(text):
    assert not is_sensitive(text) and clean_text(text) == text


@pytest.mark.parametrize("value", [None, 5, "", "  ", "ab", "x" * (MAX_TEXT + 1), "baris\x00rusak"])
def test_teks_tidak_valid(store, value):
    with pytest.raises(MemoryError_):
        store.add("fact", value)


def test_spasi_dirapikan(store):
    assert store.add("fact", "  Pengguna   suka\n teh.  ").text == "Pengguna suka teh."


def test_ubah_menandai_dilihat_dan_dari_pengguna(store):
    m = store.add("fact", "Pengguna bernama Budi.")
    new = store.update(m.id, "Pengguna bernama Budi Santoso.")
    assert new.text == "Pengguna bernama Budi Santoso." and not new.is_new and new.source == "user"
    assert store.get(m.id).text == "Pengguna bernama Budi Santoso."


def test_ubah_ditolak(store):
    a = store.add("fact", "Pengguna bernama Budi.")
    b = store.add("fact", "Pengguna suka kopi.")
    with pytest.raises(MemoryError_, match="sudah ada"):
        store.update(b.id, "pengguna bernama budi.")
    with pytest.raises(MemoryError_, match="sensitif"):
        store.update(a.id, "PIN saya 123456")
    with pytest.raises(MemoryError_, match="tidak ditemukan"):
        store.update(9999, "Teks yang valid.")
    with pytest.raises(MemoryError_, match="tidak ditemukan"):
        store.update("1", "Teks yang valid.")
    assert store.get(a.id).text == "Pengguna bernama Budi."


def test_ubah_boleh_sama_dengan_dirinya_sendiri(store):
    a = store.add("fact", "Pengguna bernama Budi.")
    assert store.update(a.id, "Pengguna bernama Budi.").text == "Pengguna bernama Budi."


def test_tandai_dilihat(store):
    store.add("fact", "Pengguna bernama Budi.")
    assert all(m.is_new for m in store.list())
    store.mark_all_seen()
    assert not any(m.is_new for m in store.list())
    assert store.add("fact", "Pengguna suka kopi.").is_new  # yang baru tetap bertanda baru


def test_hapus_per_item_kategori_dan_semua(store):
    ids = [store.add(c, f"Ingatan {c} nomor {i}.").id for i, c in enumerate(["fact", "fact", "style", "habit"])]
    assert store.delete(ids[0]) is True and store.delete(ids[0]) is False
    assert store.delete("x") is False and store.delete(True) is False and store.delete(None) is False
    assert store.delete_category("style") == 1
    assert [m.category for m in store.list()] == ["habit", "fact"]
    with pytest.raises(MemoryError_):
        store.delete_category("lain")
    assert store.delete_all() == 2 and store.list() == []
    assert store.delete_all() == 0


def test_hapus_ids_kosong(store):
    assert store.delete_ids([]) == 0


def _db_bytes(path: Path) -> bytes:
    data = b""
    for suffix in ("", "-wal", "-journal", "-shm"):
        f = Path(str(path) + suffix)
        if f.exists():
            data += f.read_bytes()
    return data


@pytest.mark.parametrize("how", ["item", "kategori", "semua", "ids"])
def test_hapus_benar_benar_membuang_data_dari_berkas(tmp_path, how):
    path = tmp_path / "memory.db"
    store = MemoryStore(path)
    marker = "ZXQ-penanda-unik-lupakan-aku-9f3a1c77"
    m = store.add("style", f"Pengguna dipanggil {marker}")
    store.add("fact", "Pengguna suka teh, tetap ada.")
    assert marker.encode() in _db_bytes(path)
    {"item": lambda: store.delete(m.id), "kategori": lambda: store.delete_category("style"),
     "semua": store.delete_all, "ids": lambda: store.delete_ids([m.id])}[how]()
    assert marker.encode() not in _db_bytes(path), "teks yang dihapus masih ada di berkas memory.db"
    assert (b"tetap ada" in _db_bytes(path)) == (how != "semua")


def test_tersimpan_setelah_ditutup_dan_dibuka_lagi(tmp_path):
    path = tmp_path / "memory.db"
    MemoryStore(path).add("fact", "Pengguna bernama Budi.")
    reopened = MemoryStore(path)  # seperti aplikasi dimulai ulang
    assert [m.text for m in reopened.list()] == ["Pengguna bernama Budi."]
    assert sqlite3.connect(path).execute("PRAGMA user_version").fetchone()[0] == 1


def test_recall_semua_bila_sedikit_dan_relevan_bila_banyak(store):
    for i in range(20):
        store.add("fact", f"Pengguna punya hobi nomor {i} yang tidak berhubungan.")
    target = store.add("fact", "Pengguna mengerjakan proyek Widget dengan Tauri.")
    top = store.recall("bagaimana kabar proyek widget?", limit=5)
    assert len(top) == 5 and top[0].id == target.id
    assert len(store.recall("apa saja", limit=100)) == 21


def test_recall_tanpa_kata_cocok_memakai_yang_terbaru(store):
    for i in range(15):
        store.add("fact", f"Ingatan urutan {i}.")
    assert [m.text for m in store.recall("zzzz", limit=3)] == ["Ingatan urutan 14.", "Ingatan urutan 13.", "Ingatan urutan 12."]


def test_payload(store):
    store.add("routine", "Mode kerja = DND aktif + buka Antigravity.")
    p = store.payload(no_cloud=True)
    assert p["type"] == "memory" and p["no_cloud"] is True and p["max_items"] == store_mod.MAX_ITEMS
    assert p["items"][0]["category"] == "routine" and p["items"][0]["is_new"] is True and "seen" not in p["items"][0]
    assert set(p["labels"]) == set(CATEGORIES)
