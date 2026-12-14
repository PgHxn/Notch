"""Pengaturan Xena (provider, model offline, dll.) di %APPDATA%\\WindowsIsland\\xena\\settings.json.

API key TIDAK disimpan di sini; lihat secrets_store.py.
"""
from __future__ import annotations

import json
import os
import re
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from urllib.parse import urlparse

from . import config
from .brain.providers.registry import KINDS

OLLAMA_ID = "ollama"
DEFAULT_OLLAMA_URL = "http://127.0.0.1:11434"
DEFAULT_OLLAMA_MODEL = "qwen2.5:3b"
DEFAULT_PTT = "Ctrl+Alt+Space"
STT_MODELS = ("tiny", "base", "small")
STT_ENGINES = ("local", "api")
_VENDOR_FIELDS = ("tts_eleven_voice", "tts_eleven_model", "tts_cartesia_voice", "tts_cartesia_model")
TTS_ENGINES = ("edge", "api", "elevenlabs", "cartesia", "offline")
EDGE_VOICES = ("id-ID-GadisNeural", "id-ID-ArdiNeural")
VOICEPRINT_STRICTNESS = ("longgar", "normal", "ketat")
_PTT_KEY = re.compile(r"^[A-Za-z0-9]{1,12}$")
_PTT_MODS = {"ctrl", "control", "alt", "option", "shift", "super", "win", "meta", "cmd"}


def clean_ptt(value: object) -> str:
    """Kombinasi seperti "Ctrl+Alt+Space": minimal satu modifier dan tepat satu tombol utama."""
    if not isinstance(value, str):
        raise ValueError("Kombinasi tombol tidak valid.")
    parts = [p.strip() for p in value.split("+") if p.strip()]
    mods = [p for p in parts if p.lower() in _PTT_MODS]
    keys = [p for p in parts if p.lower() not in _PTT_MODS]
    if not mods or len(keys) != 1 or not all(_PTT_KEY.match(p) for p in parts) or len(parts) > 4:
        raise ValueError("Pakai minimal satu tombol Ctrl/Alt/Shift/Win ditambah satu tombol lain, mis. Ctrl+Alt+Space.")
    return "+".join(parts)
MAX_PROVIDERS = 12


@dataclass
class ProviderConfig:
    id: str
    kind: str
    name: str
    base_url: str
    model: str
    needs_key: bool = True
    preset: str | None = None


@dataclass
class Settings:
    providers: list[ProviderConfig] = field(default_factory=list)
    active_id: str | None = None  # None = otomatis; "ollama" = Ollama
    fallback_to_ollama: bool = True
    ollama_url: str = DEFAULT_OLLAMA_URL
    ollama_model: str = DEFAULT_OLLAMA_MODEL
    onboarding_dismissed: bool = False
    no_memory_to_cloud: bool = False  # True = ingatan hanya dipakai bersama Ollama lokal
    ptt_shortcut: str = DEFAULT_PTT  # tombol tahan-bicara global
    mic_device: str | None = None  # None = mikrofon bawaan Windows
    stt_model: str = "base"  # tiny | base | small (mesin lokal)
    stt_engine: str = "local"  # local = privat di laptop; api = akurat, audio dikirim ke provider pilihan
    stt_provider_id: str | None = None  # provider (kompatibel OpenAI) untuk STT API, mis. Kenari atau Groq
    stt_api_model: str = ""  # kosong = model lazim untuk provider yang dikenal
    api_daily_minutes: int = 30  # batas menit audio per hari yang boleh dikirim ke provider
    tts_muted: bool = False  # True = balasan hanya teks
    tts_engine: str = "edge"  # edge (online, bawaan) | api (provider pilihan) | offline (suara Windows)
    tts_voice: str = "id-ID-GadisNeural"
    tts_read_all: bool = False  # True = jawaban panjang dibacakan lengkap, bukan diringkas
    tts_provider_id: str | None = None
    tts_api_model: str = ""
    tts_api_voice: str = ""
    tts_api_daily_chars: int = 5000  # batas karakter per hari yang boleh dikirim ke provider untuk suara
    tts_eleven_voice: str = ""  # ID suara; kunci API ada di Credential Manager
    tts_eleven_model: str = ""  # kosong = bawaan
    tts_cartesia_voice: str = ""
    tts_cartesia_model: str = ""
    voiceprint_enabled: bool = False  # True = tombol bicara hanya menerima suara yang terdaftar
    voiceprint_strictness: str = "normal"  # longgar | normal | ketat


