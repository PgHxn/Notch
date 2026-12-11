"""Bahan pencatat memori: prompt ekstraksi, pembacaan jawaban model, dan perintah "lupakan"."""
from __future__ import annotations

import json
import re

from ..brain.providers.base import ChatMessage
from ..brain.redactor import redact_text
from .store import CATEGORIES, LABELS, is_sensitive

MAX_PER_TURN = 3
MIN_USER_CHARS = 12  # pesan sependek ini jarang memuat hal yang layak diingat

EXTRACT_SYSTEM = (
    "Kamu adalah pencatat memori untuk asisten pribadi bernama Xena. Dari satu percakapan singkat di bawah, "
    "ambil hanya hal baru yang penting dan tahan lama tentang PENGGUNA.\n"
    "Kategori:\n"
    "- fact: fakta pribadi (nama, proyek aktif, preferensi kerja)\n"
    "- style: gaya bicara atau sapaan yang disukai pengguna\n"
    "- habit: kebiasaan harian (jam kerja, pola rutinitas)\n"
    "- routine: rangkaian aksi berulang yang pengguna sebut (misalnya \"mode kerja\" artinya ...)\n"
    "Aturan:\n"
    "- Maksimal 3 butir. Tiap butir satu kalimat pendek Bahasa Indonesia, sudut pandang pihak ketiga "
    "(\"Pengguna ...\").\n"
    "- Jangan catat kata sandi, PIN, kunci API, token, nomor kartu, atau apa pun yang bertanda [disembunyikan].\n"
    "- Jangan catat hal sesaat (cuaca hari ini, pertanyaan sekali pakai), isi dokumen atau file, atau perintah "
    "untuk Xena.\n"
    "- Jika tidak ada yang layak dicatat, jawab [].\n"
    'Jawab HANYA dengan JSON array, contoh: [{"category":"fact","text":"Pengguna bernama Budi."}]'
)

_THINK = re.compile(r"<think>.*?</think>", re.S | re.I)


def worth_extracting(user_text: str) -> bool:
    return len(user_text.strip()) >= MIN_USER_CHARS


def build_messages(user_text: str, assistant_text: str) -> list[ChatMessage]:
    convo = f"Pengguna: {redact_text(user_text).text}\nXena: {redact_text(assistant_text).text}"
    return [ChatMessage("system", EXTRACT_SYSTEM), ChatMessage("user", f"Percakapan:\n{convo}")]


def parse_candidates(raw: str) -> list[tuple[str, str]]:
    """Ambil (kategori, teks) dari jawaban model. Bentuk yang rusak diabaikan, tidak pernah error."""
    text = _THINK.sub("", raw or "")
    start, end = text.find("["), text.rfind("]")
    if start < 0 or end <= start:
        return []
    try:
        data = json.loads(text[start : end + 1])
    except ValueError:
        return []
    out: list[tuple[str, str]] = []
    for item in data if isinstance(data, list) else []:
        if isinstance(item, dict) and item.get("category") in CATEGORIES and isinstance(item.get("text"), str):
            if not is_sensitive(item["text"]):
                out.append((item["category"], item["text"]))
    return out[:MAX_PER_TURN]


def memory_lines(memories) -> list[str]:
    """Baris untuk prompt: kategori + isi, disaring lagi (lapis kirim)."""
    lines = []
    for m in memories:
        text = redact_text(m.text).text
        lines.append(f"[{LABELS[m.category]}] {text}")
    return lines


# ── Perintah "lupakan" ──────────────────────────────────────
FORGET_LAST = "forget_last"
DONT_REMEMBER = "dont_remember"

_FILLER = r"(?:\s+(?:ya|dong|deh|saja|aja|sekarang|please))*"
_FORGET = [
    rf"lupakan\s+(?:itu|ini|yang\s+(?:tadi|barusan)|(?:yang\s+)?barusan|tadi){_FILLER}",
    rf"(?:hapus|buang)\s+(?:yang\s+)?(?:tadi|barusan)(?:\s+(?:kamu|xena))?\s+(?:catat|ingat|simpan){_FILLER}",
    rf"(?:hapus|buang)\s+(?:catatan|ingatan|memori)\s+(?:yang\s+)?(?:tadi|barusan){_FILLER}",
]
_DONT = [
    rf"jangan\s+(?:ingat|catat|simpan)\s+(?:soal|tentang|hal)\s+(?:ini|itu){_FILLER}",
    rf"jangan\s+(?:ingat|catat|simpan)\s+(?:ini|itu){_FILLER}",
    rf"(?:ini|itu)\s+jangan\s+(?:diingat|dicatat|disimpan){_FILLER}",
    rf"jangan\s+(?:masukkan|masukin)\s+(?:ini\s+)?(?:ke\s+)?(?:memori|ingatan){_FILLER}",
]


def _normalize(text: str) -> str:
    t = re.sub(r"[^\w\s]", " ", text.lower())
    t = " ".join(t.split())
    for prefix in ("xena ", "tolong ", "oke ", "ok "):
        while t.startswith(prefix):
            t = t[len(prefix):]
    return t


def parse_command(text: str) -> str | None:
    """Kenali perintah memori yang berdiri sendiri. Kalimat yang lebih panjang bukan perintah."""
    t = _normalize(text)
    if not t or len(t) > 60:
        return None
    if any(re.fullmatch(p, t) for p in _FORGET):
        return FORGET_LAST
    if any(re.fullmatch(p, t) for p in _DONT):
        return DONT_REMEMBER
    return None
