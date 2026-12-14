"""Antarmuka dasar provider AI dan pemetaan error ke pesan Bahasa Indonesia."""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any, Literal, Protocol

import httpx

Role = Literal["system", "user", "assistant"]


@dataclass(frozen=True)
class ChatMessage:
    role: Role
    content: str
    image: bytes | None = None  # JPEG; hanya untuk satu giliran, tidak disimpan di riwayat


class ErrorKind(str, Enum):
    NETWORK = "network"
    AUTH = "auth"
    RATE = "rate"
    MODEL = "model"
    BAD_REQUEST = "bad_request"
    MEMORY = "memory"
    SERVER = "server"
    UNKNOWN = "unknown"


class ProviderError(Exception):
    """Error dari provider. `message` aman ditampilkan ke pengguna (tanpa kunci/header)."""

    def __init__(self, kind: ErrorKind, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.kind = kind
        self.message = message
        self.status = status


class Provider(Protocol):
    label: str

    async def chat(self, messages: list[ChatMessage]) -> str: ...

    async def list_models(self) -> list[str]: ...


def error_from_status(status: int, label: str, detail: str | None = None) -> ProviderError:
    if status in (401, 403):
        return ProviderError(ErrorKind.AUTH, f"Kunci API ditolak oleh {label}. Periksa kunci di pengaturan.", status)
    if status == 402:
        return ProviderError(
            ErrorKind.RATE, f"Saldo {label} tidak cukup untuk model ini. Isi saldo di {label}, atau pilih model gratis di pengaturan.", status
        )
    if status == 429:
        return ProviderError(ErrorKind.RATE, f"Batas penggunaan {label} tercapai. Coba lagi sebentar lagi.", status)
    if status == 404:
        return ProviderError(ErrorKind.MODEL, f"Model atau alamat API tidak ditemukan di {label}.", status)
    if status in (400, 422):
        extra = f" ({detail})" if detail else ""
        return ProviderError(ErrorKind.BAD_REQUEST, f"{label} menolak permintaan{extra}.", status)
    if status >= 500:
        extra = f": {detail}" if detail else ""
        return ProviderError(ErrorKind.SERVER, f"{label} sedang bermasalah (kode {status}){extra}.", status)
    return ProviderError(ErrorKind.UNKNOWN, f"{label} membalas dengan kode {status}.", status)


def error_from_exception(exc: Exception, label: str) -> ProviderError:
    if isinstance(exc, httpx.TimeoutException):
        return ProviderError(ErrorKind.NETWORK, f"{label} terlalu lama merespons.")
    if isinstance(exc, httpx.HTTPError):
        return ProviderError(ErrorKind.NETWORK, f"Tidak bisa menjangkau {label}. Periksa koneksi internet.")
    return ProviderError(ErrorKind.UNKNOWN, f"Terjadi kesalahan saat menghubungi {label}.")


def _detail_from(response: httpx.Response) -> str | None:
    """Ambil teks error singkat dari body JSON provider, tanpa data lain."""
    try:
        data = response.json()
    except ValueError:
        return None
    err = data.get("error") if isinstance(data, dict) else None
    if isinstance(err, dict):
        err = err.get("message")
    if isinstance(err, str) and err.strip():
        return err.strip()[:160]
    return None


async def request_json(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    *,
    label: str,
    headers: dict[str, str] | None = None,
    json: Any = None,
    timeout: float = 60.0,
) -> Any:
    try:
        response = await client.request(method, url, headers=headers, json=json, timeout=timeout)
    except httpx.HTTPError as exc:
        raise error_from_exception(exc, label) from None
    if response.status_code >= 400:
        raise error_from_status(response.status_code, label, _detail_from(response))
    try:
        return response.json()
    except ValueError:
        raise ProviderError(ErrorKind.UNKNOWN, f"Balasan {label} tidak dikenali.") from None
