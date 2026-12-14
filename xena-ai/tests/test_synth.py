import asyncio

import numpy as np
import pytest

from app.voice.engine import UsageStore
from app.voice.player import PlayerError
from app.voice.synth import COOLDOWN_SECONDS, WARN_EVERY, Speaker, Synth
from app.voice.tts import TtsError

pytestmark = pytest.mark.anyio

AUDIO = (np.ones(2400, dtype=np.float32) * 0.1, 24000)


class Rig:
    def __init__(self, tmp_path, engine="edge", limit=5000):
        self.engine, self.limit, self.notices, self.now = engine, limit, [], 1000.0
        self.calls: list[tuple] = []
        self.edge_error = self.api_error = self.player_error = None
        self.api_problem_text = None
        self.offline_voice = None  # None = tidak terpasang
        self.play_result = True
        self.usage = UsageStore(tmp_path / "tts_usage.json")
        rig = self

        class FakePlayer:
            def __init__(self): self.stopped = 0
            async def play(self, audio, rate):
                rig.calls.append(("play", rate))
                if rig.player_error:
                    raise rig.player_error
                return rig.play_result
            def stop(self): self.stopped += 1

        class FakeOffline:
            def __init__(self): self.stopped = 0
            async def speak(self, text):
                rig.calls.append(("offline", text))
                if rig.offline_voice is None:
                    raise TtsError("unavailable", "Suara offline berbahasa Indonesia belum terpasang di Windows.")
            def stop(self): self.stopped += 1

        async def edge(text, voice):
            rig.calls.append(("edge", text, voice))
            if rig.edge_error:
                raise rig.edge_error
            return b"mp3"

        async def api(text):
            rig.calls.append(("api", text))
            if rig.api_error:
                raise rig.api_error
            return b"mp3-api"

        self.player, self.offline = FakePlayer(), FakeOffline()
        self.synth = Synth(
            get_engine=lambda: self.engine, get_voice=lambda: "id-ID-GadisNeural", edge=edge, api=api,
            api_problem=lambda: self.api_problem_text, decode=lambda data: AUDIO, player=self.player, offline=self.offline,
            usage=self.usage, get_limit_chars=lambda: self.limit, notify=self._notify, clock=lambda: self.now,
        )

    async def _notify(self, text):
        self.notices.append(text)

    def names(self):
        return [c[0] for c in self.calls]


NET = TtsError("network", "Layanan suara online tidak bisa dijangkau.")


async def test_edge_dipakai_dan_diputar(tmp_path):
    r = Rig(tmp_path)
    assert await r.synth.speak("Halo.") is True
    assert r.calls == [("edge", "Halo.", "id-ID-GadisNeural"), ("play", 24000)] and r.notices == []


async def test_edge_gagal_jatuh_ke_offline(tmp_path):
    r = Rig(tmp_path)
    r.edge_error, r.offline_voice = NET, "Andika"
    assert await r.synth.speak("Halo.") is True
    assert r.names() == ["edge", "offline"] and r.notices == []


async def test_semua_gagal_memberi_pemberitahuan_sekali_saja(tmp_path):
    r = Rig(tmp_path)
    r.edge_error = NET
    assert await r.synth.speak("Satu.") is False
    assert len(r.notices) == 1 and "tetap tampil di panel" in r.notices[0]
    assert "tidak bisa dijangkau" in r.notices[0] and "Cadangan juga gagal" in r.notices[0] and "belum terpasang" in r.notices[0]
    await r.synth.speak("Dua.")
    assert len(r.notices) == 1  # tidak berisik tiap jawaban
    r.now += WARN_EVERY
    await r.synth.speak("Tiga.")
    assert len(r.notices) == 2


async def test_galat_pemutar_jatuh_ke_cadangan(tmp_path):
    r = Rig(tmp_path)
    r.player_error, r.offline_voice = PlayerError("Xena tidak bisa memutar suara."), "Andika"
    assert await r.synth.speak("Halo.") is True and r.names() == ["edge", "play", "offline"]


async def test_dihentikan_saat_diputar_mengembalikan_false_tanpa_cadangan(tmp_path):
    r = Rig(tmp_path)
    r.play_result = False
    assert await r.synth.speak("Halo.") is False
    assert "offline" not in r.names() and r.notices == []  # dihentikan pengguna bukan kegagalan


async def test_mesin_offline_saja(tmp_path):
    r = Rig(tmp_path, engine="offline")
    r.offline_voice = "Andika"
    assert await r.synth.speak("Halo.") is True and r.names() == ["offline"]


async def test_mesin_tidak_dikenal_memakai_edge(tmp_path):
    r = Rig(tmp_path, engine="aneh")
    await r.synth.speak("Halo.")
    assert r.names()[0] == "edge"


