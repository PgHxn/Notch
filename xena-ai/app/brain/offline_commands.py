"""Mode Perintah Tanpa AI: kata kunci sederhana -> aksi, tanpa model bahasa.

Dipakai sebagai cadangan terakhir saat tidak ada otak AI yang bisa menjawab. `Intent.action`
memakai id yang sama dengan katalog aksi, jadi hasilnya dijalankan lewat ActionRunner
(termasuk Kartu Izin) seperti aksi dari model.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Intent:
    action: str  # id aksi di katalog, mis. "volume.set"
    describe: str
    params: dict = field(default_factory=dict)


_FLAGS = re.IGNORECASE
# Angka mandiri 1-3 digit. Potongan dari angka panjang (PIN, nomor telepon) bukan tingkat volume.
_NUMBER = r"(?<!\d)(\d{1,3})(?!\d)\s*(?:%|persen)?"
_ON = r"(?:nyalakan|aktifkan|hidupkan|nyala|aktif)"
_OFF = r"(?:matikan|nonaktifkan|mati)"

_TODO_ADD = re.compile(
    r"^\s*(?:tolong\s+)?(?:tambah(?:kan)?|buat(?:kan)?)\s+(?:todo|tugas|pengingat)\s*[:\-]?\s+(.+?)\s*$", _FLAGS
)
_TODO_DONE = re.compile(
    r"^\s*(?:tolong\s+)?(?:selesaikan|centang|tandai(?:\s+selesai)?)\s+(?:todo|tugas)\s*[:\-]?\s*"
    r"(.+?)(?:\s+(?:sudah\s+)?selesai)?\s*$",
    _FLAGS,
)
_DND = r"(?:dnd|jangan\s+ganggu|do\s+not\s+disturb)"
_NIGHT = r"(?:night\s*light|mode\s+malam|cahaya\s+malam|pelindung\s+mata)"

_UNMUTE = re.compile(r"\b(?:unmute|suarakan|(?:hidupkan|nyalakan|aktifkan)\s+suara)\b", _FLAGS)
_MUTE = re.compile(r"\b(?:mute|bisukan|senyap)\b", _FLAGS)

_STATUS = re.compile(
    r"\b(?:baterai|battery)\b|\bstatus\s+(?:sistem|laptop|komputer|pc)\b|\b(?:cpu|ram)\b.*\b(?:berapa|terpakai|penuh|pakai)\b",
    _FLAGS,
)
_TIME = re.compile(r"\b(?:jam|pukul|waktu)\s+(?:berapa|sekarang)\b|\btanggal\s+berapa\b|\bhari\s+apa\b", _FLAGS)
_WEATHER = re.compile(r"\b(?:cuaca|suhu)\b", _FLAGS)
_NOW_PLAYING = re.compile(
    r"\b(?:lagu|musik)\s+apa\b|\bsedang\s+(?:diputar|main|dimainkan)\b|\bnow\s+playing\b", _FLAGS
)
_TODO_LIST = re.compile(
    r"\b(?:daftar|lihat|tampilkan|cek|baca)\b.*\b(?:todo|tugas)\b|\b(?:todo|tugas)\s+(?:apa|ku|saya|hari\s+ini)\b",
    _FLAGS,
)
_NOTIF = re.compile(r"\b(?:baca|lihat|tampilkan|cek)\b.*\bnotif(?:ikasi)?\b|\bnotifikasi\s+apa\b", _FLAGS)
_CONTROLS = re.compile(r"\b(?:volume|kecerahan|brightness)\b.*\b(?:berapa|sekarang|saat\s+ini)\b", _FLAGS)


def _clamp(value: int) -> int:
    return max(0, min(100, value))


def parse(text: str) -> Intent | None:
    t = text.strip()
    low = t.lower()
    if not low:
        return None

    m = _TODO_ADD.match(t)
    if m:
        item = m.group(1).strip()
        return Intent("todo.add", f'tambah tugas "{item}"', {"text": item})

    m = _TODO_DONE.match(t)
    if m:
        item = m.group(1).strip()
        return Intent("todo.complete", f'tandai tugas "{item}" selesai', {"text": item})

    for pattern, desc, action in ((_DND, "Jangan Ganggu", "dnd.set"), (_NIGHT, "Night Light", "night_light.set")):
        if re.search(pattern, low, _FLAGS):
            if re.search(_OFF, low, _FLAGS):
                return Intent(action, f"matikan {desc}", {"enabled": False})
            if re.search(_ON, low, _FLAGS):
                return Intent(action, f"nyalakan {desc}", {"enabled": True})

    if re.search(r"\bvolume\b", low):
        m = re.search(_NUMBER, low)
        if m:
            level = _clamp(int(m.group(1)))
            return Intent("volume.set", f"atur volume ke {level}%", {"level": level})
        if re.search(r"naik|besar|keras|tambah", low):
            return Intent("volume.adjust", "naikkan volume", {"delta": 10})
        if re.search(r"turun|kecil|pelan|kurang", low):
            return Intent("volume.adjust", "turunkan volume", {"delta": -10})

    if _UNMUTE.search(low):
        return Intent("volume.mute", "hidupkan kembali suara", {"muted": False})
    if _MUTE.search(low):
        return Intent("volume.mute", "bisukan suara", {"muted": True})

    if re.search(r"kecerahan|brightness|cahaya\s+layar", low):
        m = re.search(_NUMBER, low)
        if m:
            level = _clamp(int(m.group(1)))
            return Intent("brightness.set", f"atur kecerahan ke {level}%", {"level": level})

    if _CONTROLS.search(low):
        return Intent("controls.get", "cek volume dan kecerahan")
    if _NOW_PLAYING.search(low):
        return Intent("media.now_playing", "cek lagu yang diputar")

    if re.search(r"(lagu|musik|media).*(berikut|selanjut|next|skip)|\b(next|skip)\b", low):
        return Intent("media.next", "lagu berikutnya")
    if re.search(r"(lagu|musik|media).*(sebelum|previous|prev)|\b(previous|prev)\b", low):
        return Intent("media.prev", "lagu sebelumnya")
    if re.search(r"\b(pause|jeda|putar|play|lanjutkan)\b", low) and re.search(r"musik|lagu|media", low):
        return Intent("media.play_pause", "putar atau jeda musik")

    if _TODO_LIST.search(low):
        return Intent("todo.list", "baca daftar tugas")
    if _NOTIF.search(low):
        return Intent("notifications.list", "baca notifikasi")
    if _WEATHER.search(low):
        return Intent("weather.current", "cek cuaca")
    if _TIME.search(low):
        return Intent("time.now", "cek waktu")
    if _STATUS.search(low):
        return Intent("system.status", "cek status sistem")

    return None