def _clean_text(value: object, field_name: str, *, max_len: int, required: bool = True) -> str:
    if not isinstance(value, str):
        if required:
            raise ValueError(f"{field_name} wajib diisi.")
        return ""
    text = value.strip()
    if required and not text:
        raise ValueError(f"{field_name} wajib diisi.")
    if len(text) > max_len:
        raise ValueError(f"{field_name} terlalu panjang (maksimal {max_len} karakter).")
    if any(ord(c) < 32 for c in text):
        raise ValueError(f"{field_name} berisi karakter tidak valid.")
    return text


def clean_url(value: object, field_name: str = "Alamat API") -> str:
    url = _clean_text(value, field_name, max_len=300)
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError(f"{field_name} harus diawali http:// atau https://")
    return url.rstrip("/")


def clean_api_key(value: object) -> str:
    key = _clean_text(value, "Kunci API", max_len=512)
    if any(c.isspace() for c in key):
        raise ValueError("Kunci API tidak boleh berisi spasi.")
    return key


def provider_from_input(data: object, existing_ids: set[str]) -> ProviderConfig:
    """Validasi input provider dari UI. `id` kosong = provider baru."""
    if not isinstance(data, dict):
        raise ValueError("Data provider tidak valid.")
    kind = data.get("kind")
    if kind not in KINDS:
        raise ValueError("Jenis provider tidak dikenal.")
    pid = data.get("id")
    if pid:
        if not isinstance(pid, str) or pid not in existing_ids:
            raise ValueError("Provider tidak ditemukan.")
    else:
        pid = uuid.uuid4().hex[:8]
    preset = data.get("preset")
    return ProviderConfig(
        id=pid,
        kind=kind,
        name=_clean_text(data.get("name"), "Nama", max_len=40),
        base_url=clean_url(data.get("base_url")),
        model=_clean_text(data.get("model"), "Model", max_len=120, required=False),
        needs_key=bool(data.get("needs_key", True)),
        preset=preset if isinstance(preset, str) and len(preset) <= 20 else None,
    )


def _load_chars(value: object, default: int) -> int:
    ok = isinstance(value, int) and not isinstance(value, bool) and 500 <= value <= 200000
    return value if ok else default  # type: ignore[return-value]


def _load_engine(value: object, default: str) -> str:
    if value == "groq":  # nilai lama sebelum pilihannya jadi "api"
        return "api"
    return value if value in STT_ENGINES else default  # type: ignore[return-value]


def _load_minutes(value: object, default: int) -> int:
    ok = isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= 600
    return value if ok else default  # type: ignore[return-value]


def _load_ptt(value: object) -> str:
    try:
        return clean_ptt(value)
    except ValueError:
        return DEFAULT_PTT


