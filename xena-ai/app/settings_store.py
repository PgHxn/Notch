"""Pengaturan Xena (provider, model offline, dll.) di %APPDATA%\\WindowsIsland\\xena\\settings.json.

API key TIDAK disimpan di sini; lihat secrets_store.py.
"""
from __future__ import annotations

import json
import os
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from urllib.parse import urlparse

from . import config
from .brain.providers.registry import KINDS

OLLAMA_ID = "ollama"
DEFAULT_OLLAMA_URL = "http://127.0.0.1:11434"
DEFAULT_OLLAMA_MODEL = "qwen2.5:3b"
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
        self.save()
