"""Tangkap satu frame layar ke RAM, hitamkan baris berisi data rahasia, lalu kompres untuk model vision.

Tidak ada yang ditulis ke disk. Kalau pemeriksaan teks (OCR bawaan Windows) gagal, gambar TIDAK dikirim.
Penyaring berbasis pola: tulisan yang tidak terbaca OCR atau rahasia tanpa label tetap bisa lolos.
"""
from __future__ import annotations

import asyncio
import io
import logging
from collections.abc import Awaitable, Callable
from contextlib import AbstractAsyncContextManager, nullcontext
from dataclasses import dataclass

from PIL import Image, ImageDraw

from ..brain.redactor import sensitive_spans

log = logging.getLogger("xena.vision")

MAX_SIDE = 1600  # cukup untuk membaca teks, hemat token
JPEG_QUALITY = 80
OCR_SCALES = (1, 2)  # teks kecil kadang baru terbaca setelah diperbesar; hasil keduanya digabung
PAD = 4


class VisionError(Exception):
    """Pesan siap tampil ke pengguna."""


@dataclass(frozen=True)
class Word:
    text: str
    left: float
    top: float
    width: float
    height: float


@dataclass(frozen=True)
class Shot:
    jpeg: bytes
    hidden_lines: int


def grab_primary() -> Image.Image:
    import mss

    with mss.mss() as capture:
        raw = capture.grab(capture.monitors[1])
    return Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")


async def windows_ocr(image: Image.Image) -> list[Word]:
    """Kata beserta posisinya memakai OCR bawaan Windows (lokal)."""
    from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
    from winrt.windows.media.ocr import OcrEngine
    from winrt.windows.storage.streams import DataWriter

    engine = OcrEngine.try_create_from_user_profile_languages()
    if engine is None:
        raise VisionError("OCR Windows tidak tersedia, jadi layar tidak bisa diperiksa dan tidak kukirim.")
    writer = DataWriter()
    writer.write_bytes(image.convert("RGBA").tobytes("raw", "BGRA"))
    bitmap = SoftwareBitmap.create_copy_from_buffer(writer.detach_buffer(), BitmapPixelFormat.BGRA8, image.width, image.height)
    result = await engine.recognize_async(bitmap)
    return [
        Word(w.text, w.bounding_rect.x, w.bounding_rect.y, w.bounding_rect.width, w.bounding_rect.height)
        for line in result.lines
        for w in line.words
    ]


def visual_lines(words: list[Word]) -> list[list[Word]]:
    """Susun ulang baris menurut posisi. OCR sering memecah nomor kartu jadi "baris" terpisah per empat angka."""
    lines: list[list[Word]] = []
    for word in sorted(words, key=lambda w: w.top + w.height / 2):
        middle = word.top + word.height / 2
        last = lines[-1][-1] if lines else None
        if last is not None and abs(middle - (last.top + last.height / 2)) <= 0.6 * max(word.height, last.height):
            lines[-1].append(word)
        else:
            lines.append([word])
    return [sorted(line, key=lambda w: w.left) for line in lines]


def sensitive_boxes(words: list[Word]) -> list[tuple[float, float, float, float]]:
    """Kotak seluruh baris yang memuat data rahasia."""
    lines = visual_lines(words)
    ranges, parts, position = [], [], 0
    for line in lines:
        text = " ".join(w.text for w in line)
        ranges.append((position, position + len(text)))
        parts.append(text)
        position += len(text) + 1
    hit: set[int] = set()
    for start, end in sensitive_spans("\n".join(parts)):
        hit.update(i for i, (a, b) in enumerate(ranges) if start < b and end > a)
    return [
        (min(w.left for w in line), min(w.top for w in line), max(w.left + w.width for w in line), max(w.top + w.height for w in line))
        for i, line in enumerate(lines)
        if i in hit
    ]


class ScreenReader:
    def __init__(
        self,
        *,
        grab: Callable[[], Image.Image] = grab_primary,
        ocr: Callable[[Image.Image], Awaitable[list[Word]]] = windows_ocr,
    ) -> None:
        self._grab, self._ocr = grab, ocr

    async def capture(self, around: Callable[[], AbstractAsyncContextManager] = nullcontext) -> Shot:
        """`around` membungkus saat tangkapnya saja (mis. notch dibuat tembus pandang)."""
        try:
            async with around():
                image = await asyncio.to_thread(self._grab)
        except Exception as exc:  # noqa: BLE001
            log.warning("Tangkap layar gagal: %s", type(exc).__name__)
            raise VisionError("Layar tidak bisa ditangkap (mungkin terkunci atau dilindungi).") from None
        boxes: list[tuple[float, float, float, float]] = []
        hidden = 0
        try:
            for scale in OCR_SCALES:
                scaled = image if scale == 1 else image.resize((image.width * scale, image.height * scale), Image.BILINEAR)
                found = sensitive_boxes(await self._ocr(scaled))
                hidden = max(hidden, len(found))
                boxes += [tuple(v / scale for v in box) for box in found]
        except VisionError:
            raise
        except Exception:  # noqa: BLE001 - tanpa pemeriksaan, tidak ada yang dikirim
            log.exception("OCR gagal")
            raise VisionError("Layar tidak bisa diperiksa dari data rahasia, jadi tidak kukirim.") from None
        jpeg = await asyncio.to_thread(self._encode, image, boxes)
        return Shot(jpeg, hidden)

    @staticmethod
    def _encode(image: Image.Image, boxes: list[tuple[float, float, float, float]]) -> bytes:
        draw = ImageDraw.Draw(image)
        for left, top, right, bottom in boxes:
            draw.rectangle((left - PAD, top - PAD, right + PAD, bottom + PAD), fill=(0, 0, 0))
        image.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)
        buffer = io.BytesIO()
        image.save(buffer, "JPEG", quality=JPEG_QUALITY)
        return buffer.getvalue()
