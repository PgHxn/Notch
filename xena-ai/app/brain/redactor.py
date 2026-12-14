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
    re.compile(r"\b(?:sk|rk|pk)_(?:live|test)_[A-Za-z0-9]{16,}"),
    re.compile(r"\b(?:glpat-|npm_|hf_|pypi-|github_pat_)[A-Za-z0-9_\-]{20,}"),
]

# Yang disembunyikan hanya grup "v" (nilainya), sedangkan nama variabelnya tetap terbaca.
_VALUE = r"(?:\"(?P<v1>[^\"\n]+)\"|'(?P<v2>[^'\n]+)'|(?P<v3>[^\s\"',;]+))"
_VALUE_PATTERNS = [
    # Sandi di dalam alamat: postgres://admin:SANDI@host
    re.compile(r"(?i)\b[a-z][a-z0-9+.\-]*://[^\s:/@]*:(?P<v1>[^\s@/]+)@"),
    # Nama variabel yang memuat kata rahasia: DB_PASSWORD=..., "dbPassword": "...", AWS_SECRET_ACCESS_KEY=...
    re.compile(
        r"(?i)(?<![A-Za-z0-9])[A-Za-z0-9_.\-]*"
        r"(?:passwords?|passwd|pwd|passphrase|passcode|katasandi|kata_sandi|secret|token|credential|"
        r"(?:api|access|private|secret|encryption|signing|auth)[_\-]?key)"
        r"(?:[_\-]?(?:key|value|prod|dev|test|live|\d+))?"
        rf"[\"']?[ \t]*(?::=|=>|[:=])[ \t]*{_VALUE}"
    ),
    # Frasa beberapa kata: sembunyikan sampai akhir baris
    re.compile(
        r"(?i)\b(?:passphrase|(?:seed|recovery|secret)[ _\-]?phrase|frasa (?:pemulihan|rahasia)|mnemonic)\b"
        r"\s*(?:[:=]|adalah|yaitu|is)\s*(?P<v1>[^\n]+)"
    ),
]
_NOT_SECRET = {"null", "none", "true", "false", "undefined", "string", "str", "number", "bool", "boolean", "{", "[", "(", "{}", "[]"}

# Kode sekali pakai (OTP): angkanya bisa di depan atau di belakang kalimatnya.
_OTP_CONTEXT = re.compile(
    r"(?i)\b(?:otp|2fa|one[\s\-]time (?:code|password|pin)|verification code|security code|confirmation code|"
    r"authentication code|login code|access code|sign[\s\-]?in code|your (?:[a-z]+ ){0,2}(?:code|pin|password)|code is|"
    r"kode (?:[a-z]+ ){0,2}(?:verifikasi|otentikasi|autentikasi|keamanan|konfirmasi|aktivasi|akses|rahasia|masuk|login|otp|anda|kamu|ini|mu|ku)|"
    r"(?:pin|sandi|password)(?: [a-z]+)? (?:anda|kamu)|"
    r"jangan (?:pernah )?(?:berikan|beritahu|beritahukan|bagikan|sebarkan|kasih)|(?:do not|don't|never) share)(?!\w)"
    r"|\bkode(?:ku|mu|nya)?\s*(?::|adalah|yaitu)?\s*(?=\d{3})"
)
_OTP_CODE = re.compile(r"(?<![\w.,:/\-])(?:[A-Z]{1,2}-)?(?P<code>\d{3}[ \-]\d{3}|\d{4}[ \-]\d{4}|\d{4,8})(?![.,:/\-]?\d|[A-Za-z_])")
_OTP_BEFORE, _OTP_AFTER = 80, 120  # jarak (karakter) angka dari kalimatnya

# Deretan 13-19 digit (boleh dipisah spasi/strip): nomor kartu atau NIK.
_DIGIT_RUN = re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)")

