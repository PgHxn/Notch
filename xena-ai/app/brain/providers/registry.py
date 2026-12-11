"""Preset provider dan pembuat objek provider dari konfigurasi."""
from __future__ import annotations

from dataclasses import asdict, dataclass

import httpx

from .gemini import DEFAULT_BASE as GEMINI_BASE
from .gemini import GeminiProvider
from .openai_compat import OpenAICompatProvider

KIND_GEMINI = "gemini"
KIND_OPENAI = "openai_compat"
KINDS = {KIND_GEMINI, KIND_OPENAI}


@dataclass(frozen=True)
class Preset:
    preset: str
    kind: str
    name: str
    base_url: str
    default_model: str
    needs_key: bool = True
    key_url: str | None = None
    note: str | None = None


# Nama model hanyalah saran awal; setelah Tes Koneksi pengguna memilih dari daftar asli provider.
PRESETS: list[Preset] = [
    Preset("gemini", KIND_GEMINI, "Gemini", GEMINI_BASE, "gemini-2.5-flash",
           key_url="https://aistudio.google.com/apikey"),
    Preset("openai", KIND_OPENAI, "OpenAI", "https://api.openai.com/v1", "gpt-4o-mini",
           key_url="https://platform.openai.com/api-keys"),
    Preset("groq", KIND_OPENAI, "Groq", "https://api.groq.com/openai/v1", "llama-3.3-70b-versatile",
           key_url="https://console.groq.com/keys"),
    Preset("openrouter", KIND_OPENAI, "OpenRouter", "https://openrouter.ai/api/v1", "openrouter/auto",
           key_url="https://openrouter.ai/keys"),
    Preset("deepseek", KIND_OPENAI, "DeepSeek", "https://api.deepseek.com/v1", "deepseek-chat",
           key_url="https://platform.deepseek.com/api_keys"),
    Preset("opencode", KIND_OPENAI, "OpenCode Zen", "https://opencode.ai/zen/v1", "",
           key_url="https://opencode.ai/auth",
           note="Hanya model berformat chat/completions yang didukung (mis. model open-source). "
                "Model GPT dan Claude di Zen memakai endpoint lain."),
    Preset("custom", KIND_OPENAI, "Kustom", "", "", needs_key=False,
           note="Isi alamat API yang kompatibel dengan OpenAI (termasuk server lokal)."),
]


def presets_payload() -> list[dict]:
    return [asdict(p) for p in PRESETS]


def build_provider(
    *,
    client: httpx.AsyncClient,
    kind: str,
    name: str,
    base_url: str,
    model: str,
    api_key: str | None,
):
    if kind == KIND_GEMINI:
        return GeminiProvider(client=client, name=name, base_url=base_url, model=model, api_key=api_key)
    if kind == KIND_OPENAI:
        return OpenAICompatProvider(client=client, name=name, base_url=base_url, model=model, api_key=api_key)
    raise ValueError(f"Jenis provider tidak dikenal: {kind}")