async def test_api_dipakai_dan_karakter_dihitung(tmp_path):
    r = Rig(tmp_path, engine="api")
    assert await r.synth.speak("Halo dunia.") is True
    assert r.names() == ["api", "play"] and r.usage.used_seconds() == len("Halo dunia.")
    assert r.synth.api_status == {"ready": True, "problem": None, "used_chars": 11, "limit_chars": 5000, "cooldown": False}


async def test_api_belum_dikonfigurasi_jatuh_ke_edge(tmp_path):
    r = Rig(tmp_path, engine="api")
    r.api_problem_text = "Pilih provider untuk suara API di tab Suara."
    assert await r.synth.speak("Halo.") is True and r.names() == ["edge", "play"]
    assert r.synth.api_status["ready"] is False and "Pilih provider" in r.synth.api_status["problem"]


async def test_api_saldo_habis_jeda_dan_tidak_dicoba_berulang(tmp_path):
    r = Rig(tmp_path, engine="api")
    r.api_error = TtsError("rate", "Saldo Kenari tidak cukup untuk model suara ini.")
    assert await r.synth.speak("Satu.") is True  # jatuh ke edge
    r.now += 10
    await r.synth.speak("Dua.")
    assert r.names().count("api") == 1  # selama jeda tidak memanggil API lagi
    assert r.synth.api_status["cooldown"] is True and r.usage.used_seconds() == 0
    r.now += COOLDOWN_SECONDS
    r.api_error = None
    await r.synth.speak("Tiga.")
    assert r.names().count("api") == 2


async def test_api_galat_biasa_tidak_memicu_jeda(tmp_path):
    r = Rig(tmp_path, engine="api")
    r.api_error = TtsError("network", "Xena tidak bisa menjangkau Kenari.")
    await r.synth.speak("Satu.")
    await r.synth.speak("Dua.")
    assert r.names().count("api") == 2


async def test_batas_harian_karakter(tmp_path):
    r = Rig(tmp_path, engine="api", limit=20)
    assert await r.synth.speak("Sepuluh ch.") is True  # 11 karakter
    await r.synth.speak("Sepuluh ch.")  # 11 + 11 > 20: ke edge
    assert r.names().count("api") == 1 and r.usage.used_seconds() == 11


async def test_stop_menghentikan_pemutar_dan_suara_offline(tmp_path):
    r = Rig(tmp_path)
    r.synth.stop()
    assert r.player.stopped == 1 and r.offline.stopped == 1


# ── Speaker ────────────────────────────────────────────────
class SpeakerRig:
    def __init__(self, tmp_path, **kw):
        self.rig = Rig(tmp_path, **kw)
        self.state, self.states, self.sent = "idle", [], []
        self.speaker = Speaker(self.rig.synth, get_state=lambda: self.state, set_state=self._set, broadcast=self._send)

    async def _set(self, s):
        self.state = s
        self.states.append(s)

    async def _send(self, payload):
        self.sent.append(payload)


async def test_speaker_berbicara_lalu_kembali_idle(tmp_path):
    s = SpeakerRig(tmp_path)
    task = s.speaker.speak("Halo Xena.")
    assert s.speaker.speaking
    await task
    assert s.states == ["speaking", "idle"] and not s.speaker.speaking
    assert s.sent == [{"type": "transcript", "text": "Halo Xena."}, {"type": "transcript", "text": ""}]


@pytest.mark.parametrize("busy", ["thinking", "listening", "awaiting_approval", "speaking"])
async def test_speaker_tidak_mulai_saat_xena_sibuk(tmp_path, busy):
    s = SpeakerRig(tmp_path)
    s.state = busy
    assert s.speaker.speak("Halo.") is None and s.states == []


async def test_speaker_teks_kosong_diabaikan(tmp_path):
    s = SpeakerRig(tmp_path)
    assert s.speaker.speak("   ") is None


async def test_stop_memotong_bacaan_dan_mengembalikan_idle(tmp_path):
    s = SpeakerRig(tmp_path)
    gate = asyncio.Event()

    async def slow(audio, rate):
        await gate.wait()
        return True

    s.rig.player.play = slow
    s.speaker.speak("Kalimat panjang yang sedang dibacakan.")
    await asyncio.sleep(0.02)
    assert s.state == "speaking"
    assert await s.speaker.stop() is True
    assert s.state == "idle" and not s.speaker.speaking and s.rig.player.stopped == 1 and s.rig.offline.stopped == 1
    assert await s.speaker.stop() is False  # tidak sedang bicara


