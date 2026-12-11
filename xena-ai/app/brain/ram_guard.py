"""RAM Guard: cek RAM kosong sebelum memuat model Ollama; turun ke model lebih kecil bila perlu."""
from __future__ import annotations

from dataclasses import dataclass

import psutil

from .providers.ollama import OllamaModel

GIB = 1024 ** 3
RESERVE = int(1.5 * GIB)  # sisakan untuk sistem dan aplikasi lain
OVERHEAD = 1.2  # KV cache dan buffer di atas ukuran file model


@dataclass(frozen=True)
class RamDecision:
    ok: bool
    model: str | None
    downgraded: bool  # model pilihan terlalu besar untuk RAM, dipakai yang lebih kecil
    reason: str | None = None  # "ram" | "no_models"
    substituted: bool = False  # model pilihan belum terpasang, dipakai model lain


def available_bytes() -> int:
    return int(psutil.virtual_memory().available)


def needed_bytes(model: OllamaModel) -> int:
    return int(model.size * OVERHEAD) + RESERVE


def choose_model(
    preferred: str,
    models: list[OllamaModel],
    loaded: set[str],
    available: int,
) -> RamDecision:
    """Pilih model terbesar yang muat di RAM, dimulai dari `preferred`.

    Model yang sudah termuat tidak butuh RAM tambahan. Model embedding dilewati
    (tidak bisa chat). Jika `preferred` belum terpasang, semua model terpasang jadi kandidat.
    """
    chat_models = [m for m in models if "embed" not in m.name.lower()]
    if not chat_models:
        return RamDecision(False, None, False, "no_models")

    by_name = {m.name: m for m in chat_models}
    pref = by_name.get(preferred)
    others = sorted((m for m in chat_models if m is not pref), key=lambda m: m.size, reverse=True)
    if pref is not None:
        others = [m for m in others if m.size <= pref.size]
        order = [pref, *others]
    else:
        order = others

    for model in order:
        if model.name in loaded or needed_bytes(model) <= available:
            return RamDecision(
                True, model.name, downgraded=pref is not None and model.name != preferred, substituted=pref is None
            )
    return RamDecision(False, None, False, "ram")
