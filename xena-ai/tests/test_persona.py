from datetime import datetime

from app.brain import persona


def test_prompt_memuat_identitas_dan_waktu():
    text = persona.system_prompt(datetime(2026, 12, 11, 9, 5))
    assert "Xena" in text
    assert "perempuan" in text
    assert "Jumat, 11-12-2026 09:05" in text
    assert "Bahasa Indonesia" in text


def test_tanpa_kemampuan_tidak_berpura_pura_bisa_aksi():
    assert "belum bisa menjalankan" in persona.system_prompt()


def test_kemampuan_aktif_menggantikan_peringatan():
    text = persona.system_prompt(abilities="Kamu bisa mengatur volume.")
    assert "Kamu bisa mengatur volume." in text
    assert "belum bisa menjalankan" not in text
