import json

import numpy as np
import pytest

from app.secrets_store import MemorySecretStore, provider_key_id
from app.settings_store import SettingsStore, provider_from_input
from app.voice.api_stt import ApiError
from app.voice.engine import COOLDOWN_SECONDS, SpeechEngine, UsageStore, default_stt_model, resolve_api_target

pytestmark = pytest.mark.anyio


class FakeLocal:
    state, error, downloaded = "ready", None, True

    def __init__(self, text="hasil lokal"):
        self.text, self.heard = text, 0

    async def ensure_ready(self):
        pass

    async def transcribe(self, audio):
        self.heard += 1
        return self.text


class FakeApi:
    provider_name = "Kenari"

    def __init__(self, text="hasil api", error=None, problem=None):
        self.text, self.error, self.calls, self._problem = text, error, 0, problem

    def problem(self):
        return self._problem

    async def transcribe(self, audio):
        self.calls += 1
        if self.error:
            raise self.error
        return self.text


class Rig:
    def __init__(self, tmp_path, engine="api", limit=1800, api=None):
        self.engine_name, self.limit, self.notices, self.now = engine, limit, [], 1000.0
        self.today = "2026-12-12"
        self.local, self.api = FakeLocal(), api or FakeApi()
        self.usage = UsageStore(tmp_path / "usage.json", today=lambda: self.today)
        self.engine = SpeechEngine(
            self.local, self.api,
            get_engine=lambda: self.engine_name, usage=self.usage,
            get_limit_seconds=lambda: self.limit, notify=self._notify, clock=lambda: self.now,
        )

    async def _notify(self, text):
        self.notices.append(text)


def audio(seconds=3.0):
    return np.zeros(int(seconds * 16000), dtype=np.float32)


async def test_mesin_lokal_tidak_menyentuh_api(tmp_path):
    r = Rig(tmp_path, engine="local")
    assert await r.engine.transcribe(audio()) == "hasil lokal"
    assert r.api.calls == 0 and r.notices == [] and r.usage.used_seconds() == 0


async def test_api_dipakai_dan_pemakaian_dicatat_minimal_10_detik(tmp_path):
    r = Rig(tmp_path)
    assert await r.engine.transcribe(audio(3)) == "hasil api"
    assert r.local.heard == 0 and r.usage.used_seconds() == 10  # tagihan minimal 10 detik per permintaan
    await r.engine.transcribe(audio(25))
    assert r.usage.used_seconds() == 35


async def test_ucapan_kosong_dari_api_tidak_memicu_cadangan(tmp_path):
    r = Rig(tmp_path, api=FakeApi(text=""))
    assert await r.engine.transcribe(audio()) == "" and r.local.heard == 0


@pytest.mark.parametrize("kind", ["no_config", "auth", "network", "server"])
async def test_api_gagal_jatuh_ke_lokal_dengan_pemberitahuan(tmp_path, kind):
    r = Rig(tmp_path, api=FakeApi(error=ApiError(kind, "Pesan galat Kenari.")))
    assert await r.engine.transcribe(audio()) == "hasil lokal"
    assert r.notices == ["Pesan galat Kenari. Memakai pengenal suara lokal."]
    assert r.usage.used_seconds() == 0  # yang gagal tidak dihitung


async def test_batas_api_memicu_jeda_dan_tidak_dicoba_berulang(tmp_path):
    r = Rig(tmp_path, api=FakeApi(error=ApiError("rate", "Batas pemakaian Kenari tercapai.")))
    assert await r.engine.transcribe(audio()) == "hasil lokal" and r.api.calls == 1
    r.now += 10
    assert await r.engine.transcribe(audio()) == "hasil lokal"
    r.now += 10
    await r.engine.transcribe(audio())
    assert r.api.calls == 1  # selama jeda tidak ada permintaan baru ke Groq
    assert sum("sementara" in n for n in r.notices) == 1  # pemberitahuan jeda tidak berulang tiap ucapan
    assert r.engine.api_status["cooldown"] is True
    r.now += COOLDOWN_SECONDS
    r.api.error = None
    assert await r.engine.transcribe(audio()) == "hasil api" and r.api.calls == 2  # setelah jeda dicoba lagi


async def test_batas_harian_menolak_dan_kembali_besok(tmp_path):
    r = Rig(tmp_path, limit=25)
    await r.engine.transcribe(audio(3))  # 10 dtk
    await r.engine.transcribe(audio(3))  # 20 dtk
    assert r.api.calls == 2
    assert await r.engine.transcribe(audio(3)) == "hasil lokal"  # 20 + 10 > 25
    assert r.api.calls == 2 and any("Batas harian pengenal suara API" in n for n in r.notices)
    await r.engine.transcribe(audio(3))
    assert sum("Batas harian" in n for n in r.notices) == 1
    r.today = "2026-12-13"  # hari baru
    assert await r.engine.transcribe(audio(3)) == "hasil api" and r.usage.used_seconds() == 10


async def test_ganti_mesin_langsung_berlaku(tmp_path):
    r = Rig(tmp_path, engine="local")
    assert await r.engine.transcribe(audio()) == "hasil lokal"
    r.engine_name = "api"
    assert await r.engine.transcribe(audio()) == "hasil api"


