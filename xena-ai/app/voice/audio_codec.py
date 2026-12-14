"""Dekode audio (MP3/WAV/dll.) dari RAM memakai PyAV, tanpa bergantung pada pengenal suara lokal."""
from __future__ import annotations

from typing import BinaryIO

import numpy as np


def decode_audio(source: BinaryIO, rate: int) -> np.ndarray:
    """float32 mono pada `rate`."""
    import av

    resampler = av.AudioResampler(format="flt", layout="mono", rate=rate)
    chunks: list[np.ndarray] = []
    with av.open(source, mode="r", metadata_errors="ignore") as container:
        for frame in container.decode(audio=0):
            chunks += [out.to_ndarray().reshape(-1) for out in resampler.resample(frame)]
    chunks += [out.to_ndarray().reshape(-1) for out in resampler.resample(None)]  # sisa di penyangga
    if not chunks:
        raise ValueError("tidak ada audio")
    return np.concatenate(chunks).astype(np.float32)