async def test_stop_tidak_menimpa_status_yang_sudah_berganti(tmp_path):
    s = SpeakerRig(tmp_path)
    gate = asyncio.Event()

    async def slow(audio, rate):
        await gate.wait()
        return True

    s.rig.player.play = slow
    s.speaker.speak("Halo.")
    await asyncio.sleep(0.02)
    s.state = "thinking"  # pesan baru sudah mulai diproses
    await s.speaker.stop()
    assert s.state == "thinking" and "idle" not in s.states


async def test_galat_tak_terduga_tidak_menyisakan_status_berbicara(tmp_path):
    s = SpeakerRig(tmp_path)

    async def boom(audio, rate):
        raise RuntimeError("rusak total")

    s.rig.player.play = boom
    await s.speaker.speak("Halo.")
    assert s.state == "idle"


# ── Suara bertahap per potongan kalimat ─────────────────────
LONG = "Kalimat nomor satu di sini. Kalimat nomor dua di sini. Kalimat nomor tiga di sini. Kalimat nomor empat di sini. Kalimat nomor lima di sini. Kalimat nomor enam di sini."


async def test_teks_panjang_dibacakan_potongan_demi_potongan_berurutan(tmp_path):
    r = Rig(tmp_path)
    assert await r.synth.speak(LONG) is True
    texts = [c[1] for c in r.calls if c[0] == "edge"]
    assert len(texts) >= 2 and " ".join(texts) == LONG
    assert r.names() == ["edge", "edge", "play", "play"][: len(r.names())] or r.names().count("play") == len(texts)
    assert r.names().count("play") == len(texts)


async def test_potongan_berikutnya_disiapkan_selagi_yang_ini_diputar(tmp_path):
    r = Rig(tmp_path)
    events = []
    gate = asyncio.Event()
    original_edge = r.synth._edge

    async def edge(text, voice):
        events.append(("sintesis", text[:12]))
        return await original_edge(text, voice)

    async def play(audio, rate):
        events.append(("putar-mulai", None))
        if len([e for e in events if e[0] == "putar-mulai"]) == 1:
            await asyncio.sleep(0.05)  # selama potongan 1 diputar, sintesis potongan 2 harus sudah berjalan
        events.append(("putar-selesai", None))
        return True

    r.synth._edge, r.player.play = edge, play
    await r.synth.speak(LONG)
    first_play_end = events.index(("putar-selesai", None))
    synth_before_first_end = [e for e in events[:first_play_end] if e[0] == "sintesis"]
    assert len(synth_before_first_end) >= 2  # potongan kedua sudah disintesis sebelum potongan pertama selesai diputar


async def test_stop_di_tengah_membatalkan_sintesis_potongan_berikutnya(tmp_path):
    r = Rig(tmp_path)
    r.play_result = False  # pengguna menghentikan saat potongan pertama diputar
    assert await r.synth.speak(LONG) is False
    assert r.names().count("play") == 1 and "offline" not in r.names()


async def test_gagal_di_potongan_pertama_memakai_cadangan(tmp_path):
    r = Rig(tmp_path)
    r.edge_error, r.offline_voice = NET, "Andika"
    assert await r.synth.speak(LONG) is True
    assert r.names().count("play") == 0 and "offline" in r.names()
    assert [c for c in r.calls if c[0] == "offline"][0][1] == LONG  # offline membacakan seluruhnya sekaligus


async def test_gagal_di_tengah_tidak_mengulang_dari_awal_dengan_suara_lain(tmp_path):
    r = Rig(tmp_path)
    r.offline_voice = "Andika"
    original = r.synth._edge
    count = {"n": 0}

    async def flaky(text, voice):
        count["n"] += 1
        if count["n"] >= 2:
            raise NET
        return await original(text, voice)

    r.synth._edge = flaky
    assert await r.synth.speak(LONG) is False
    assert r.names().count("play") == 1 and "offline" not in r.names()  # tidak diulang dengan suara offline
    assert len(r.notices) == 1 and "Suara terputus di tengah" in r.notices[0] and "tetap tampil di panel" in r.notices[0]


async def test_api_batas_harian_dicek_untuk_seluruh_teks_sebelum_mulai(tmp_path):
    r = Rig(tmp_path, engine="api", limit=60)
    assert await r.synth.speak(LONG) is True  # LONG > 60: seluruhnya jatuh ke edge, tidak setengah-setengah
    assert "api" not in r.names() and r.usage.used_seconds() == 0


async def test_api_karakter_dihitung_per_potongan(tmp_path):
    r = Rig(tmp_path, engine="api", limit=5000)
    await r.synth.speak(LONG)
    assert r.usage.used_seconds() == sum(len(c[1]) for c in r.calls if c[0] == "api")
