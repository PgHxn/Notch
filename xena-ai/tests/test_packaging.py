"""Step 9: dekode audio tanpa pengenal lokal, komponen yang dipasang saat dipakai, penjaga proses notch, daftar paket."""
import io
import subprocess
import sys
import threading
import wave
from pathlib import Path

import numpy as np
import pytest

import app.extras as extras
from app.main import watch_parent
from app.voice.audio_codec import decode_audio

ROOT = Path(__file__).resolve().parents[1]


def wav(seconds, rate):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        t = np.arange(int(seconds * rate)) / rate
        w.writeframes((np.sin(2 * np.pi * 440 * t) * 16000).astype(np.int16).tobytes())
    buf.seek(0)
    return buf


@pytest.mark.parametrize("rate", [16000, 44100, 48000])
def test_dekode_panjang_tidak_terpotong(rate):
    audio = decode_audio(wav(1.0, rate), 16000)
    assert audio.dtype == np.float32 and abs(len(audio) - 16000) <= 32 and 0.4 < abs(audio).max() < 0.6


def test_inti_tidak_butuh_pengenal_lokal_atau_voiceprint():
    code = (
        "import sys, app.main\n"
        "from app.voice.audio_codec import decode_audio\n"
        "bad = [m for m in ('faster_whisper', 'ctranslate2', 'onnxruntime', 'sherpa_onnx') if m in sys.modules]\n"
        "print(bad)"
    )
    done = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert done.stdout.strip() == "[]", done.stderr


def names(group):
    return {line.split("==")[0] for line in (ROOT / "packaging" / f"requirements-{group}.lock").read_text().split()}


def test_daftar_paket_terpisah_dan_terkunci():
    core, stt, voice = names("core"), names("stt"), names("voiceprint")
    assert {"fastapi", "uvicorn", "av", "numpy", "keyring", "edge-tts", "sounddevice", "mss", "pillow", "psutil"} <= core
    assert not core & {"faster-whisper", "ctranslate2", "onnxruntime", "sherpa-onnx", "pytest"}
    assert "faster-whisper" in stt and "sherpa-onnx" in voice and not core & (stt | voice)
    for group in ("core", "stt", "voiceprint"):
        assert all("==" in line for line in (ROOT / "packaging" / f"requirements-{group}.lock").read_text().split())


def test_komponen_sudah_ada_tidak_dipasang(monkeypatch):
    monkeypatch.setattr(extras, "installed", lambda name: True)
    monkeypatch.setattr(extras.subprocess, "run", lambda *a, **k: pytest.fail("tidak boleh memasang"))
    extras.ensure("stt")


def test_tanpa_pemasang_beri_tahu(monkeypatch):
    monkeypatch.setattr(extras, "installed", lambda name: False)
    monkeypatch.delenv("XENA_UV", raising=False)
    with pytest.raises(extras.ExtraError, match="belum terpasang"):
        extras.ensure("voiceprint")


@pytest.mark.parametrize("code", [0, 1])
def test_pasang_memakai_daftar_terkunci(monkeypatch, code):
    calls = []
    monkeypatch.setattr(extras, "installed", lambda name: False)
    monkeypatch.setenv("XENA_UV", "uv.exe")
    monkeypatch.setattr(extras.subprocess, "run", lambda cmd, **k: calls.append(cmd) or subprocess.CompletedProcess(cmd, code, "", "galat"))
    if code:
        with pytest.raises(extras.ExtraError, match="gagal diunduh"):
            extras.ensure("stt")
    else:
        extras.ensure("stt")
    assert calls[0][:4] == ["uv.exe", "pip", "install", "--python"] and calls[0][-1].endswith("requirements-stt.lock")


def test_server_berhenti_saat_notch_mati():
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    stopped = threading.Event()
    watch_parent(str(child.pid), stop=stopped.set)
    assert not stopped.wait(0.3)
    child.kill()
    child.wait()
    assert stopped.wait(5)


@pytest.mark.parametrize("pid", [None, "", "abc"])
def test_tanpa_pid_induk_tidak_diawasi(pid):
    assert watch_parent(pid) is None
