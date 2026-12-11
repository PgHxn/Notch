import pytest

from app.actions.catalog import CATALOG
from app.brain.offline_commands import parse


@pytest.mark.parametrize(
    "text, action, params",
    [
        ("kecilkan volume ke 30%", "volume.set", {"level": 30}),
        ("atur volume 50 persen", "volume.set", {"level": 50}),
        ("volume 150", "volume.set", {"level": 100}),
        ("naikkan volume", "volume.adjust", {"delta": 10}),
        ("pelankan volume", "volume.adjust", {"delta": -10}),
        ("bisukan", "volume.mute", {"muted": True}),
        ("mute", "volume.mute", {"muted": True}),
        ("unmute", "volume.mute", {"muted": False}),
        ("suarakan lagi", "volume.mute", {"muted": False}),
        ("atur kecerahan ke 40", "brightness.set", {"level": 40}),
        ("pause musik", "media.play_pause", {}),
        ("putar lagu", "media.play_pause", {}),
        ("lagu berikutnya", "media.next", {}),
        ("next", "media.next", {}),
        ("lagu sebelumnya", "media.prev", {}),
        ("tambah todo Beli Susu", "todo.add", {"text": "Beli Susu"}),
        ("tolong buatkan tugas: kirim laporan", "todo.add", {"text": "kirim laporan"}),
        ("selesaikan tugas beli susu", "todo.complete", {"text": "beli susu"}),
        ("centang todo: kirim laporan", "todo.complete", {"text": "kirim laporan"}),
        ("tandai tugas kirim laporan selesai", "todo.complete", {"text": "kirim laporan"}),
        ("tandai selesai tugas kirim laporan", "todo.complete", {"text": "kirim laporan"}),
        ("nyalakan dnd", "dnd.set", {"enabled": True}),
        ("matikan jangan ganggu", "dnd.set", {"enabled": False}),
        ("aktifkan night light", "night_light.set", {"enabled": True}),
        ("matikan pelindung mata", "night_light.set", {"enabled": False}),
        # Perintah baca (Tier 1)
        ("baterai berapa?", "system.status", {}),
        ("status sistem", "system.status", {}),
        ("jam berapa sekarang", "time.now", {}),
        ("hari apa ini", "time.now", {}),
        ("cuaca hari ini", "weather.current", {}),
        ("lagu apa ini", "media.now_playing", {}),
        ("musik apa yang sedang diputar", "media.now_playing", {}),
        ("lihat daftar tugas", "todo.list", {}),
        ("todo apa hari ini", "todo.list", {}),
        ("baca notifikasi", "notifications.list", {}),
        ("volume berapa sekarang", "controls.get", {}),
    ],
)
def test_perintah_dikenali(text, action, params):
    intent = parse(text)
    assert intent is not None
    assert intent.action == action
    assert intent.params == params


@pytest.mark.parametrize(
    "text",
    [
        "atur volume pin saya 482913",  # potongan 3 digit PIN bukan tingkat volume
        "volume 1234",
        "atur kecerahan ke 5551234567",
    ],
)
def test_angka_panjang_bukan_tingkat(text):
    assert parse(text) is None


def test_angka_mandiri_tetap_terbaca_di_sebelah_angka_panjang():
    intent = parse("volume 30 pin saya 482913")
    assert intent is not None and intent.action == "volume.set" and intent.params == {"level": 30}


def test_semua_aksi_intent_ada_di_katalog():
    samples = ["volume 30", "bisukan", "next", "tambah todo a", "cuaca", "baterai", "jam berapa", "lihat tugas"]
    for text in samples:
        intent = parse(text)
        assert intent is not None and intent.action in CATALOG, text


@pytest.mark.parametrize(
    "text",
    [
        "",
        "halo xena",
        "apa itu volume suara?",
        "ceritakan lelucon",
        "selesaikan pekerjaan rumah",  # tanpa kata "tugas"/"todo" bukan perintah
        "bagaimana kabarmu hari ini?",
    ],
)
def test_bukan_perintah(text):
    assert parse(text) is None
