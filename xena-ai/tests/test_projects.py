import json
from pathlib import Path

import pytest

from app.actions.projects import MAX_PROJECTS, ProjectError, ProjectStore


@pytest.fixture
def store(tmp_path):
    return ProjectStore(tmp_path / "projects.json")


def folder(tmp_path, name):
    path = tmp_path / "kode" / name
    path.mkdir(parents=True)
    return path


def test_tambah_dan_simpan_permanen(store, tmp_path):
    p = store.add(str(folder(tmp_path, "Widget")))
    assert p.name == "Widget" and Path(p.path).is_dir()
    assert [x.name for x in ProjectStore(tmp_path / "projects.json").list()] == ["Widget"]  # dibaca ulang dari disk


def test_alamat_dengan_tanda_kutip_dan_spasi_diterima(store, tmp_path):
    path = folder(tmp_path, "Proyek Saya")
    assert store.add(f'  "{path}"  ').name == "Proyek Saya"


@pytest.mark.parametrize("value", [None, 5, "", "   ", "relatif/folder", "x" * 300, "D:\\a\x00b"])
def test_alamat_tidak_valid(store, value):
    with pytest.raises(ProjectError):
        store.add(value)
    assert store.list() == []


def test_folder_tidak_ada_atau_bukan_folder(store, tmp_path):
    with pytest.raises(ProjectError, match="tidak ditemukan"):
        store.add(str(tmp_path / "tidak-ada"))
    file = tmp_path / "a.txt"
    file.write_text("x")
    with pytest.raises(ProjectError, match="bukan folder"):
        store.add(str(file))


def test_seluruh_drive_ditolak(store, tmp_path):
    with pytest.raises(ProjectError, match="seluruh drive"):
        store.add(str(Path(tmp_path.anchor)))


def test_nama_folder_harus_unik(store, tmp_path):
    a = folder(tmp_path, "Widget")
    b = tmp_path / "lain" / "widget"
    b.mkdir(parents=True)
    store.add(str(a))
    with pytest.raises(ProjectError, match="sudah terdaftar"):
        store.add(str(a))
    with pytest.raises(ProjectError, match="Nama folder tiap proyek harus berbeda"):
        store.add(str(b))


def test_batas_jumlah_proyek(store, tmp_path):
    for i in range(MAX_PROJECTS):
        store.add(str(folder(tmp_path, f"p{i}")))
    with pytest.raises(ProjectError, match="Maksimal"):
        store.add(str(folder(tmp_path, "satu-lagi")))


def test_hapus(store, tmp_path):
    p = store.add(str(folder(tmp_path, "Widget")))
    assert store.remove(p.path) is True
    assert store.remove(p.path) is False
    assert store.remove(None) is False
    assert store.list() == []
    assert Path(p.path).is_dir()  # hanya dilepas dari daftar, foldernya tidak disentuh


def test_cari_dari_nama(store, tmp_path):
    store.add(str(folder(tmp_path, "Widget")))
    store.add(str(folder(tmp_path, "Widget-Lama")))
    store.add(str(folder(tmp_path, "Notch")))
    assert store.find("widget").name == "Widget"  # persis menang atas sebagian
    assert store.find("  NOTCH ").name == "Notch"
    assert store.find("not").name == "Notch"  # sebagian nama, hanya satu cocok
    with pytest.raises(ProjectError, match="beberapa proyek"):
        store.find("widg")  # cocok sebagian dengan Widget dan Widget-Lama
    with pytest.raises(ProjectError, match="tidak terdaftar") as e:
        store.find("zzz")
    assert "Widget" in str(e.value) and "Notch" in str(e.value)


@pytest.mark.parametrize("name", [None, 5, "", "  "])
def test_cari_nama_kosong(store, tmp_path, name):
    store.add(str(folder(tmp_path, "Widget")))
    with pytest.raises(ProjectError, match="Sebutkan nama"):
        store.find(name)


def test_cari_saat_belum_ada_proyek(store):
    with pytest.raises(ProjectError, match="Belum ada proyek"):
        store.find("apa saja")


def test_file_rusak_dicadangkan_lalu_mulai_kosong(tmp_path):
    path = tmp_path / "projects.json"
    path.write_text("{bukan json", encoding="utf-8")
    assert ProjectStore(path).list() == []
    assert (tmp_path / "projects.json.bak").exists()


def test_isi_file_aneh_diabaikan(tmp_path):
    path = tmp_path / "projects.json"
    path.write_text(json.dumps({"projects": ["D:\\ok", 5, None]}), encoding="utf-8")
    assert [p.path for p in ProjectStore(path).list()] == ["D:\\ok"]
    path.write_text(json.dumps(["bukan", "objek"]), encoding="utf-8")
    assert ProjectStore(path).list() == []


def test_payload_menandai_folder_yang_hilang(store, tmp_path):
    p = store.add(str(folder(tmp_path, "Widget")))
    Path(p.path).rmdir()
    item = store.payload()["projects"][0]
    assert item["name"] == "Widget" and item["exists"] is False


def test_folder_sistem_dan_akun_ditolak(store):
    import os

    root = os.environ.get("SystemRoot", "C:\\Windows")
    for blocked in (root, os.path.join(root, "System32"), os.environ.get("ProgramFiles", "C:\\Program Files"),
                    str(Path.home()), str(Path.home().parent), str(Path.home() / "AppData")):
        with pytest.raises(ProjectError, match="terlalu luas"):
            store.add(blocked)
    assert store.list() == []


def test_validasi_tanpa_menyimpan(store, tmp_path):
    p = store.validate_new(str(folder(tmp_path, "Widget")))
    assert p.name == "Widget" and store.list() == []
    with pytest.raises(ProjectError):
        store.validate_new(str(tmp_path / "tidak-ada"))


def test_pesan_tidak_terdaftar_menjelaskan_cara_menambah(store, tmp_path):
    store.add(str(folder(tmp_path, "Widget")))
    with pytest.raises(ProjectError, match="alamat lengkap") as e:
        store.find("mobil")
    assert "Pengaturan Xena" in str(e.value)
