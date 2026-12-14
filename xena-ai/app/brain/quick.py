"""Jawaban siap pakai untuk ucapan umum (sapaan, terima kasih, jam): langsung, tanpa AI.

Hanya berlaku bila SELURUH kalimat cocok, jadi "hai xena, buka proyek" tetap diteruskan ke AI.
Semua balasan tetap (kecuali jam dan tanggal), sehingga audionya bisa disimpan dan diputar ulang.
"""
from __future__ import annotations

import random
import re
from collections.abc import Callable
from datetime import datetime

# "Xena" sering salah dengar oleh pengenal suara.
_NAME = r"(?:xena|xeno|zena|sena|shena|cena|hena)"
_SOFT = r"(?:ya|dong|deh|nih|sih|kok|banget)"
_HELLO = r"(?:hai|halo|hallo|helo|hello|hey|hei|hi)"

# Urutan penting: pola pertama yang cocok dipakai. Nama "xena" sudah dibuang sebelum dicocokkan.
_PATTERNS: list[tuple[str, str]] = [
    ("pagi", rf"(?:{_HELLO} )?(?:selamat )?pagi"),
    ("siang", rf"(?:{_HELLO} )?selamat siang"),
    ("sore", rf"(?:{_HELLO} )?selamat sore"),
    ("malam", rf"(?:{_HELLO} )?selamat malam"),
    ("tidur", r"(?:selamat (?:tidur|istirahat)|aku (?:mau )?tidur(?: dulu)?)"),
    ("kabar", rf"(?:{_HELLO} )?(?:apa kabar(?:mu)?|gimana kabar(?:mu| kamu)?|kamu apa kabar)"),
    ("hadir", r"(?:(?:apa )?kamu (?:di ?sana|di ?sini|di ?situ)|(?:kamu )?(?:dengar|denger)(?: aku| saya)?(?: gak| nggak| tidak| ga)?|tes(?: tes)*)"),
    ("sapa", rf"{_HELLO}(?: {_HELLO})*"),
    ("makasih", r"(?:(?:oke|ok|baik) )?(?:terima ?kasih|makasih|makasi|thanks|thank you|trims)(?: banyak)?"),
    ("siapa", r"(?:kamu (?:itu )?siapa|siapa (?:kamu|namamu|nama kamu)|namamu siapa|nama kamu siapa)"),
    ("jam", r"(?:sekarang )?(?:jam|pukul) berapa(?: sekarang)?"),
    ("tanggal", r"(?:(?:sekarang|hari ini) )?(?:tanggal berapa|hari apa)(?: (?:sekarang|hari ini|ini))?"),
]

REPLIES: dict[str, tuple[str, ...]] = {
    "sapa": ("Hai, aku di sini.", "Halo, ada yang bisa kubantu?", "Hai. Mau mengerjakan apa?", "Halo, senang mendengarmu.", "Ya, aku mendengarkan."),
    "pagi": ("Selamat pagi. Semoga harimu lancar.", "Pagi. Mau mulai dari mana hari ini?", "Selamat pagi, aku siap membantu.",
             "Pagi. Jangan lupa sarapan, ya."),
    "siang": ("Selamat siang. Ada yang bisa kubantu?", "Siang. Sudah makan, belum?", "Selamat siang, aku siap.",
              "Siang. Jangan lupa minum air."),
    "sore": ("Selamat sore. Bagaimana harimu?", "Sore. Masih semangat?", "Selamat sore, ada yang perlu kubantu?",
             "Sore. Jangan lupa istirahat sebentar."),
    "malam": ("Selamat malam. Ada yang bisa kubantu?", "Malam. Masih sibuk, ya?", "Selamat malam, aku di sini.",
              "Malam. Jangan terlalu larut, ya."),
    "tidur": ("Selamat tidur. Istirahat yang nyenyak.", "Selamat istirahat. Sampai besok.", "Tidur yang nyenyak, ya.",
              "Selamat tidur, mimpi indah."),
    "kabar": ("Baik, terima kasih. Kamu sendiri bagaimana?", "Aku baik dan siap membantu. Kamu apa kabar?",
              "Baik sekali. Harimu bagaimana?", "Aku baik. Semoga kamu juga."),
    "hadir": ("Aku di sini.", "Ya, aku dengar.", "Jelas, aku mendengarkan.", "Ada. Silakan bicara."),
    "makasih": ("Sama-sama.", "Dengan senang hati.", "Sama-sama. Panggil saja kalau perlu lagi.", "Iya, sama-sama."),
    "siapa": ("Aku Xena, asistenmu di notch.", "Namaku Xena. Aku menemanimu dari notch ini.", "Aku Xena, siap membantumu.",
              "Xena. Asisten kecil di bagian atas layarmu."),
}

_DAYS = ("Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu")
_MONTHS = ("Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus", "September", "Oktober", "November", "Desember")


def match(text: str) -> str | None:
    """Jenis ucapan umum, atau None bila harus dijawab AI."""
    if len(text) > 60:
        return None
    words = " ".join(re.sub(r"[^\w\s]", " ", text.lower()).split())
    bare = " ".join(w for w in words.split() if not re.fullmatch(_NAME, w))
    if not bare:
        return "sapa" if words else None  # hanya memanggil nama
    bare = re.sub(rf"(?: {_SOFT})+$", "", bare)
    return next((intent for intent, pattern in _PATTERNS if re.fullmatch(pattern, bare)), None)


def fixed_phrases() -> list[str]:
    return [phrase for group in REPLIES.values() for phrase in group]


class QuickReplies:
    def __init__(self, *, now: Callable[[], datetime] = datetime.now, choose: Callable[[list[str]], str] = random.choice) -> None:
        self._now, self._choose = now, choose
        self._last: dict[str, str] = {}

    def answer(self, text: str) -> str | None:
        intent = match(text)
        if intent is None:
            return None
        if intent == "jam":
            now = self._now()
            return f"Sekarang jam {now.hour} tepat." if now.minute == 0 else f"Sekarang jam {now.hour} lewat {now.minute} menit."
        if intent == "tanggal":
            now = self._now()
            return f"Hari ini {_DAYS[now.weekday()]}, {now.day} {_MONTHS[now.month - 1]} {now.year}."
        options = [p for p in REPLIES[intent] if p != self._last.get(intent)]  # tidak mengulang yang barusan
        self._last[intent] = chosen = self._choose(options)
        return chosen
