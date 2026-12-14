"""Provider kompatibel OpenAI (OpenAI, Groq, OpenRouter, DeepSeek, OpenCode Zen, server lokal)."""
from __future__ import annotations

import base64

import httpx

from .base import ChatMessage, ErrorKind, ProviderError, request_json

CHAT_TIMEOUT = 60.0
LIST_TIMEOUT = 20.0
MAX_MODELS = 500


def _content(message: ChatMessage) -> str | list:
    if message.image is None:
        return message.content
    url = "data:image/jpeg;base64," + base64.b64encode(message.image).decode("ascii")
    return [{"type": "text", "text": message.content}, {"type": "image_url", "image_url": {"url": url}}]


class OpenAICompatProvider:
    def __init__(
        self,
        *,
        client: httpx.AsyncClient,
        name: str,
        base_url: str,
        model: str,
        api_key: str | None,
    ) -> None:
        self._client = client
        self.label = name
        self._base = base_url.rstrip("/")
        self._model = model
        self._key = api_key

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self._key:
            headers["Authorization"] = f"Bearer {self._key}"
        return headers

    async def chat(self, messages: list[ChatMessage]) -> str:
        body = {
            "model": self._model,
            "messages": [{"role": m.role, "content": _content(m)} for m in messages],
        }
        data = await request_json(
            self._client,
            "POST",
            f"{self._base}/chat/completions",
            label=self.label,
            headers=self._headers(),
            json=body,
            timeout=CHAT_TIMEOUT,
        )
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            raise ProviderError(ErrorKind.UNKNOWN, f"Balasan {self.label} tidak dikenali.") from None
        if isinstance(content, list):  # beberapa provider mengirim potongan bertipe
            content = "".join(p.get("text", "") for p in content if isinstance(p, dict))
        if not isinstance(content, str) or not content.strip():
            raise ProviderError(ErrorKind.UNKNOWN, f"{self.label} mengirim balasan kosong.")
        return content

    async def list_models(self) -> list[str]:
        data = await request_json(
            self._client,
            "GET",
            f"{self._base}/models",
            label=self.label,
            headers=self._headers(),
            timeout=LIST_TIMEOUT,
        )
        items = data.get("data") if isinstance(data, dict) else None
        if not isinstance(items, list):
            raise ProviderError(ErrorKind.UNKNOWN, f"Daftar model {self.label} tidak dikenali.")
        ids = sorted({m["id"] for m in items if isinstance(m, dict) and isinstance(m.get("id"), str)})
        return ids[:MAX_MODELS]
