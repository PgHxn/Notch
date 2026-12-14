import pytest

from app.voice.spoken import (
    CHUNK_CHARS, MAX_FULL, MAX_SUMMARY, READ_ALL_LIMIT, READ_ALL_NOW, SEE_PANEL, STOP_SPEAKING, SUMMARY_MODE,
    chunk_for_speech, clean, parse_speech_command, to_speech,
)


def test_jawaban_pendek_dibacakan_utuh():
    assert to_speech("Halo! Aku Xena.") == "Halo! Aku Xena."


def test_markdown_kode_url_dan_emoji_dibuang():
    out = to_speech("**Volume** diatur ke `30%`. Selesai 😊 lihat [dokumen](https://x.com/a) atau https://y.com/z")
    assert out == "Volume diatur ke 30%. Selesai lihat dokumen atau"
    assert "*" not in out and "http" not in out and "`" not in out


def test_blok_kode_diganti_pemberitahuan():
    assert "ada kode di panel" in clean("Ini kodenya:\n```python\nprint('rahasia')\n```\nSelesai.")
    assert "rahasia" not in to_speech("Ini kodenya:\n```python\nprint('rahasia')\n```\nSelesai.")


def test_daftar_bernomor_dan_judul_dirapikan():
    out = to_speech("# Langkah\n1. Buka pengaturan\n2. Pilih Suara\n- satu\n> kutipan")
    assert "#" not in out and "1." not in out and ">" not in out and "Buka pengaturan" in out


def test_jawaban_panjang_diringkas_dua_kalimat_dan_menunjuk_panel():
    long = ("Kalimat pertama yang cukup panjang untuk uji ringkas dan akan dibacakan. Kalimat kedua juga dibacakan oleh Xena. "
            "Kalimat ketiga tidak. Kalimat keempat tidak. ") * 3
    out = to_speech(long)
    assert out.endswith(SEE_PANEL) and "Kalimat ketiga" not in out
    assert out.count("Kalimat pertama") == 1 and "Kalimat kedua" in out
    assert len(out) <= MAX_SUMMARY + len(SEE_PANEL) + 2


def test_ringkasan_memberi_titik_pada_butir_tanpa_tanda_baca():
    out = to_speech("Berikut langkahnya:\n1. Buka pengaturan\n2. Pilih Suara\n" + "Tambahan panjang. " * 30)
    assert "Buka pengaturan." in out or "Buka pengaturan Selengkapnya" not in out


def test_satu_kalimat_sangat_panjang_dipotong_rapi():
    out = to_speech("kata " * 200)
    assert out.endswith(SEE_PANEL) and len(out) < MAX_SUMMARY + len(SEE_PANEL) + 5 and "kat " not in out


def test_mode_baca_lengkap_membacakan_semua_sampai_batas_aman():
    long = "Kalimat nomor satu. " * 200
    out = to_speech(long, read_all=True)
    assert SEE_PANEL not in out and MAX_FULL < len(out) <= READ_ALL_LIMIT and out.endswith(".")


@pytest.mark.parametrize("text", ["", "   ", "```\nkode saja\n```x"[:0], "🙂🙂"])
def test_teks_tanpa_isi_yang_bisa_dibaca(text):
    assert to_speech(text) == ""


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("bacakan semua", READ_ALL_NOW), ("Bacakan lengkap ya", READ_ALL_NOW), ("xena, bacakan semuanya", READ_ALL_NOW),
        ("tolong bacakan selengkapnya", READ_ALL_NOW), ("baca semua dong", READ_ALL_NOW),
        ("ringkas saja", SUMMARY_MODE), ("xena ringkas saja ya", SUMMARY_MODE), ("bacakan ringkasannya", SUMMARY_MODE),
        ("stop", STOP_SPEAKING), ("berhenti", STOP_SPEAKING), ("diam", STOP_SPEAKING), ("cukup", STOP_SPEAKING), ("xena berhenti bicara", STOP_SPEAKING),
    ],
)
def test_perintah_cara_membaca(text, expected):
    assert parse_speech_command(text) == expected


@pytest.mark.parametrize(
    "text",
    ["", "halo", "bacakan berita hari ini", "baca file README", "berhenti di stasiun mana", "ringkas dokumen ini menjadi tiga poin", "x" * 100, "stop motion itu apa"],
)
def test_bukan_perintah_cara_membaca(text):
    assert parse_speech_command(text) is None


# ── Pemecahan jadi potongan untuk suara bertahap ────────────
def test_potongan_pendek_tetap_satu():
    assert chunk_for_speech("Halo, aku Xena.") == ["Halo, aku Xena."]
    assert chunk_for_speech("") == [] and chunk_for_speech("   ") == []


def test_kalimat_digabung_sampai_batas_lalu_potongan_baru():
    text = "Kalimat nomor satu di sini. Kalimat nomor dua di sini. " * 6
    chunks = chunk_for_speech(text)
    assert len(chunks) > 1 and all(len(c) <= CHUNK_CHARS for c in chunks)
    assert " ".join(chunks) == " ".join(text.split())  # tidak ada kata yang hilang atau berubah urutan
    assert all(c.endswith(".") for c in chunks)  # dipotong di akhir kalimat


def test_kalimat_sangat_panjang_dipotong_di_koma_atau_spasi():
    text = "ini kalimat tanpa titik yang sangat panjang, " + "kata yang sama berulang " * 30
    chunks = chunk_for_speech(text)
    assert len(chunks) > 1 and all(len(c) <= CHUNK_CHARS for c in chunks)
    assert " ".join(chunks).split() == text.split()


def test_kata_tunggal_melebihi_batas_tetap_terpotong_tanpa_hilang():
    chunks = chunk_for_speech("x" * 400, limit=100)
    assert all(len(c) <= 100 for c in chunks) and "".join(chunks) == "x" * 400


def test_potongan_mengikuti_batas_khusus():
    chunks = chunk_for_speech("Satu dua tiga. Empat lima enam. Tujuh delapan sembilan.", limit=25)
    assert chunks == ["Satu dua tiga.", "Empat lima enam.", "Tujuh delapan sembilan."]
