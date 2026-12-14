"""Suara dari ElevenLabs dan Cartesia. API keduanya bukan format OpenAI, jadi punya adaptor sendiri.

Kunci API disimpan di Windows Credential Manager, tidak pernah di settings.json, log, atau payload UI.
"""
from __future__ import annotations

from dataclasses import dataclass

import httpx

from .tts import TtsError

ELEVENLABS_URL = "https://api.elevenlabs.io"
CARTESIA_URL = "https://api.cartesia.ai"
CARTESIA_VERSION = "2026-08-14"
TIMEOUT = 25.0


@dataclass(frozen=True)
class Vendor:
    label: str
    models: tuple[str, ...]  # yang pertama = bawaan; semuanya mendukung bahasa Indonesia


VENDORS: dict[str, Vendor] = {
    "elevenlabs": Vendor("ElevenLabs", ("eleven_flash_v2_5", "eleven_multilingual_v2")),
    "cartesia": Vendor("Cartesia", ("sonic-3.6", "sonic-3.5")),
}


def vendor_key_id(vendor: str) -> str:
    return f"tts:{vendor}"


def _headers(vendor: str, key: str) -> dict[str, str]:
    if vendor == "elevenlabs":
        return {"xi-api-key": key}
    return {"Authorization": f"Bearer {key}", "Cartesia-Version": CARTESIA_VERSION}


def _error(vendor: str, response: httpx.Response) -> TtsError:
    """Pesan tetap buatan kita: isi respons layanan tidak pernah diteruskan ke pengguna."""
    label, status = VENDORS[vendor].label, response.status_code
    body = response.text[:2000]
    if status == 402 or "insufficient_credits" in body or "quota_exceeded" in body:
        return TtsError("rate", f"Kredit {label} habis.")
    if status == 429:
        return TtsError("rate", f"{label} sedang membatasi permintaan.")
    if status == 401:
        return TtsError("auth", f"Kunci API {label} ditolak.")
    if status == 403:
        return TtsError("auth", f"Paket {label}-mu tidak mengizinkan suara atau model ini.")
    if status == 404:
        return TtsError("server", f"Suara atau model tidak ditemukan di {label}.")
    return TtsError("server", f"{label} menolak permintaan (kode {status}).")


async def _request(client: httpx.AsyncClient, vendor: str, method: str, url: str, **kwargs) -> httpx.Response:
    try:
        response = await client.request(method, url, timeout=TIMEOUT, **kwargs)
    except httpx.HTTPError:
        raise TtsError("network", f"{VENDORS[vendor].label} tidak bisa dijangkau.") from None
    if response.status_code != 200:
        raise _error(vendor, response)
    return response


async def vendor_synthesize(client: httpx.AsyncClient, vendor: str, key: str, model: str, voice: str, text: str) -> bytes:
    """MP3 untuk `text`."""
    if vendor == "elevenlabs":
        if not voice.isalnum():  # masuk ke URL: hanya ID, bukan jalur
            raise TtsError("no_config", "ID suara ElevenLabs tidak valid.")
        body: dict = {"text": text, "model_id": model}
        if model != "eleven_multilingual_v2":  # v2 menolak language_code
            body["language_code"] = "id"
        response = await _request(
            client, vendor, "POST", f"{ELEVENLABS_URL}/v1/text-to-speech/{voice}",
            params={"output_format": "mp3_44100_128"}, headers=_headers(vendor, key), json=body,
        )
    else:
        response = await _request(
            client, vendor, "POST", f"{CARTESIA_URL}/tts/bytes", headers=_headers(vendor, key),
            json={
                "model_id": model, "transcript": text, "voice": {"id": voice}, "language": "id",
                "output_format": {"container": "mp3", "sample_rate": 44100, "bit_rate": 128000},
            },
        )
    if not response.content:
        raise TtsError("server", f"{VENDORS[vendor].label} tidak mengirim suara.")
    return response.content


async def vendor_voices(client: httpx.AsyncClient, vendor: str, key: str) -> list[dict[str, str]]:
    """Daftar suara [{id, name}]. Yang berlabel bahasa Indonesia diletakkan paling atas."""
    if vendor == "elevenlabs":
        url, params = f"{ELEVENLABS_URL}/v2/voices", {"page_size": 100}
    else:
        url, params = f"{CARTESIA_URL}/voices", {"limit": 100, "language": "id"}
    response = await _request(client, vendor, "GET", url, params=params, headers=_headers(vendor, key))
    try:
        raw = response.json()["voices" if vendor == "elevenlabs" else "data"]
        voices = []
        for item in raw:
            vid = item.get("voice_id" if vendor == "elevenlabs" else "id")
            if not isinstance(vid, str) or not vid:
                continue
            name = str(item.get("name") or vid)[:80]
            langs = [str(v.get("language")) for v in item.get("verified_languages") or []]
            indonesian = vendor == "cartesia" or "id" in langs or (item.get("labels") or {}).get("language") == "id"
            voices.append((not indonesian, name.lower(), {"id": vid[:80], "name": f"{name} (Indonesia)" if indonesian else name}))
    except (ValueError, KeyError, TypeError, AttributeError):
        raise TtsError("server", f"Daftar suara dari {VENDORS[vendor].label} tidak bisa dibaca.") from None
    return [voice for _, _, voice in sorted(voices, key=lambda v: v[:2])]
