import json

import pytest

from app.memory import extractor
from app.memory.extractor import DONT_REMEMBER, FORGET_LAST, parse_candidates, parse_command
from app.memory.store import MemoryStore


def js(*items):
    return json.dumps([{"category": c, "text": t} for c, t in items], ensure_ascii=False)


def test_parse_jawaban_wajar():
    raw = js(("fact", "Pengguna bernama Budi."), ("habit", "Pengguna kerja mulai jam 8."))
    assert parse_candidates(raw) == [("fact", "Pengguna bernama Budi."), ("habit", "Pengguna kerja mulai jam 8.")]


def test_parse_toleran_pembungkus_dan_pikiran_model():
    inner = js(("style", "Pengguna suka disapa bro."))
    assert parse_candidates(f"```json\n{inner}\n```") == [("style", "Pengguna suka disapa bro.")]
    assert parse_candidates(f"Ini hasilnya: {inner} semoga membantu") == [("style", "Pengguna suka disapa bro.")]
    assert parse_candidates(f"<think>hmm [1,2]</think>{inner}") == [("style", "Pengguna suka disapa bro.")]


@pytest.mark.parametrize("raw", ["", "[]", "tidak ada", "{bukan array}", "[{rusak", '{"category":"fact","text":"x"}', None, "[1,2,3]"])
def test_parse_bentuk_rusak_menghasilkan_kosong(raw):
    assert parse_candidates(raw) == []


def test_parse_membuang_butir_tidak_valid():
    raw = json.dumps([
        {"category": "rahasia", "text": "Kategori asing."},
        {"category": "fact", "text": 5},
        {"category": "fact"},
        "bukan objek",
        {"category": "fact", "text": "Pengguna bernama Budi."},
    ])
    assert parse_candidates(raw) == [("fact", "Pengguna bernama Budi.")]


def test_parse_membuang_data_sensitif_dan_membatasi_tiga():
    raw = js(("fact", "PIN pengguna 482913"), ("fact", "Pengguna punya password wifi"), *[("fact", f"Butir nomor {i} valid.") for i in range(6)])
    out = parse_candidates(raw)
    assert len(out) == 3 and all("PIN" not in t and "password" not in t for _, t in out)


def test_pesan_ekstraksi_menyaring_data_sensitif():
    msgs = extractor.build_messages("PIN saya 482913 dan nama saya Budi", "Baik Budi, PIN-nya tidak kusimpan.")
    body = json.dumps([m.content for m in msgs], ensure_ascii=False)
    assert "482913" not in body and "Budi" in body and msgs[0].role == "system" and "[]" in msgs[0].content


@pytest.mark.parametrize(("text", "ok"), [("hai", False), ("  ok  ", False), ("terima kasih ya", True), ("nama saya Budi dan saya suka kopi", True)])
def test_layak_dicatat(text, ok):
    assert extractor.worth_extracting(text) is ok


def test_baris_ingatan_untuk_prompt(tmp_path):
    store = MemoryStore(tmp_path / "m.db")
    m = store.add("fact", "Pengguna bernama Budi.")
    assert extractor.memory_lines([m]) == ["[Fakta Pribadi] Pengguna bernama Budi."]


@pytest.mark.parametrize(
    "text",
    [
        "lupakan itu", "Lupakan itu!", "xena, lupakan itu", "tolong lupakan itu ya", "lupakan yang tadi", "lupakan yang barusan",
        "lupakan barusan dong", "hapus yang tadi kamu catat", "hapus yang tadi kamu catat ya", "hapus yang barusan xena catat",
        "buang yang tadi kamu simpan", "hapus catatan tadi", "hapus ingatan yang barusan", "Hapus yang tadi kamu catat.",
    ],
)
def test_perintah_lupakan(text):
    assert parse_command(text) == FORGET_LAST, text


@pytest.mark.parametrize(
    "text",
    [
        "jangan ingat soal ini", "jangan ingat tentang itu", "jangan catat ini", "Jangan simpan ini ya", "xena jangan ingat soal ini",
        "ini jangan diingat", "itu jangan dicatat dong", "jangan masukkan ini ke memori", "jangan masukin ke ingatan",
    ],
)
def test_perintah_jangan_ingat(text):
    assert parse_command(text) == DONT_REMEMBER, text


@pytest.mark.parametrize(
    "text",
    [
        "", "halo", "lupakan password lama", "lupakan saja soal kemarin dan buatkan aku jadwal baru untuk besok pagi",
        "hapus semua ingatan", "hapus semua memori", "jangan ingat", "lupakan", "jangan lupa beli susu", "apa yang kamu ingat tentang aku",
        "tolong catat bahwa aku suka kopi", "hapus file tadi", "x" * 200,
    ],
)
def test_bukan_perintah_memori(text):
    assert parse_command(text) is None, text
