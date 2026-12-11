from datetime import datetime

import pytest

from app.actions import catalog
from app.actions.catalog import CATALOG, ActionError, preview_text, validate_args

NOW = datetime(2026, 12, 11, 10, 0)


def check(action_id, raw):
    return validate_args(CATALOG[action_id], raw, NOW)


# ── Validasi argumen ────────────────────────────────────────
@pytest.mark.parametrize(
    "raw, expected",
    [
        ({"level": 30}, 30),
        ({"level": "30"}, 30),
        ({"level": "30%"}, 30),
        ({"level": "45 persen"}, 45),
        ({"level": 30.4}, 30),
        ({"level": 150}, 100),  # di luar rentang dipotong
        ({"level": -5}, 0),
    ],
)
def test_angka_dinormalkan(raw, expected):
    assert check("volume.set", raw) == {"level": expected}


@pytest.mark.parametrize("bad", [True, "banyak", [], {"x": 1}, float("nan"), float("inf")])
def test_angka_tidak_valid(bad):
    with pytest.raises(ActionError):
        check("volume.set", {"level": bad})


def test_parameter_wajib():
    with pytest.raises(ActionError, match="wajib"):
        check("volume.set", {})
    with pytest.raises(ActionError, match="wajib"):
        check("volume.set", None)


def test_argumen_bukan_objek():
    with pytest.raises(ActionError):
        check("volume.set", [30])


def test_kunci_asing_dibuang():
    assert check("volume.set", {"level": 20, "unit": "%", "extra": 1}) == {"level": 20}


def test_aksi_tanpa_parameter_menerima_apa_saja():
    assert check("media.next", None) == {}
    assert check("media.next", {"x": 1}) == {}


@pytest.mark.parametrize("value, expected", [(True, True), ("true", True), ("ya", True), ("off", False), (0, False), ("Mati", False)])
def test_boolean_dinormalkan(value, expected):
    assert check("dnd.set", {"enabled": value}) == {"enabled": expected}


@pytest.mark.parametrize("bad", ["mungkin", 2, [], {}])
def test_boolean_tidak_valid(bad):
    with pytest.raises(ActionError):
        check("dnd.set", {"enabled": bad})


def test_parameter_opsional_boleh_kosong():
    assert check("volume.mute", {}) == {}
    assert check("volume.mute", {"muted": None}) == {}
    assert check("volume.mute", {"muted": False}) == {"muted": False}


def test_teks_dirapikan_dan_dibatasi():
    assert check("todo.add", {"text": "  beli   susu \n besok "}) == {"text": "beli susu besok"}
    with pytest.raises(ActionError, match="terlalu panjang"):
        check("todo.add", {"text": "x" * 201})
    with pytest.raises(ActionError, match="wajib"):
        check("todo.add", {"text": "   "})
    with pytest.raises(ActionError, match="tidak valid"):
        check("todo.add", {"text": "halo\x00dunia"})
    with pytest.raises(ActionError):
        check("todo.add", {"text": 123})


def test_enum_prioritas():
    assert check("todo.add", {"text": "a", "priority": "HIGH"})["priority"] == "high"
    with pytest.raises(ActionError, match="salah satu"):
        check("todo.add", {"text": "a", "priority": "urgent"})


@pytest.mark.parametrize(
    "due, expected",
    [
        ("2026-12-12", "2026-12-12"),
        ("2026-12-11", "2026-12-11"),  # hari ini boleh (pengingat 08.00 sudah lewat, tapi tanggalnya valid)
        ("2026-12-12 09:30", "2026-12-12 09:30"),
        ("2026-12-12T9:05", "2026-12-12 09:05"),
        ("2026-12-11 10:00", "2026-12-11 10:00"),
    ],
)
def test_tenggat_valid(due, expected):
    assert check("todo.add", {"text": "a", "due": due})["due"] == expected


@pytest.mark.parametrize(
    "due, pesan",
    [
        ("2026-12-10", "sudah lewat"),
        ("2026-12-11 09:00", "sudah lewat"),
        ("besok", "berformat"),
        ("2026-13-01", "berformat|tidak valid"),
        ("2026-02-30", "tidak valid"),
        (20261212, "berformat"),
    ],
)
def test_tenggat_tidak_valid(due, pesan):
    with pytest.raises(ActionError, match=pesan):
        check("todo.add", {"text": "a", "due": due})


def test_wire_todo_add_mengubah_tenggat_ke_milidetik():
    spec = CATALOG["todo.add"]
    plain = spec.wire({"text": "a"})
    assert plain == {"text": "a", "priority": "medium", "due_ms": None, "has_time": False}

    timed = spec.wire({"text": "a", "priority": "high", "due": "2026-12-12 09:30"})
    assert timed["has_time"] is True and timed["priority"] == "high"
    assert datetime.fromtimestamp(timed["due_ms"] / 1000) == datetime(2026, 12, 12, 9, 30)

    date_only = spec.wire({"text": "a", "due": "2026-12-12"})
    assert date_only["has_time"] is False
    assert datetime.fromtimestamp(date_only["due_ms"] / 1000) == datetime(2026, 12, 12, 8, 0)


