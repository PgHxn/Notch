"""Provider Google Gemini (API generateContent)."""
from __future__ import annotations

import base64

import httpx

from .base import ChatMessage, ErrorKind, ProviderError, request_json

DEFAULT_BASE = "https://generativelanguage.googleapis.com/v1beta"
CHAT_TIMEOUT = 60.0
LIST_TIMEOUT = 20.0


def _strip_models_prefix(name: str) -> str:
    return name[len("models/"):] if name.startswith("models/") else name


def _parts(message: ChatMessage) -> list[dict]:
    parts: list[dict] = [{"text": message.content}]
    if message.image is not None:
        parts.append({"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(message.image).decode("ascii")}})
    return parts


class GeminiProvider:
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
        self._base = (base_url or DEFAULT_BASE).rstrip("/")
        self._model = _strip_models_prefix(model)
        self._key = api_key

    def _headers(self) -> dict[str, str]:
        # Kunci lewat header (bukan query string) agar tidak masuk URL/log.
        headers = {"Content-Type": "application/json"}
        if self._key:
            headers["x-goog-api-key"] = self._key
        return headers

    async def chat(self, messages: list[ChatMessage]) -> str:
        system = "\n\n".join(m.content for m in messages if m.role == "system")
        contents = [
            {"role": "user" if m.role == "user" else "model", "parts": _parts(m)}
            for m in messages
            if m.role != "system"
        ]
        body: dict = {"contents": contents}
        if system:
            body["systemInstruction"] = {"parts": [{"text": system}]}

        data = await request_json(
            self._client,
            "POST",
            f"{self._base}/models/{self._model}:generateContent",
            label=self.label,
            headers=self._headers(),
            json=body,
            timeout=CHAT_TIMEOUT,
        )

        candidates = data.get("candidates") if isinstance(data, dict) else None
        if not candidates:
            reason = (data.get("promptFeedback") or {}).get("blockReason") if isinstance(data, dict) else None
            if reason:
                raise ProviderError(ErrorKind.BAD_REQUEST, f"{self.label} memblokir permintaan ({reason}).")
            raise ProviderError(ErrorKind.UNKNOWN, f"{self.label} tidak mengirim jawaban.")

        parts = (candidates[0].get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts if isinstance(p, dict))
        if not text.strip():
            finish = candidates[0].get("finishReason")
            hint = f" ({finish})" if finish else ""
            raise ProviderError(ErrorKind.UNKNOWN, f"{self.label} mengirim balasan kosong{hint}.")
        return text

    async def list_models(self) -> list[str]:
        data = await request_json(
            self._client,
            "GET",
            f"{self._base}/models?pageSize=200",
            label=self.label,
            headers=self._headers(),
            timeout=LIST_TIMEOUT,
        )
        items = data.get("models") if isinstance(data, dict) else None
        if not isinstance(items, list):
            raise ProviderError(ErrorKind.UNKNOWN, f"Daftar model {self.label} tidak dikenali.")
        names = [
            _strip_models_prefix(m["name"])
            for m in items
            if isinstance(m, dict)
            and isinstance(m.get("name"), str)
            and "generateContent" in (m.get("supportedGenerationMethods") or [])
        ]
        return sorted(set(names))
