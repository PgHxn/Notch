"""Kapan Xena boleh melihat layar: hanya kalau pengguna memintanya dengan jelas.

Keputusan diambil di sini dari kalimat pengguna, bukan oleh model AI, jadi teks dari luar tidak bisa memicunya.
"""
from __future__ import annotations

import re

_LEAD = r"(?:(?:hai|halo|hey|hei|xena|xeno|sena|tolong|coba|bisa|boleh|kamu|dong|oke|ok|lagi|sekarang|bisakah|apakah) )*"
_VERB = r"(?:lihat|liat|melihat|tengok|baca|bacain|bacakan|membaca|cek|mengecek|periksa|memeriksa|jelaskan|jelasin|menjelaskan|terjemahkan|artikan)(?:kan|in)?"
_OBJECT = r"(?:(?:error|eror|pesan|tulisan|teks|kode|isi|apa|yang|ada|dari|muncul) )*"
_SCREEN = r"(?:layar|screen)"
_MINE = r"(?:ku| ?ku| saya| aku| ini| itu)"
_END = r"(?: (?:dong|ya|deh|sekarang))*$"

_PATTERNS = [
    # "lihat layarku", "cek layar ini kenapa merah"
    rf"{_LEAD}{_VERB} {_OBJECT}(?:di )?{_SCREEN}{_MINE}(?: .*)?$",
    # "baca error di layar", "lihat layar" (tanpa keterangan, harus berakhir di situ)
    rf"{_LEAD}{_VERB} {_OBJECT}(?:di )?{_SCREEN}{_END}",
    # "apa yang kamu lihat di layarku"
    rf"{_LEAD}apa (?:yang )?(?:kamu )?(?:lihat|liat) (?:di|dari|pada) {_SCREEN}(?:{_MINE})?(?: .*)?$",
    # "apa yang ada di layarku", "ada error apa di layar ini"
    rf"{_LEAD}(?:apa (?:sih )?(?:itu )?(?:yang )?(?:ada |muncul |tampil )?|ada (?:error|eror|pesan) apa )di {_SCREEN}(?:{_MINE})?(?: .*)?$",
]


def wants_screen(text: str) -> bool:
    if len(text) > 300:
        return False
    words = " ".join(re.sub(r"[^\w\s]", " ", text.lower()).split())
    return any(re.match(p, words) for p in _PATTERNS)