# ── Katalog ─────────────────────────────────────────────────
def test_katalog_konsisten():
    ids = [s.id for s in CATALOG.values()]
    assert len(ids) == len(set(ids))
    for spec in CATALOG.values():
        assert spec.tier in (1, 2, 3), spec.id
        assert spec.where in ("island", "local", "workspace"), spec.id
        assert spec.doc and spec.doc == spec.doc.strip()


def test_tier_sesuai_rencana():
    tier1 = {s.id for s in CATALOG.values() if s.tier == 1}
    tier2 = {s.id for s in CATALOG.values() if s.tier == 2}
    assert tier1 == {
        "system.status", "time.now", "controls.get", "media.now_playing",
        "weather.current", "todo.list", "notifications.list",
        "project.list", "fs.list", "fs.find", "fs.read",
    }
    assert {"volume.set", "brightness.set", "night_light.set", "dnd.set", "media.next", "todo.add", "todo.complete"} <= tier2
    assert {"project.open", "app.open", "url.open"} <= tier2
    tier3 = {s.id for s in CATALOG.values() if s.tier == 3}
    assert tier3 == {"terminal.run", "fs.write", "fs.edit", "fs.delete", "project.add"}


def test_aksi_yang_membaca_teks_luar_ditandai():
    flagged = {s.id for s in CATALOG.values() if s.untrusted}
    assert flagged == {
        "media.now_playing", "todo.list", "notifications.list",
        "fs.list", "fs.find", "fs.read", "terminal.run",
    }


def test_aksi_tier2_punya_judul_dan_pratinjau():
    samples = {
        "volume.set": {"level": 30},
        "volume.adjust": {"delta": -10},
        "volume.mute": {},
        "brightness.set": {"level": 40},
        "night_light.set": {"enabled": True},
        "dnd.set": {"enabled": False},
        "todo.add": {"text": "beli susu"},
        "todo.complete": {"text": "beli susu"},
        "media.play_pause": {},
    }
    for action_id, raw in samples.items():
        spec = CATALOG[action_id]
        args = check(action_id, raw)
        assert spec.describe(args)
        assert preview_text(spec, args).startswith(f"{action_id}(")


def test_pratinjau_menampilkan_argumen_persis():
    spec = CATALOG["volume.set"]
    assert preview_text(spec, {"level": 30}) == "volume.set(level=30)"
    assert spec.describe({"level": 30}) == "Atur volume laptop ke 30%"
    assert CATALOG["volume.adjust"].describe({"delta": -10}) == "Turunkan volume laptop 10 poin"
    assert CATALOG["volume.mute"].describe({}) == "Bisukan atau hidupkan suara laptop"


def test_daftar_aksi_untuk_prompt():
    lines = catalog.prompt_lines()
    assert len(lines) == len(CATALOG)
    joined = "\n".join(lines)
    assert "- volume.set (level: 0-100)" in joined
    assert "- todo.add (text: isi tugas, priority?: low|medium|high, due?:" in joined
    assert "- media.next:" in joined


# ── Teks hasil ──────────────────────────────────────────────
def test_ringkasan_status_sistem():
    spec = CATALOG["system.status"]
    full = spec.summarize({}, {"cpu_percent": 12.4, "ram_percent": 63.2, "ram_used_gb": 9.9, "ram_total_gb": 15.7, "battery_percent": 82, "charging": True})
    assert full == "CPU 12%, RAM 63% (9.9 dari 15.7 GB), baterai 82% (sedang diisi)."
    desktop = spec.summarize({}, {"cpu_percent": 5, "ram_percent": 40, "battery_percent": None})
    assert "tidak ada baterai" in desktop


def test_ringkasan_volume():
    assert CATALOG["volume.set"].summarize({"level": 30}, {"volume": 30, "muted": False}) == "Volume laptop diatur ke 30%."
    assert "masih dibisukan" in CATALOG["volume.set"].summarize({"level": 30}, {"volume": 30, "muted": True})
    assert CATALOG["volume.adjust"].summarize({"delta": 10}, {"volume": 40}) == "Volume dinaikkan ke 40%."
    assert CATALOG["volume.adjust"].summarize({"delta": -10}, {"volume": 20}) == "Volume diturunkan ke 20%."
    assert CATALOG["volume.mute"].summarize({}, {"muted": True}) == "Suara laptop dibisukan."


def test_ringkasan_kontrol():
    text = CATALOG["controls.get"].summarize({}, {"volume": 40, "muted": True, "brightness": 70, "night_light": False, "dnd": True})
    assert text == "Volume 40% (dibisukan), kecerahan layar 70%, Pelindung Mata (Night Light) mati, Jangan Ganggu aktif."


