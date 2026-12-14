"""Teks untuk dibacakan: bersihkan markdown/kode/URL, dan ringkas jawaban panjang jadi 1-2 kalimat inti."""
from __future__ import annotations

import re

MAX_FULL = 300  # jawaban sependek ini dibacakan utuh
MAX_SUMMARY = 240
READ_ALL_LIMIT = 1500  # batas aman satu kali bicara (mode baca lengkap)
SEE_PANEL = "Selengkapnya ada di panel."

_CODE_BLOCK = re.compile(r"```.*?```", re.S)
_INLINE_CODE = re.compile(r"`([^`]*)`")
_LINK = re.compile(r"\[([^\]]+)\]\([^)]*\)")
_URL = re.compile(r"https?://\S+")
_EMOJI = re.compile("[\U0001F000-\U0001FAFF\U00002600-\U000027BF\U0000FE0F\U0000200D]")
_MARKUP = re.compile(r"(?m)^\s{0,3}(?:#{1,6}\s+|>\s?|[-*+]\s+|\d+[.)]\s+)|[*_~]{1,3}")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+|\n+")


def clean(text: str) -> str:
    """Hanya isi yang enak didengar: tanpa blok kode, URL, tanda markdown, atau emoji."""
    t = _CODE_BLOCK.sub(" (ada kode di panel) ", text)
    t = _LINK.sub(r"\1", t)
    t = _URL.sub(" ", t)
    t = _INLINE_CODE.sub(r"\1", t)
    t = _EMOJI.sub("", t)
    t = _MARKUP.sub("", t)
    return t


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENTENCE_END.split(text) if s.strip()]


def to_speech(text: str, *, read_all: bool = False) -> str:
    """Teks yang dibacakan. Jawaban pendek utuh; yang panjang diringkas (kecuali `read_all`)."""
    cleaned = " ".join(clean(text).split())
    if not cleaned:
        return ""
    if read_all:
        return _cut(cleaned, READ_ALL_LIMIT)
    if len(cleaned) <= MAX_FULL:
        return cleaned
    picked: list[str] = []
    for sentence in _sentences(clean(text)):
        sentence = " ".join(sentence.split())
        if len(" ".join(picked + [sentence])) > MAX_SUMMARY and picked:
            break
        picked.append(sentence)
        if len(picked) == 2:
            break
    summary = _cut(" ".join(_ended(x) for x in picked), MAX_SUMMARY)
    return f"{summary} {SEE_PANEL}"


def _cut(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    head = text[:limit]
    end = max(head.rfind(". "), head.rfind("! "), head.rfind("? "))
    if end > limit // 2:
        return head[: end + 1]  # potong di akhir kalimat
    return head.rsplit(" ", 1)[0].rstrip(" ,;:") + "…"


def _ended(sentence: str) -> str:
    return sentence if sentence.endswith((".", "!", "?", ":")) else sentence + "."


# ── Perintah suara tentang cara membaca ─────────────────────
READ_ALL_NOW = "read_all_now"
SUMMARY_MODE = "summary_mode"
STOP_SPEAKING = "stop_speaking"

_FILLER = r"(?:\s+(?:ya|dong|deh|saja|aja|sekarang|please))*"
_READ_ALL = [
    rf"(?:tolong\s+)?bacakan\s+(?:semua|semuanya|lengkap|selengkapnya|jawabannya|jawaban\s+lengkap|yang\s+lengkap){_FILLER}",
    rf"baca\s+(?:semua|semuanya|lengkap|selengkapnya){_FILLER}",
]
_SUMMARY = [rf"ringkas\s+saja{_FILLER}", rf"bacakan\s+(?:ringkasannya|yang\s+singkat|singkat\s+saja){_FILLER}", rf"jangan\s+(?:dibacakan|dibaca)\s+semua{_FILLER}"]
_STOP = [rf"(?:berhenti|stop|diam){_FILLER}", rf"cukup{_FILLER}", rf"berhenti\s+(?:bicara|berbicara|membaca){_FILLER}"]


def _normalize(text: str) -> str:
    t = re.sub(r"[^\w\s]", " ", text.lower())
    t = " ".join(t.split())
    for prefix in ("xena ", "tolong ", "oke ", "ok "):
        while t.startswith(prefix):
            t = t[len(prefix):]
    return t


def parse_speech_command(text: str) -> str | None:
    t = _normalize(text)
    if not t or len(t) > 50:
        return None
    if any(re.fullmatch(p, t) for p in _READ_ALL):
        return READ_ALL_NOW
    if any(re.fullmatch(p, t) for p in _SUMMARY):
        return SUMMARY_MODE
    if any(re.fullmatch(p, t) for p in _STOP):
        return STOP_SPEAKING
    return None


CHUNK_CHARS = 140


def chunk_for_speech(text: str, limit: int = CHUNK_CHARS) -> list[str]:
    """Pecah teks jadi potongan pendek (kalimat) agar suara bisa mulai dari potongan pertama
    selagi potongan berikutnya disiapkan."""
    pieces: list[str] = []
    for sentence in _sentences(text):
        sentence = " ".join(sentence.split())
        while len(sentence) > limit:  # kalimat sangat panjang: potong di koma/spasi
            cut = max(sentence.rfind(", ", 0, limit), sentence.rfind("; ", 0, limit))
            if cut < limit // 3:
                cut = sentence.rfind(" ", 0, limit)
            if cut <= 0:
                cut = limit - 1  # tanpa spasi sama sekali: potong keras tepat di batas
            pieces.append(sentence[: cut + 1].strip())
            sentence = sentence[cut + 1 :].strip()
        if sentence:
            pieces.append(sentence)
    chunks: list[str] = []
    for piece in pieces:
        if chunks and len(chunks[-1]) + 1 + len(piece) <= limit:
            chunks[-1] += " " + piece
        else:
            chunks.append(piece)
    return chunks