async def test_delegasi_ke_pengenal_lokal(tmp_path):
    r = Rig(tmp_path)
    assert (r.engine.state, r.engine.error, r.engine.downloaded) == ("ready", None, True)
    await r.engine.ensure_ready()
    new = FakeLocal("lokal baru")
    r.engine.local = new  # model diganti: mesin ikut memakai yang baru
    r.engine_name = "local"
    assert await r.engine.transcribe(audio()) == "lokal baru"


async def test_status_api(tmp_path):
    r = Rig(tmp_path, limit=600, api=FakeApi(problem="Pilih provider untuk pengenal suara API di tab Suara."))
    st = r.engine.api_status
    assert st == {"ready": False, "provider": "Kenari", "problem": "Pilih provider untuk pengenal suara API di tab Suara.",
                  "used_seconds": 0, "limit_seconds": 600, "cooldown": False}
    assert Rig(tmp_path).engine.api_status["ready"] is True


def test_pemakaian_tersimpan_dan_berganti_hari(tmp_path):
    day = {"d": "2026-12-12"}
    u = UsageStore(tmp_path / "u.json", today=lambda: day["d"])
    assert u.used_seconds() == 0
    u.add(12.5)
    u.add(10)
    assert UsageStore(tmp_path / "u.json", today=lambda: day["d"]).used_seconds() == 22.5
    day["d"] = "2026-12-13"
    assert u.used_seconds() == 0
    assert json.loads((tmp_path / "u.json").read_text())["date"] == "2026-12-12"  # hanya angka dan tanggal, tanpa audio


@pytest.mark.parametrize("content", ["{rusak", "[]", '{"date": "2026-12-12", "seconds": "banyak"}', '{"date": "2026-12-12", "seconds": -5}', '{"date": "2026-12-12", "seconds": true}'])
def test_berkas_pemakaian_rusak_dianggap_nol(tmp_path, content):
    (tmp_path / "u.json").write_text(content, encoding="utf-8")
    assert UsageStore(tmp_path / "u.json", today=lambda: "2026-12-12").used_seconds() == 0


def _provider(settings, secrets, name, base_url, *, kind="openai_compat", key="kunci-uji", needs_key=True):
    cfg = provider_from_input({"kind": kind, "name": name, "base_url": base_url, "model": "m", "needs_key": needs_key}, {p.id for p in settings.settings.providers})
    settings.upsert_provider(cfg)
    if key:
        secrets.set(provider_key_id(cfg.id), key)
    return cfg


def _env(tmp_path):
    return SettingsStore(tmp_path / "s.json"), MemorySecretStore()


def _problem(settings, secrets):
    with pytest.raises(ApiError) as e:
        resolve_api_target(settings, secrets)
    assert e.value.kind == "no_config"
    return e.value.message


def test_target_api_belum_dipilih(tmp_path):
    settings, secrets = _env(tmp_path)
    assert "Pilih provider" in _problem(settings, secrets)
    cfg = _provider(settings, secrets, "Gemini", "https://generativelanguage.googleapis.com/v1beta", kind="gemini")
    settings.settings.stt_provider_id = cfg.id  # provider Gemini bukan format OpenAI
    assert "Pilih provider" in _problem(settings, secrets)
    settings.settings.stt_provider_id = "tidak-ada"
    assert "Pilih provider" in _problem(settings, secrets)


def test_target_api_kunci_dan_model(tmp_path):
    settings, secrets = _env(tmp_path)
    cfg = _provider(settings, secrets, "Kenari", "https://kenari.id/v1", key=None)
    settings.settings.stt_provider_id = cfg.id
    assert "Kunci Kenari belum diisi" in _problem(settings, secrets)
    secrets.set(provider_key_id(cfg.id), "kunci-kenari")
    assert "nama model suara" in _problem(settings, secrets)  # host tak dikenal: model harus diisi
    settings.settings.stt_api_model = "  stt-id-1 "
    target = resolve_api_target(settings, secrets)
    assert (target.name, target.url, target.key, target.model) == ("Kenari", "https://kenari.id/v1/audio/transcriptions", "kunci-kenari", "stt-id-1")


@pytest.mark.parametrize(
    ("base_url", "expected"),
    [("https://api.groq.com/openai/v1", "whisper-large-v3-turbo"), ("https://api.openai.com/v1", "whisper-1"), ("https://kenari.id/v1", "")],
)
def test_model_bawaan_untuk_host_yang_dikenal(base_url, expected):
    assert default_stt_model(base_url) == expected


def test_target_api_memakai_model_bawaan_groq_dan_alamat_rapi(tmp_path):
    settings, secrets = _env(tmp_path)
    cfg = _provider(settings, secrets, "Groq", "https://api.groq.com/openai/v1/", key="gsk_x")
    settings.settings.stt_provider_id = cfg.id
    target = resolve_api_target(settings, secrets)
    assert target.url == "https://api.groq.com/openai/v1/audio/transcriptions" and target.model == "whisper-large-v3-turbo"


def test_provider_tanpa_kunci_yang_tidak_butuh_kunci_boleh(tmp_path):
    settings, secrets = _env(tmp_path)
    cfg = _provider(settings, secrets, "Lokal", "http://127.0.0.1:8000/v1", key=None, needs_key=False)
    settings.settings.stt_provider_id, settings.settings.stt_api_model = cfg.id, "whisper"
    assert resolve_api_target(settings, secrets).key == ""
