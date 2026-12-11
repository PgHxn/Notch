"""Katalog aksi Xena: apa yang boleh dilakukan, tier izinnya, validasi argumen, dan teks hasilnya.

Tier 1 = otomatis (hanya membaca), Tier 2 = tanya dulu (boleh "Selalu izinkan"),
Tier 3 = wajib izin manual tiap kali (belum ada aksinya; infrastruktur untuk Step 5).

Aksi "island" dijalankan oleh frontend notch lewat Tauri `invoke`; aksi "local" dijalankan
langsung oleh Xena Core.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Callable

TIER_AUTO = 1
TIER_ASK = 2
TIER_ALWAYS_ASK = 3

WHERE_ISLAND = "island"
WHERE_LOCAL = "local"

DEFAULT_REMIND_HOUR = 8  # sama dengan widget Tugas: tenggat tanpa jam = 08.00

_DAYS = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]
_MONTHS = [
    "Januari", "Februari", "Maret", "April", "Mei", "Juni",
    "Juli", "Agustus", "September", "Oktober", "November", "Desember",
]


class ActionError(ValueError):
    """Argumen aksi tidak valid. Pesannya aman ditampilkan ke pengguna dan model."""


@dataclass(frozen=True)
class Param:
    name: str
    kind: str  # "int" | "bool" | "str" | "enum" | "when"
    doc: str
    required: bool = True
    low: int | None = None
    high: int | None = None
    choices: tuple[str, ...] = ()
    max_len: int = 200


@dataclass(frozen=True)
class ActionSpec:
    id: str
    tier: int
    where: str
    doc: str  # satu baris untuk daftar aksi di prompt model
    describe: Callable[[dict], str]  # judul Kartu Izin
    summarize: Callable[[dict, dict], str]  # (args, data) -> kalimat hasil untuk pengguna/model
    params: tuple[Param, ...] = ()
    untrusted: bool = False  # hasilnya memuat teks dari luar (notifikasi, tugas, judul lagu)
    wire: Callable[[dict], dict] | None = None  # ubah args sebelum dikirim ke notch


# ── Validasi argumen ────────────────────────────────────────
_TRUE = {"true", "ya", "iya", "on", "nyala", "aktif", "1", "yes"}
_FALSE = {"false", "tidak", "off", "mati", "nonaktif", "0", "no"}
_WHEN = re.compile(r"^(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{1,2}):(\d{2}))?$")


def _coerce_int(p: Param, value: Any) -> int:
    if isinstance(value, bool):
        raise ActionError(f'Parameter "{p.name}" harus berupa angka.')
    if isinstance(value, (int, float)):
        if not math.isfinite(value):
            raise ActionError(f'Parameter "{p.name}" harus berupa angka.')
        number = int(round(value))
    elif isinstance(value, str) and re.fullmatch(r"\s*-?\d+(?:[.,]\d+)?\s*(?:%|persen)?\s*", value):
        number = int(round(float(re.sub(r"[^\d.,-]", "", value).replace(",", "."))))
    else:
        raise ActionError(f'Parameter "{p.name}" harus berupa angka.')
    if p.low is not None:
        number = max(p.low, number)
    if p.high is not None:
        number = min(p.high, number)
    return number


def _coerce_bool(p: Param, value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        low = value.strip().lower()
        if low in _TRUE:
            return True
        if low in _FALSE:
            return False
    raise ActionError(f'Parameter "{p.name}" harus true atau false.')


def _coerce_str(p: Param, value: Any) -> str:
    if not isinstance(value, str):
        raise ActionError(f'Parameter "{p.name}" harus berupa teks.')
    text = " ".join(value.split())
    if any(ord(c) < 32 for c in text):
        raise ActionError(f'Parameter "{p.name}" berisi karakter tidak valid.')
    if len(text) > p.max_len:
        raise ActionError(f'Parameter "{p.name}" terlalu panjang (maksimal {p.max_len} karakter).')
    return text


def _coerce_enum(p: Param, value: Any) -> str:
    if isinstance(value, str) and value.strip().lower() in p.choices:
        return value.strip().lower()
    raise ActionError(f'Parameter "{p.name}" harus salah satu dari: {", ".join(p.choices)}.')


def _coerce_when(p: Param, value: Any, now: datetime) -> str:
    """Tenggat: 'YYYY-MM-DD' atau 'YYYY-MM-DD HH:MM' (waktu setempat). Hasil dinormalkan."""
    if not isinstance(value, str):
        raise ActionError(f'Parameter "{p.name}" harus berformat YYYY-MM-DD atau YYYY-MM-DD HH:MM.')
    m = _WHEN.match(value.strip())
    if not m:
        raise ActionError(f'Parameter "{p.name}" harus berformat YYYY-MM-DD atau YYYY-MM-DD HH:MM.')
    year, month, day = int(m.group(1)), int(m.group(2)), int(m.group(3))
    has_time = m.group(4) is not None
    hour, minute = (int(m.group(4)), int(m.group(5))) if has_time else (DEFAULT_REMIND_HOUR, 0)
    try:
        due = datetime(year, month, day, hour, minute)
    except ValueError:
        raise ActionError(f'Tanggal pada "{p.name}" tidak valid.') from None
    if has_time:
        if due < now - timedelta(minutes=1):
            raise ActionError("Tenggat sudah lewat. Pakai waktu yang akan datang.")
    elif due.date() < now.date():
        raise ActionError("Tenggat sudah lewat. Pakai tanggal hari ini atau setelahnya.")
    return due.strftime("%Y-%m-%d %H:%M") if has_time else due.strftime("%Y-%m-%d")


def validate_args(spec: ActionSpec, raw: Any, now: datetime) -> dict:
    """Validasi dan normalkan argumen. Kunci asing dibuang; nilai di luar rentang dipotong."""
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise ActionError("Argumen aksi harus berupa objek JSON.")
    clean: dict = {}
    for p in spec.params:
        value = raw.get(p.name)
        if value is None or (isinstance(value, str) and not value.strip() and p.kind != "str"):
            if p.required:
                raise ActionError(f'Parameter "{p.name}" wajib diisi.')
            continue
        if p.kind == "int":
            clean[p.name] = _coerce_int(p, value)
        elif p.kind == "bool":
            clean[p.name] = _coerce_bool(p, value)
        elif p.kind == "enum":
            clean[p.name] = _coerce_enum(p, value)
        elif p.kind == "when":
            clean[p.name] = _coerce_when(p, value, now)
        else:
            text = _coerce_str(p, value)
            if not text:
                if p.required:
                    raise ActionError(f'Parameter "{p.name}" wajib diisi.')
                continue
            clean[p.name] = text
    return clean


def preview_text(spec: ActionSpec, args: dict) -> str:
    """Baris teknis untuk Kartu Izin: nama aksi + argumen persis yang akan dijalankan."""
    inner = ", ".join(f"{k}={v!r}" for k, v in args.items())
    return f"{spec.id}({inner})"


# ── Format teks ─────────────────────────────────────────────
def clip(text: object, limit: int) -> str:
    s = " ".join(str(text).split())
    return s if len(s) <= limit else s[: limit - 1].rstrip() + "…"


def _onoff(value: object) -> str:
    return "aktif" if value else "mati"


def _fmt_due(due_ms: object, has_time: object) -> str | None:
    if not isinstance(due_ms, (int, float)) or isinstance(due_ms, bool):
        return None
    try:
        d = datetime.fromtimestamp(due_ms / 1000)
    except (OverflowError, OSError, ValueError):
        return None
    base = f"{d.day} {_MONTHS[d.month - 1]} {d.year}"
    return f"{base} {d:%H:%M}" if has_time else base


def format_date_id(now: datetime) -> str:
    return f"{_DAYS[now.weekday()]}, {now.day} {_MONTHS[now.month - 1]} {now.year} pukul {now:%H:%M}"


def _rows(data: dict, key: str) -> list[dict]:
    rows = data.get(key)
    return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []


# ── Ringkasan hasil per aksi ────────────────────────────────
def _sum_status(args: dict, d: dict) -> str:
    parts = []
    if "cpu_percent" in d:
        parts.append(f"CPU {d['cpu_percent']:.0f}%")
    if "ram_percent" in d:
        ram = f"RAM {d['ram_percent']:.0f}%"
        if "ram_used_gb" in d and "ram_total_gb" in d:
            ram += f" ({d['ram_used_gb']:.1f} dari {d['ram_total_gb']:.1f} GB)"
        parts.append(ram)
    battery = d.get("battery_percent")
    if battery is None:
        parts.append("tidak ada baterai (PC desktop)")
    else:
        state = "sedang diisi" if d.get("charging") else "tidak diisi"
        parts.append(f"baterai {battery:.0f}% ({state})")
    return ", ".join(parts) + "."


def _sum_time(args: dict, d: dict) -> str:
    return f"Sekarang {d.get('text', '-')}."


def _sum_controls(args: dict, d: dict) -> str:
    vol = f"Volume {d.get('volume')}%" + (" (dibisukan)" if d.get("muted") else "")
    return (
        f"{vol}, kecerahan layar {d.get('brightness')}%, "
        f"Pelindung Mata (Night Light) {_onoff(d.get('night_light'))}, "
        f"Jangan Ganggu {_onoff(d.get('dnd'))}."
    )


def _sum_now_playing(args: dict, d: dict) -> str:
    if not d.get("has_session") or not d.get("title"):
        return "Tidak ada lagu yang sedang diputar."
    who = f" oleh {clip(d['artist'], 60)}" if d.get("artist") else ""
    app = f" di {clip(d['app'], 30)}" if d.get("app") else ""
    state = "Sedang diputar" if d.get("playing") else "Dijeda"
    return f'{state}: "{clip(d["title"], 80)}"{who}{app}.'


def _sum_weather(args: dict, d: dict) -> str:
    if "temp" not in d:
        return "Data cuaca belum tersedia."
    where = f" di {clip(d['city'], 40)}" if d.get("city") else ""
    cond = f"{clip(d['condition'], 30)}, " if d.get("condition") else ""
    age = d.get("updated_min_ago")
    fresh = f" (diperbarui {age} menit lalu)" if isinstance(age, int) and age >= 1 else ""
    return f"Cuaca{where}: {cond}{d['temp']}°C{fresh}."


def _sum_todo_list(args: dict, d: dict) -> str:
    items = _rows(d, "items")
    if not items:
        return "Daftar tugas kosong."
    open_items = [t for t in items if not t.get("done")]
    done_n = len(items) - len(open_items)
    lines = []
    for i, t in enumerate(open_items, 1):
        due = _fmt_due(t.get("due_ms"), t.get("has_time"))
        extra = f" (tenggat {due})" if due else ""
        lines.append(f"{i}. {clip(t.get('text', ''), 100)}{extra}")
    head = f"Ada {len(open_items)} tugas aktif" + (f" dan {done_n} selesai" if done_n else "")
    return head + (":\n" + "\n".join(lines) if lines else ".")


def _sum_notifications(args: dict, d: dict) -> str:
    items = _rows(d, "items")
    if not items:
        return "Tidak ada notifikasi."
    lines = []
    for n in items:
        app = clip(n.get("app", ""), 24)
        title = clip(n.get("title", ""), 60)
        msg = clip(n.get("message", ""), 120)
        text = " — ".join(x for x in (title, msg) if x)
        mark = "• " if n.get("unread") else "- "
        lines.append(f"{mark}[{app}] {text}".rstrip())
    return f"{len(items)} notifikasi terbaru:\n" + "\n".join(lines)


def _sum_volume_set(args: dict, d: dict) -> str:
    vol = d.get("volume", args.get("level"))
    return f"Volume laptop diatur ke {vol}%" + (" (masih dibisukan)." if d.get("muted") else ".")


def _sum_volume_adjust(args: dict, d: dict) -> str:
    word = "dinaikkan" if args.get("delta", 0) >= 0 else "diturunkan"
    return f"Volume {word} ke {d.get('volume')}%" + (" (masih dibisukan)." if d.get("muted") else ".")


def _sum_mute(args: dict, d: dict) -> str:
    return "Suara laptop dibisukan." if d.get("muted") else "Suara laptop dihidupkan kembali."


def _sum_brightness(args: dict, d: dict) -> str:
    return f"Kecerahan layar diatur ke {d.get('brightness', args.get('level'))}%."


def _sum_night(args: dict, d: dict) -> str:
    on = d.get("enabled", args.get("enabled"))
    return "Pelindung Mata (Night Light) dinyalakan." if on else "Pelindung Mata (Night Light) dimatikan."


def _sum_dnd(args: dict, d: dict) -> str:
    on = d.get("enabled", args.get("enabled"))
    return "Mode Jangan Ganggu diaktifkan." if on else "Mode Jangan Ganggu dimatikan."


def _sum_media(label: str) -> Callable[[dict, dict], str]:
    return lambda args, d: f"Perintah {label} sudah dikirim ke pemutar media."


def _sum_todo_add(args: dict, d: dict) -> str:
    due = _fmt_due(d.get("due_ms"), d.get("has_time"))
    extra = f" dengan tenggat {due}" if due else ""
    return f'Tugas "{clip(args.get("text", ""), 80)}" ditambahkan{extra}.'


def _sum_todo_complete(args: dict, d: dict) -> str:
    return f'Tugas "{clip(d.get("text", args.get("text", "")), 80)}" ditandai selesai.'


# ── Judul Kartu Izin ────────────────────────────────────────
def _d_volume_set(a: dict) -> str:
    return f"Atur volume laptop ke {a['level']}%"


def _d_volume_adjust(a: dict) -> str:
    return f"{'Naikkan' if a['delta'] >= 0 else 'Turunkan'} volume laptop {abs(a['delta'])} poin"


def _d_mute(a: dict) -> str:
    if "muted" not in a:
        return "Bisukan atau hidupkan suara laptop"
    return "Bisukan suara laptop" if a["muted"] else "Hidupkan suara laptop"


def _d_brightness(a: dict) -> str:
    return f"Atur kecerahan layar ke {a['level']}%"


def _d_night(a: dict) -> str:
    return "Nyalakan Pelindung Mata (Night Light)" if a["enabled"] else "Matikan Pelindung Mata (Night Light)"


def _d_dnd(a: dict) -> str:
    return "Aktifkan mode Jangan Ganggu" if a["enabled"] else "Matikan mode Jangan Ganggu"


def _d_todo_add(a: dict) -> str:
    return f'Tambah tugas "{clip(a["text"], 60)}"'


def _d_todo_complete(a: dict) -> str:
    return f'Tandai tugas "{clip(a["text"], 60)}" selesai'


def _d_const(text: str) -> Callable[[dict], str]:
    return lambda a: text


# ── Konversi args -> data yang dikirim ke notch ─────────────
def _wire_todo_add(a: dict) -> dict:
    out = {"text": a["text"], "priority": a.get("priority", "medium"), "due_ms": None, "has_time": False}
    due = a.get("due")
    if due:
        has_time = " " in due
        stamp = datetime.strptime(due, "%Y-%m-%d %H:%M" if has_time else "%Y-%m-%d")
        if not has_time:
            stamp = stamp.replace(hour=DEFAULT_REMIND_HOUR)
        out["due_ms"] = int(stamp.timestamp() * 1000)
        out["has_time"] = has_time
    return out


_LEVEL = Param("level", "int", "0-100", low=0, high=100)

_SPECS = [
    # Tier 1: otomatis
    ActionSpec(
        "system.status", TIER_AUTO, WHERE_LOCAL,
        "cek pemakaian CPU, RAM, dan baterai laptop",
        _d_const("Cek status sistem"), _sum_status,
    ),
    ActionSpec(
        "time.now", TIER_AUTO, WHERE_LOCAL,
        "cek hari, tanggal, dan jam sekarang",
        _d_const("Cek waktu"), _sum_time,
    ),
    ActionSpec(
        "controls.get", TIER_AUTO, WHERE_ISLAND,
        "cek volume, kecerahan, Night Light, dan Jangan Ganggu saat ini",
        _d_const("Cek pengaturan laptop"), _sum_controls,
    ),
    ActionSpec(
        "media.now_playing", TIER_AUTO, WHERE_ISLAND,
        "cek lagu yang sedang diputar",
        _d_const("Cek lagu yang diputar"), _sum_now_playing, untrusted=True,
    ),
    ActionSpec(
        "weather.current", TIER_AUTO, WHERE_ISLAND,
        "cek cuaca di lokasi pengguna",
        _d_const("Cek cuaca"), _sum_weather,
    ),
    ActionSpec(
        "todo.list", TIER_AUTO, WHERE_ISLAND,
        "baca daftar tugas (todo)",
        _d_const("Baca daftar tugas"), _sum_todo_list, untrusted=True,
    ),
    ActionSpec(
        "notifications.list", TIER_AUTO, WHERE_ISLAND,
        "baca notifikasi terbaru di laptop",
        _d_const("Baca notifikasi"), _sum_notifications, untrusted=True,
    ),
    # Tier 2: tanya dulu
    ActionSpec(
        "volume.set", TIER_ASK, WHERE_ISLAND,
        "atur volume laptop ke angka tertentu",
        _d_volume_set, _sum_volume_set, params=(_LEVEL,),
    ),
    ActionSpec(
        "volume.adjust", TIER_ASK, WHERE_ISLAND,
        "naikkan atau turunkan volume laptop dari posisi sekarang (delta negatif = turun)",
        _d_volume_adjust, _sum_volume_adjust,
        params=(Param("delta", "int", "-100 sampai 100", low=-100, high=100),),
    ),
    ActionSpec(
        "volume.mute", TIER_ASK, WHERE_ISLAND,
        "bisukan atau hidupkan suara laptop (tanpa muted = balik status)",
        _d_mute, _sum_mute, params=(Param("muted", "bool", "true = bisukan", required=False),),
    ),
    ActionSpec(
        "brightness.set", TIER_ASK, WHERE_ISLAND,
        "atur kecerahan layar laptop ke angka tertentu",
        _d_brightness, _sum_brightness, params=(_LEVEL,),
    ),
    ActionSpec(
        "night_light.set", TIER_ASK, WHERE_ISLAND,
        "nyalakan atau matikan Pelindung Mata (Night Light, filter cahaya biru)",
        _d_night, _sum_night, params=(Param("enabled", "bool", "true = nyalakan"),),
    ),
    ActionSpec(
        "dnd.set", TIER_ASK, WHERE_ISLAND,
        "aktifkan atau matikan mode Jangan Ganggu",
        _d_dnd, _sum_dnd, params=(Param("enabled", "bool", "true = aktifkan"),),
    ),
    ActionSpec(
        "media.play_pause", TIER_ASK, WHERE_ISLAND,
        "putar atau jeda musik",
        _d_const("Putar atau jeda musik"), _sum_media("putar/jeda"),
    ),
    ActionSpec(
        "media.next", TIER_ASK, WHERE_ISLAND,
        "lompat ke lagu berikutnya",
        _d_const("Lagu berikutnya"), _sum_media("lagu berikutnya"),
    ),
    ActionSpec(
        "media.prev", TIER_ASK, WHERE_ISLAND,
        "kembali ke lagu sebelumnya",
        _d_const("Lagu sebelumnya"), _sum_media("lagu sebelumnya"),
    ),
    ActionSpec(
        "todo.add", TIER_ASK, WHERE_ISLAND,
        "tambah tugas baru; due opsional, waktu setempat",
        _d_todo_add, _sum_todo_add,
        params=(
            Param("text", "str", "isi tugas", max_len=200),
            Param("priority", "enum", "low|medium|high", required=False, choices=("low", "medium", "high")),
            Param("due", "when", "YYYY-MM-DD atau YYYY-MM-DD HH:MM", required=False),
        ),
        wire=_wire_todo_add,
    ),
    ActionSpec(
        "todo.complete", TIER_ASK, WHERE_ISLAND,
        "tandai tugas selesai; text = potongan kata dari isi tugas",
        _d_todo_complete, _sum_todo_complete,
        params=(Param("text", "str", "potongan isi tugas", max_len=200),),
    ),
]

CATALOG: dict[str, ActionSpec] = {s.id: s for s in _SPECS}


def get(action_id: str) -> ActionSpec | None:
    return CATALOG.get(action_id)


def prompt_lines() -> list[str]:
    """Satu baris per aksi untuk prompt model: nama, parameter, fungsi."""
    lines = []
    for spec in _SPECS:
        if spec.params:
            params = ", ".join(
                f"{p.name}{'' if p.required else '?'}: {p.doc}" for p in spec.params
            )
            lines.append(f"- {spec.id} ({params}): {spec.doc}")
        else:
            lines.append(f"- {spec.id}: {spec.doc}")
    return lines
