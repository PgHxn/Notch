"""Saring data sensitif (PIN, password, kunci API, nomor kartu) sebelum teks keluar ke provider mana pun.

Berbasis pola, jadi TIDAK menjamin 100%: data sensitif yang ditulis bebas dalam kalimat
bisa saja lolos. Jalur yang pasti tidak keluar dari laptop hanya Ollama lokal.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

PLACEHOLDER = "[disembunyikan]"

# Format kunci/token yang dikenal.
_SECRET_PATTERNS = [
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S),
    re.compile(r"\bsk-(?:proj-|ant-|or-v1-)?[A-Za-z0-9_\-]{16,}"),
    re.compile(r"\bAIza[0-9A-Za-z_\-]{30,}"),
    re.compile(r"\bgsk_[A-Za-z0-9]{20,}"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}"),
    re.compile(r"\bxox[abprs]-[A-Za-z0-9\-]{10,}"),
    re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    re.compile(r"\beyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}"),
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._\-]{16,}"),
]

# Deretan 13-19 digit (boleh dipisah spasi/strip): nomor kartu atau NIK.
_DIGIT_RUN = re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)")

# STRICT: nilai setelahnya disembunyikan jika ada pemisah eksplisit (: = adalah yaitu is)
# ATAU nilainya tidak murni huruf (mengandung angka/simbol). LOOSE: hanya jika ada pemisah eksplisit.
_STRICT = r"(?:password|passwd|pwd|kata\s*sandi|katasandi|sandi|passcode|pin|otp|cvv|cvc)"
_LOOSE = r"(?:token|secret|api[\s_-]?key|apikey|kunci(?:\s+api)?|private\s+key)"
_KEYWORD = re.compile(rf"(?i)\b(?:(?P<strict>{_STRICT})|(?P<loose>{_LOOSE}))\b")

_SEPARATOR_WORDS = {"adalah", "yaitu", "ialah", "is"}
_FILLER = {
    "saya", "aku", "ku", "kamu", "nya", "itu", "ini", "my", "the", "dan", "yang", "atm", "kartu", "bank",
    "akun", "email", "wifi", "wi-fi", "login", "rekening", "laptop", "hp", "ponsel", "telepon", "baru",
    "lama", "untuk", "di", "ke", "dari", "jadi", "menjadi", "nomor", "no", "kode", "admin", "user", "api",
}
_MAX_LOOKAHEAD = 4
_TOKEN = re.compile(r"\S+")
_LEADING = "\"'`:="
_TRAILING = ".,;!?)]}\"'`"


def _luhn_ok(digits: str) -> bool:
    total, alt = 0, False
    for ch in reversed(digits):
        d = int(ch)
        if alt:
            d *= 2
            if d > 9:
                d -= 9
        total += d
        alt = not alt
    return total % 10 == 0


def _keyword_spans(text: str) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    for kw in _KEYWORD.finditer(text):
        strict = kw.group("strict") is not None
        explicit = bool(re.match(r"\s*[:=]", text[kw.end():]))
        seen = 0
        for tok in _TOKEN.finditer(text, kw.end()):
            if seen >= _MAX_LOOKAHEAD:
                break
            seen += 1
            raw = tok.group(0)
            if PLACEHOLDER in raw:
                break  # sudah disaring
            lead = len(raw) - len(raw.lstrip(_LEADING))
            core = raw[lead:].rstrip(_TRAILING)
            low = core.lower()
            if not core or low in _SEPARATOR_WORDS:
                explicit = True
                continue
            if raw.rstrip(_TRAILING).endswith((":", "=")):
                explicit = True  # label berakhiran titik dua, mis. "ATM:"
                continue
            if low in _FILLER:
                continue
            parts = [x for x in low.replace("wi-fi", "wifi").split("-") if x]
            if "-" in core and parts and all(x in _FILLER for x in parts):
                continue  # "ATM-ku", "wi-fi-ku", "-nya": kata penjelas dengan tanda hubung, bukan nilainya
            looks_secret = len(core) >= 3 and any(not c.isalpha() for c in core)
            if explicit or (strict and looks_secret):
                spans.append((tok.start() + lead, tok.start() + lead + len(core)))
            break
    return spans


@dataclass(frozen=True)
class RedactResult:
    text: str
    count: int


def redact_text(text: str) -> RedactResult:
    count = 0
    for pattern in _SECRET_PATTERNS:
        text, n = pattern.subn(PLACEHOLDER, text)
        count += n

    def digit_run(match: re.Match[str]) -> str:
        nonlocal count
        digits = re.sub(r"\D", "", match.group(0))
        if len(digits) == 16 or (13 <= len(digits) <= 19 and _luhn_ok(digits)):
            count += 1
            return PLACEHOLDER
        return match.group(0)

    text = _DIGIT_RUN.sub(digit_run, text)

    last_start = len(text) + 1
    for start, end in sorted(_keyword_spans(text), reverse=True):
        if end > last_start:
            continue  # tumpang tindih dengan span lain
        text = text[:start] + PLACEHOLDER + text[end:]
        last_start = start
        count += 1
    return RedactResult(text, count)


_OCR_DIGITS = str.maketrans("OoIl|", "00111")


def sensitive_spans(text: str) -> list[tuple[int, int]]:
    """Posisi data sensitif tanpa mengubah teks. Dipakai untuk menghitamkan cuplikan layar.
    Juga memeriksa salinan dengan huruf yang sering salah dibaca OCR sebagai angka (O, I, l)."""
    looks_numeric = lambda m: m.group(0).translate(_OCR_DIGITS) if sum(c.isdigit() for c in m.group(0)) >= 2 else m.group(0)
    spans: list[tuple[int, int]] = []
    for candidate in {text, _TOKEN.sub(looks_numeric, text)}:  # panjangnya sama, jadi posisi tetap cocok
        for pattern in _SECRET_PATTERNS:
            spans += [m.span() for m in pattern.finditer(candidate)]
        for match in _DIGIT_RUN.finditer(candidate):
            digits = re.sub(r"\D", "", match.group(0))
            if len(digits) == 16 or (13 <= len(digits) <= 19 and _luhn_ok(digits)):
                spans.append(match.span())
        spans += _keyword_spans(candidate)
    return sorted(set(spans))


def redact(text: str) -> str:
    return redact_text(text).text
