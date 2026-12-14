import subprocess
import sys

import pytest

from app.voice import offline as offline_mod
from app.voice.offline import MAX_CHARS, OfflineVoice
from app.voice.tts import TtsError

pytestmark = pytest.mark.anyio


class FakeProc:
    pid = 424242

    def __init__(self):
        self.waited = False
        self.alive = True

    def wait(self):
        self.waited = True
        self.alive = False

    def poll(self):
        return None if self.alive else 0

    def kill(self):
        self.alive = False


async def test_tidak_ada_suara_indonesia():
    spawned = []
    o = OfflineVoice(find_voice=lambda: None, spawn=lambda v, t: spawned.append((v, t)))
    assert await o.voice() is None
    with pytest.raises(TtsError) as e:
        await o.speak("halo")
    assert e.value.kind == "unavailable" and "belum terpasang" in e.value.message and spawned == []


async def test_deteksi_sekali_lalu_diingat():
    calls = []
    o = OfflineVoice(find_voice=lambda: calls.append(1) or "Microsoft Andika", spawn=lambda v, t: FakeProc())
    assert await o.voice() == "Microsoft Andika" and await o.voice() == "Microsoft Andika"
    assert len(calls) == 1 and o._checked is True


async def test_bicara_memakai_suara_terdeteksi_dan_menunggu_selesai():
    got = {}
    proc = FakeProc()

    def spawn(voice, text):
        got["args"] = (voice, text)
        return proc

    o = OfflineVoice(find_voice=lambda: "Microsoft Andika", spawn=spawn)
    await o.speak("Halo Xena.")
    assert got["args"] == ("Microsoft Andika", "Halo Xena.") and proc.waited


async def test_stop_mematikan_proses_beserta_anaknya(monkeypatch):
    killed = []
    monkeypatch.setattr(offline_mod.subprocess, "run", lambda cmd, **kw: killed.append(cmd))
    proc = FakeProc()
    o = OfflineVoice(find_voice=lambda: "V", spawn=lambda v, t: proc)
    o._proc = proc
    o.stop()
    assert killed and killed[0][:3] == ["taskkill", "/PID", "424242"] and "/T" in killed[0]
    o.stop()  # kedua kalinya aman
    assert len(killed) == 1


def test_teks_dikirim_lewat_variabel_lingkungan_bukan_perintah(monkeypatch):
    seen = {}

    def fake_popen(args, **kw):
        seen["args"], seen["env"] = args, kw["env"]
        return FakeProc()

    monkeypatch.setattr(offline_mod.subprocess, "Popen", fake_popen)
    offline_mod._spawn("Suara Uji", "halo'; Remove-Item C:\\ -Recurse; '" + "x" * 3000)
    script = seen["args"][-1]
    assert "Remove-Item" not in script and "halo" not in script  # teks tidak pernah masuk ke skrip
    assert seen["env"]["XENA_SAPI_VOICE"] == "Suara Uji" and len(seen["env"]["XENA_SAPI_TEXT"]) == MAX_CHARS
    assert seen["env"]["XENA_SAPI_TEXT"].startswith("halo'; Remove-Item")


@pytest.mark.skipif(sys.platform != "win32", reason="PowerShell Windows")
def test_deteksi_sungguhan_tidak_menggantung_dan_hasilnya_masuk_akal():
    name = offline_mod._find_voice()  # hanya mendaftar suara terpasang, tidak berbicara
    assert name is None or (isinstance(name, str) and name.strip())
