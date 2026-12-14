"""Klien Ollama lokal: deteksi, daftar model, chat, dan unload (bebaskan RAM)."""
from __future__ import annotations

from dataclasses import dataclass

import base64

import httpx

from .base import ChatMessage, ErrorKind, ProviderError, request_json

LABEL = "Ollama"
DEFAULT_URL = "http://127.0.0.1:11434"
DETECT_TIMEOUT = 1.5
CHAT_TIMEOUT = 180.0  # muat model dingin di CPU bisa lama
KEEP_ALIVE = "1m"  # model keluar dari RAM 1 menit setelah dipakai


@dataclass(frozen=True)
class OllamaModel:
    name: str
    size: int  # byte di disk, perkiraan kebutuhan RAM


class OllamaClient:
    def __init__(self, client: httpx.AsyncClient, base_url: str = DEFAULT_URL) -> None:
        self._client = client
        self._base = base_url.rstrip("/")
        self.label = LABEL

    async def list_models(self) -> list[OllamaModel]:
        data = await request_json(
            self._client, "GET", f"{self._base}/api/tags", label=LABEL, timeout=DETECT_TIMEOUT
        )
        items = data.get("models") if isinstance(data, dict) else None
        if not isinstance(items, list):
            raise ProviderError(ErrorKind.UNKNOWN, "Daftar model Ollama tidak dikenali.")
        models = []
        for m in items:
            if isinstance(m, dict) and isinstance(m.get("name"), str):
                size = m.get("size")
                models.append(OllamaModel(m["name"], size if isinstance(size, int) else 0))
        return models

    async def loaded(self) -> list[str]:
        data = await request_json(
            self._client, "GET", f"{self._base}/api/ps", label=LABEL, timeout=DETECT_TIMEOUT
        )
        items = data.get("models") if isinstance(data, dict) else None
        if not isinstance(items, list):
            return []
        return [m["name"] for m in items if isinstance(m, dict) and isinstance(m.get("name"), str)]

    async def chat(self, messages: list[ChatMessage], model: str) -> str:
        body = {
            "model": model,
            "messages": [
                {"role": m.role, "content": m.content}
                | ({} if m.image is None else {"images": [base64.b64encode(m.image).decode("ascii")]})
                for m in messages
            ],
            "stream": False,
            "keep_alive": KEEP_ALIVE,
        }
        try:
            data = await request_json(
                self._client, "POST", f"{self._base}/api/chat", label=LABEL, json=body, timeout=CHAT_TIMEOUT
            )
        except ProviderError as exc:
            if exc.kind is ErrorKind.SERVER and "memory" in exc.message.lower():
                raise ProviderError(ErrorKind.MEMORY, "RAM tidak cukup untuk memuat model Ollama.") from None
            if exc.kind is ErrorKind.MODEL:
                raise ProviderError(
                    ErrorKind.MODEL, f"Model '{model}' belum terpasang di Ollama. Jalankan: ollama pull {model}"
                ) from None
            raise
        content = (data.get("message") or {}).get("content") if isinstance(data, dict) else None
        if not isinstance(content, str) or not content.strip():
            raise ProviderError(ErrorKind.UNKNOWN, "Ollama mengirim balasan kosong.")
        return content

    async def unload(self, model: str) -> None:
        """Keluarkan model dari RAM sekarang juga."""
        await request_json(
            self._client,
            "POST",
            f"{self._base}/api/generate",
            label=LABEL,
            json={"model": model, "keep_alive": 0},
            timeout=DETECT_TIMEOUT * 4,
        )