def test_ringkasan_lagu():
    spec = CATALOG["media.now_playing"]
    assert spec.summarize({}, {"has_session": False}) == "Tidak ada lagu yang sedang diputar."
    playing = spec.summarize({}, {"has_session": True, "title": "Judul", "artist": "Penyanyi", "playing": True, "app": "Spotify"})
    assert playing == 'Sedang diputar: "Judul" oleh Penyanyi di Spotify.'
    assert spec.summarize({}, {"has_session": True, "title": "J", "playing": False}).startswith("Dijeda")


def test_ringkasan_cuaca():
    spec = CATALOG["weather.current"]
    assert spec.summarize({}, {}) == "Data cuaca belum tersedia."
    text = spec.summarize({}, {"city": "Semarang", "condition": "Berawan", "temp": 29, "updated_min_ago": 2})
    assert text == "Cuaca di Semarang: Berawan, 29°C (diperbarui 2 menit lalu)."


def test_ringkasan_daftar_tugas():
    spec = CATALOG["todo.list"]
    assert spec.summarize({}, {"items": []}) == "Daftar tugas kosong."
    due = int(datetime(2026, 12, 12, 9, 30).timestamp() * 1000)
    text = spec.summarize(
        {},
        {"items": [
            {"text": "beli susu", "done": False, "due_ms": due, "has_time": True},
            {"text": "kirim laporan", "done": False},
            {"text": "cuci mobil", "done": True},
        ]},
    )
    assert text.splitlines()[0] == "Ada 2 tugas aktif dan 1 selesai:"
    assert "1. beli susu (tenggat 12 Desember 2026 09:30)" in text
    assert "2. kirim laporan" in text and "cuci mobil" not in text


def test_ringkasan_notifikasi_dipotong():
    spec = CATALOG["notifications.list"]
    assert spec.summarize({}, {"items": []}) == "Tidak ada notifikasi."
    text = spec.summarize({}, {"items": [{"app": "WhatsApp", "title": "Budi", "message": "x" * 500, "unread": True}]})
    assert text.startswith("1 notifikasi terbaru:")
    assert "• [WhatsApp] Budi — " in text and len(text) < 250


def test_ringkasan_tugas_ditambah():
    due = int(datetime(2026, 12, 12, 8, 0).timestamp() * 1000)
    text = CATALOG["todo.add"].summarize({"text": "beli susu"}, {"due_ms": due, "has_time": False})
    assert text == 'Tugas "beli susu" ditambahkan dengan tenggat 12 Desember 2026.'
    assert CATALOG["todo.add"].summarize({"text": "beli susu"}, {}) == 'Tugas "beli susu" ditambahkan.'


def test_format_tanggal_indonesia():
    assert catalog.format_date_id(NOW) == "Jumat, 11 Desember 2026 pukul 10:00"


# ── Parameter "text": beberapa baris, dipertahankan persis ───
def test_text_mempertahankan_baris_baru_dan_spasi():
    args = check("fs.write", {"project": "W", "path": "a.py", "content": "def a():\r\n\treturn 1\r\n\n  # akhir  "})
    assert args["content"] == "def a():\n\treturn 1\n\n  # akhir  "


def test_text_menolak_karakter_kontrol_bukan_teks_dan_terlalu_panjang():
    with pytest.raises(ActionError, match="karakter tidak valid"):
        check("fs.write", {"project": "W", "path": "a", "content": "a\x00b"})
    with pytest.raises(ActionError, match="harus berupa teks"):
        check("fs.write", {"project": "W", "path": "a", "content": 5})
    with pytest.raises(ActionError, match="terlalu panjang"):
        check("fs.write", {"project": "W", "path": "a", "content": "x" * 50_001})
    with pytest.raises(ActionError, match="terlalu panjang"):
        check("terminal.run", {"project": "W", "command": "x" * 2001})


def test_text_wajib_tidak_boleh_kosong_tetapi_opsional_boleh_kosong():
    with pytest.raises(ActionError, match="wajib diisi"):
        check("terminal.run", {"project": "W", "command": "  \n "})
    with pytest.raises(ActionError, match="wajib diisi"):
        check("terminal.run", {"project": "W"})
    assert check("fs.write", {"project": "W", "path": "kosong.txt", "content": ""})["content"] == ""  # file kosong sah
    assert check("fs.write", {"project": "W", "path": "kosong.txt"}) == {"project": "W", "path": "kosong.txt"}
    assert check("fs.edit", {"project": "W", "path": "a", "find": "x", "replace": " "})["replace"] == " "  # spasi tunggal tetap


def test_timeout_terminal_dipotong_ke_rentang():
    assert check("terminal.run", {"project": "W", "command": "dir", "timeout": 1})["timeout"] == 5
    assert check("terminal.run", {"project": "W", "command": "dir", "timeout": 9999})["timeout"] == 120
    assert "timeout" not in check("terminal.run", {"project": "W", "command": "dir"})


def test_app_proyek_hanya_pilihan_yang_ada():
    assert check("project.open", {"project": "W", "app": "VSCode"})["app"] == "vscode"
    with pytest.raises(ActionError, match="harus salah satu"):
        check("project.open", {"project": "W", "app": "notepad"})