# STRICT: nilai setelahnya disembunyikan jika ada pemisah eksplisit (: = adalah yaitu is)
# ATAU nilainya tidak murni huruf (mengandung angka/simbol). LOOSE: hanya jika ada pemisah eksplisit.
_STRICT = r"(?:password|passwd|pwd|passphrase|kata\s*sandi|katasandi|sandi|passcode|pin|otp|cvv|cvc)(?:ku|mu|nya)?"
_LOOSE = r"(?:token|secret|api[\s_-]?key|apikey|kunci(?:\s+api)?|private\s+key)"
_KEYWORD = re.compile(rf"(?i)\b(?:(?P<strict>{_STRICT})|(?P<loose>{_LOOSE}))\b")

_SEPARATOR_WORDS = {"adalah", "yaitu", "ialah", "is"}
_FILLER = {
    "saya", "aku", "ku", "kamu", "nya", "itu", "ini", "my", "the", "dan", "yang", "atm", "kartu", "bank",
    "akun", "email", "wifi", "wi-fi", "login", "rekening", "laptop", "hp", "ponsel", "telepon", "baru",
    "lama", "untuk", "di", "ke", "dari", "jadi", "menjadi", "nomor", "no", "kode", "admin", "user", "api",
}
_MAX_LOOKAHEAD = 6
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
        passed_word = False  # sudah melewati kata biasa di luar _FILLER, mis. "sandi akun google ..."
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
            looks_secret = len(core) >= 3 and any((c.isdigit() if passed_word else not c.isalpha()) for c in core)
            if low in _NOT_SECRET:
                break
            if explicit or (strict and looks_secret):
                spans.append((tok.start() + lead, tok.start() + lead + len(core)))
                break
            if not strict or raw[-1] in ".!?;" or not core.isalpha():
                break
            passed_word = True
    return spans


@dataclass(frozen=True)
class RedactResult:
    text: str
    count: int


def _value_spans(text: str) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    for pattern in _VALUE_PATTERNS:
        for match in pattern.finditer(text):
            name = match.lastgroup
            if name is None:
                continue
            value = match.group(name)
            if value.lower() not in _NOT_SECRET and not value.startswith(PLACEHOLDER):
                spans.append(match.span(name))
    return spans


def _otp_spans(text: str) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    for context in _OTP_CONTEXT.finditer(text):
        start, end = context.start() - _OTP_BEFORE, context.end() + _OTP_AFTER
        spans += [m.span("code") for m in _OTP_CODE.finditer(text) if m.start() >= start and m.end() <= end]
    return spans


def _digit_spans(text: str) -> list[tuple[int, int]]:
    spans = []
    for match in _DIGIT_RUN.finditer(text):
        digits = re.sub(r"\D", "", match.group(0))
        if len(digits) == 16 or (13 <= len(digits) <= 19 and _luhn_ok(digits)):
            spans.append(match.span())
    return spans


def _all_spans(text: str) -> list[tuple[int, int]]:
    """Semua posisi data sensitif. Satu sumber untuk teks dan cuplikan layar."""
    known = [m.span() for pattern in _SECRET_PATTERNS for m in pattern.finditer(text)]
    return known + _digit_spans(text) + _value_spans(text) + _keyword_spans(text) + _otp_spans(text)


def redact_text(text: str) -> RedactResult:
    merged: list[list[int]] = []
    for start, end in sorted(_all_spans(text)):
        if merged and start < merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    for start, end in reversed(merged):
        text = text[:start] + PLACEHOLDER + text[end:]
    return RedactResult(text, len(merged))


_OCR_DIGITS = str.maketrans("OoIl|", "00111")


def sensitive_spans(text: str) -> list[tuple[int, int]]:
    """Posisi data sensitif tanpa mengubah teks. Dipakai untuk menghitamkan cuplikan layar.
    Juga memeriksa salinan dengan huruf yang sering salah dibaca OCR sebagai angka (O, I, l)."""
    looks_numeric = lambda m: m.group(0).translate(_OCR_DIGITS) if sum(c.isdigit() for c in m.group(0)) >= 2 else m.group(0)
    spans: list[tuple[int, int]] = []
    for candidate in {text, _TOKEN.sub(looks_numeric, text)}:  # panjangnya sama, jadi posisi tetap cocok
        spans += _all_spans(candidate)
    return sorted(set(spans))


def redact(text: str) -> str:
    return redact_text(text).text