class SettingsStore:
    def __init__(self, path: Path | None = None) -> None:
        self._path = path or (config.data_dir() / "settings.json")
        self._settings = self._load()

    @property
    def settings(self) -> Settings:
        return self._settings

    def _load(self) -> Settings:
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return Settings()
        except (OSError, ValueError):
            # File rusak: simpan salinannya, mulai dari bawaan.
            try:
                os.replace(self._path, self._path.with_suffix(".json.bak"))
            except OSError:
                pass
            return Settings()
        if not isinstance(raw, dict):
            return Settings()
        providers = []
        for p in raw.get("providers", []):
            try:
                providers.append(ProviderConfig(**p))
            except TypeError:
                continue
        defaults = Settings()
        return Settings(
            providers=providers[:MAX_PROVIDERS],
            active_id=raw.get("active_id") if isinstance(raw.get("active_id"), str) else None,
            fallback_to_ollama=bool(raw.get("fallback_to_ollama", defaults.fallback_to_ollama)),
            ollama_url=raw.get("ollama_url") if isinstance(raw.get("ollama_url"), str) else defaults.ollama_url,
            ollama_model=raw.get("ollama_model") if isinstance(raw.get("ollama_model"), str) else defaults.ollama_model,
            onboarding_dismissed=bool(raw.get("onboarding_dismissed", False)),
            no_memory_to_cloud=bool(raw.get("no_memory_to_cloud", False)),
            ptt_shortcut=_load_ptt(raw.get("ptt_shortcut")),
            mic_device=raw.get("mic_device") if isinstance(raw.get("mic_device"), str) else None,
            stt_model=raw.get("stt_model") if raw.get("stt_model") in STT_MODELS else defaults.stt_model,
            stt_engine=_load_engine(raw.get("stt_engine"), defaults.stt_engine),
            stt_provider_id=raw.get("stt_provider_id") if isinstance(raw.get("stt_provider_id"), str) else None,
            stt_api_model=raw.get("stt_api_model") if isinstance(raw.get("stt_api_model"), str) else "",
            api_daily_minutes=_load_minutes(raw.get("api_daily_minutes", raw.get("groq_daily_minutes")), defaults.api_daily_minutes),
            tts_muted=bool(raw.get("tts_muted", False)),
            tts_engine=raw.get("tts_engine") if raw.get("tts_engine") in TTS_ENGINES else defaults.tts_engine,
            tts_voice=raw.get("tts_voice") if raw.get("tts_voice") in EDGE_VOICES else defaults.tts_voice,
            tts_read_all=bool(raw.get("tts_read_all", False)),
            tts_provider_id=raw.get("tts_provider_id") if isinstance(raw.get("tts_provider_id"), str) else None,
            tts_api_model=raw.get("tts_api_model") if isinstance(raw.get("tts_api_model"), str) else "",
            tts_api_voice=raw.get("tts_api_voice") if isinstance(raw.get("tts_api_voice"), str) else "",
            tts_api_daily_chars=_load_chars(raw.get("tts_api_daily_chars"), defaults.tts_api_daily_chars),
            **{name: raw[name] for name in _VENDOR_FIELDS if isinstance(raw.get(name), str)},
            voiceprint_enabled=bool(raw.get("voiceprint_enabled", False)),
            voiceprint_strictness=raw.get("voiceprint_strictness")
            if raw.get("voiceprint_strictness") in VOICEPRINT_STRICTNESS
            else defaults.voiceprint_strictness,
        )

    def save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(asdict(self._settings), ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self._path)

    # ── operasi provider ────────────────────────────────────
    def get_provider(self, provider_id: str | None) -> ProviderConfig | None:
        return next((p for p in self._settings.providers if p.id == provider_id), None)

    def upsert_provider(self, cfg: ProviderConfig) -> None:
        providers = self._settings.providers
        for i, p in enumerate(providers):
            if p.id == cfg.id:
                providers[i] = cfg
                break
        else:
            if len(providers) >= MAX_PROVIDERS:
                raise ValueError(f"Maksimal {MAX_PROVIDERS} provider.")
            providers.append(cfg)
        if self._settings.active_id is None:
            self._settings.active_id = cfg.id
        self.save()

    def delete_provider(self, provider_id: str) -> bool:
        before = len(self._settings.providers)
        self._settings.providers = [p for p in self._settings.providers if p.id != provider_id]
        removed = len(self._settings.providers) != before
        if self._settings.active_id == provider_id:
            self._settings.active_id = None
        if removed:
            self.save()
        return removed

    def select(self, provider_id: str) -> None:
        if provider_id != OLLAMA_ID and self.get_provider(provider_id) is None:
            raise ValueError("Provider tidak ditemukan.")
        self._settings.active_id = provider_id
        self.save()

    def update(self, data: dict) -> None:
        s = self._settings
        if "fallback_to_ollama" in data:
            s.fallback_to_ollama = bool(data["fallback_to_ollama"])
        if "ollama_model" in data:
            s.ollama_model = _clean_text(data["ollama_model"], "Model Ollama", max_len=120)
        if "onboarding_dismissed" in data:
            s.onboarding_dismissed = bool(data["onboarding_dismissed"])
        if "no_memory_to_cloud" in data:
            s.no_memory_to_cloud = bool(data["no_memory_to_cloud"])
        if "ptt_shortcut" in data:
            s.ptt_shortcut = clean_ptt(data["ptt_shortcut"])
        if "mic_device" in data:
            device = data["mic_device"]
            s.mic_device = None if device in (None, "") else _clean_text(device, "Mikrofon", max_len=120)
        if "stt_model" in data:
            if data["stt_model"] not in STT_MODELS:
                raise ValueError("Model suara tidak dikenal.")
            s.stt_model = data["stt_model"]
        if "stt_engine" in data:
            if data["stt_engine"] not in STT_ENGINES:
                raise ValueError("Mesin pengenal suara tidak dikenal.")
            s.stt_engine = data["stt_engine"]
        if "stt_provider_id" in data:
            pid = data["stt_provider_id"]
            if pid in (None, ""):
                s.stt_provider_id = None
            else:
                cfg = self.get_provider(pid) if isinstance(pid, str) else None
                if cfg is None or cfg.kind != "openai_compat":
                    raise ValueError("Provider itu tidak bisa dipakai untuk pengenal suara (harus yang kompatibel OpenAI).")
                s.stt_provider_id = pid
        if "stt_api_model" in data:
            s.stt_api_model = _clean_text(data["stt_api_model"], "Model suara", max_len=120, required=False)
        if "voiceprint_enabled" in data:
            s.voiceprint_enabled = bool(data["voiceprint_enabled"])
        if "voiceprint_strictness" in data:
            if data["voiceprint_strictness"] not in VOICEPRINT_STRICTNESS:
                raise ValueError("Tingkat ketat voiceprint tidak dikenal.")
            s.voiceprint_strictness = data["voiceprint_strictness"]
        if "tts_muted" in data:
            s.tts_muted = bool(data["tts_muted"])
        if "tts_read_all" in data:
            s.tts_read_all = bool(data["tts_read_all"])
        if "tts_engine" in data:
            if data["tts_engine"] not in TTS_ENGINES:
                raise ValueError("Mesin suara balasan tidak dikenal.")
            s.tts_engine = data["tts_engine"]
        if "tts_voice" in data:
            if data["tts_voice"] not in EDGE_VOICES:
                raise ValueError("Suara itu tidak tersedia.")
            s.tts_voice = data["tts_voice"]
        if "tts_provider_id" in data:
            pid = data["tts_provider_id"]
            if pid in (None, ""):
                s.tts_provider_id = None
            else:
                cfg = self.get_provider(pid) if isinstance(pid, str) else None
                if cfg is None or cfg.kind != "openai_compat":
                    raise ValueError("Provider itu tidak bisa dipakai untuk suara (harus yang kompatibel OpenAI).")
                s.tts_provider_id = pid
        if "tts_api_model" in data:
            s.tts_api_model = _clean_text(data["tts_api_model"], "Model suara", max_len=120, required=False)
        if "tts_api_voice" in data:
            s.tts_api_voice = _clean_text(data["tts_api_voice"], "Nama suara", max_len=60, required=False)
        for name in _VENDOR_FIELDS:
            if name in data:
                setattr(s, name, _clean_text(data[name], "Suara atau model", max_len=80, required=False))
        if "tts_api_daily_chars" in data:
            chars = data["tts_api_daily_chars"]
            if isinstance(chars, bool) or not isinstance(chars, int) or not 500 <= chars <= 200000:
                raise ValueError("Batas harian suara API harus 500 sampai 200000 karakter.")
            s.tts_api_daily_chars = chars
        if "api_daily_minutes" in data:
            minutes = data["api_daily_minutes"]
            if isinstance(minutes, bool) or not isinstance(minutes, int) or not 1 <= minutes <= 600:
                raise ValueError("Batas harian harus 1 sampai 600 menit.")
            s.api_daily_minutes = minutes
        self.save()
