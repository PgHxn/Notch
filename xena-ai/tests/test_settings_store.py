import json

import pytest

from app.settings_store import (
    OLLAMA_ID,
    SettingsStore,
    clean_api_key,
    clean_url,
    provider_from_input,
)
from tests.conftest import CLOUD


def make(**over):
    return provider_from_input({**CLOUD, **over}, set())


def test_validasi_provider():
    cfg = make(base_url="https://api.example.com/v1/")
    assert cfg.base_url == "https://api.example.com/v1"
    assert len(cfg.id) == 8


@pytest.mark.parametrize(
    "over",
    [{"kind": "lain"}, {"name": ""}, {"name": "x" * 41}, {"base_url": "ftp://x"}, {"base_url": "tanpa-skema"},
     {"name": "a\nb"}],
)
def test_validasi_menolak_input_buruk(over):
    with pytest.raises(ValueError):
        make(**over)


def test_id_tidak_dikenal_ditolak():
    with pytest.raises(ValueError):
        provider_from_input({**CLOUD, "id": "tidak-ada"}, {"abc"})


def test_clean_helpers():
    assert clean_url(" http://localhost:8080/v1/ ") == "http://localhost:8080/v1"
    assert clean_api_key(" abc ") == "abc"
    with pytest.raises(ValueError):
        clean_api_key("ada spasi di sini")
    with pytest.raises(ValueError):
        clean_api_key("")


def test_simpan_dan_muat(tmp_path):
    store = SettingsStore(tmp_path / "s.json")
    cfg = make()
    store.upsert_provider(cfg)
    assert store.settings.active_id == cfg.id  # provider pertama jadi aktif
    again = SettingsStore(tmp_path / "s.json")
    assert again.get_provider(cfg.id).name == "Contoh"
    assert again.settings.active_id == cfg.id


def test_api_key_tidak_ada_di_file(tmp_path):
    store = SettingsStore(tmp_path / "s.json")
    store.upsert_provider(make())
    assert "key" not in (tmp_path / "s.json").read_text(encoding="utf-8").replace("needs_key", "")


def test_hapus_provider_aktif_mengosongkan_pilihan(tmp_path):
    store = SettingsStore(tmp_path / "s.json")
    cfg = make()
    store.upsert_provider(cfg)
    assert store.delete_provider(cfg.id)
    assert store.settings.active_id is None
    assert not store.delete_provider(cfg.id)


def test_pilih_ollama_dan_provider_tak_dikenal(tmp_path):
    store = SettingsStore(tmp_path / "s.json")
    store.select(OLLAMA_ID)
    assert store.settings.active_id == OLLAMA_ID
    with pytest.raises(ValueError):
        store.select("nope")


def test_update_nilai(tmp_path):
    store = SettingsStore(tmp_path / "s.json")
    store.update({"fallback_to_ollama": False, "ollama_model": "llama3.2:3b", "onboarding_dismissed": True})
    s = SettingsStore(tmp_path / "s.json").settings
    assert (s.fallback_to_ollama, s.ollama_model, s.onboarding_dismissed) == (False, "llama3.2:3b", True)


def test_file_rusak_dicadangkan(tmp_path):
    path = tmp_path / "s.json"
    path.write_text("{bukan json", encoding="utf-8")
    store = SettingsStore(path)
    assert store.settings.providers == []
    assert (tmp_path / "s.json.bak").exists()


def test_batas_jumlah_provider(tmp_path):
    store = SettingsStore(tmp_path / "s.json")
    for _ in range(12):
        store.upsert_provider(make())
    with pytest.raises(ValueError):
        store.upsert_provider(make())


# ── Pengaturan suara ────────────────────────────────────────
import pytest as _pytest

from app.settings_store import DEFAULT_PTT, SettingsStore as _Store, clean_ptt


def test_pengaturan_suara_bawaan_dan_tersimpan(tmp_path):
    store = _Store(tmp_path / "s.json")
    s = store.settings
    assert (s.ptt_shortcut, s.mic_device, s.stt_model) == (DEFAULT_PTT, None, "base")
    store.update({"ptt_shortcut": "ctrl + shift + F9", "mic_device": "Mic USB", "stt_model": "tiny"})
    again = _Store(tmp_path / "s.json").settings
    assert (again.ptt_shortcut, again.mic_device, again.stt_model) == ("ctrl+shift+F9", "Mic USB", "tiny")
    store.update({"mic_device": ""})
    assert _Store(tmp_path / "s.json").settings.mic_device is None


@_pytest.mark.parametrize("value", ["Space", "Ctrl+Alt", "Ctrl+A+B", "Ctrl+@", "", "a+b+c+d+e+f", 5, None])
def test_kombinasi_ptt_tidak_valid(value):
    with _pytest.raises(ValueError):
        clean_ptt(value)


def test_pengaturan_suara_rusak_di_file_jatuh_ke_bawaan(tmp_path):
    import json

    path = tmp_path / "s.json"
    path.write_text(json.dumps({"ptt_shortcut": "ngawur", "mic_device": 5, "stt_model": "raksasa"}), encoding="utf-8")
    s = _Store(path).settings
    assert (s.ptt_shortcut, s.mic_device, s.stt_model) == (DEFAULT_PTT, None, "base")


def test_update_suara_tidak_valid_tidak_mengubah_apa_apa(tmp_path):
    store = _Store(tmp_path / "s.json")
    with _pytest.raises(ValueError):
        store.update({"stt_model": "raksasa"})
    assert store.settings.stt_model == "base"


def _provider(store, kind="openai_compat", name="Kenari"):
    from app.settings_store import provider_from_input

    cfg = provider_from_input({"kind": kind, "name": name, "base_url": "https://kenari.id/v1", "model": "m", "needs_key": False}, {p.id for p in store.settings.providers})
    store.upsert_provider(cfg)
    return cfg


def test_mesin_stt_api_dan_batas_harian(tmp_path):
    store = _Store(tmp_path / "s.json")
    s = store.settings
    assert (s.stt_engine, s.stt_provider_id, s.stt_api_model, s.api_daily_minutes) == ("local", None, "", 30)
    cfg = _provider(store)
    store.update({"stt_engine": "api", "stt_provider_id": cfg.id, "stt_api_model": "  stt-id-1 ", "api_daily_minutes": 45})
    again = _Store(tmp_path / "s.json").settings
    assert (again.stt_engine, again.stt_provider_id, again.stt_api_model, again.api_daily_minutes) == ("api", cfg.id, "stt-id-1", 45)
    store.update({"stt_provider_id": None, "stt_api_model": ""})
    assert (_Store(tmp_path / "s.json").settings.stt_provider_id, _Store(tmp_path / "s.json").settings.stt_api_model) == (None, "")


def test_provider_stt_harus_ada_dan_kompatibel_openai(tmp_path):
    store = _Store(tmp_path / "s.json")
    gemini = _provider(store, kind="gemini", name="Gemini")
    for bad in ("tidak-ada", gemini.id, 5):
        with _pytest.raises(ValueError, match="kompatibel OpenAI"):
            store.update({"stt_provider_id": bad})
    assert store.settings.stt_provider_id is None


@_pytest.mark.parametrize("values", [{"stt_engine": "awan"}, {"stt_engine": "groq"}, {"api_daily_minutes": 0}, {"api_daily_minutes": 601}, {"api_daily_minutes": "30"}, {"api_daily_minutes": True}, {"api_daily_minutes": 2.5}, {"stt_api_model": "x" * 200}])
def test_pengaturan_stt_api_tidak_valid(tmp_path, values):
    store = _Store(tmp_path / "s.json")
    with _pytest.raises(ValueError):
        store.update(values)
    s = store.settings
    assert (s.stt_engine, s.api_daily_minutes, s.stt_api_model) == ("local", 30, "")


def test_pengaturan_lama_groq_dimigrasikan(tmp_path):
    import json

    path = tmp_path / "s.json"
    path.write_text(json.dumps({"stt_engine": "groq", "groq_daily_minutes": 90}), encoding="utf-8")
    s = _Store(path).settings
    assert (s.stt_engine, s.api_daily_minutes) == ("api", 90)


def test_pengaturan_stt_rusak_di_file_jatuh_ke_bawaan(tmp_path):
    import json

    path = tmp_path / "s.json"
    path.write_text(json.dumps({"stt_engine": "awan", "api_daily_minutes": -4, "stt_provider_id": 5, "stt_api_model": 7}), encoding="utf-8")
    s = _Store(path).settings
    assert (s.stt_engine, s.api_daily_minutes, s.stt_provider_id, s.stt_api_model) == ("local", 30, None, "")


# ── Suara balasan (TTS) ─────────────────────────────────────
def test_pengaturan_tts_bawaan_dan_tersimpan(tmp_path):
    store = _Store(tmp_path / "s.json")
    s = store.settings
    assert (s.tts_muted, s.tts_engine, s.tts_voice, s.tts_read_all, s.tts_provider_id, s.tts_api_model, s.tts_api_voice, s.tts_api_daily_chars) == (
        False, "edge", "id-ID-GadisNeural", False, None, "", "", 5000)
    cfg = _provider(store)
    store.update({"tts_muted": True, "tts_engine": "api", "tts_voice": "id-ID-ArdiNeural", "tts_read_all": True, "tts_provider_id": cfg.id,
                  "tts_api_model": " kokoro-tts ", "tts_api_voice": " af_heart ", "tts_api_daily_chars": 9000})
    a = _Store(tmp_path / "s.json").settings
    assert (a.tts_muted, a.tts_engine, a.tts_voice, a.tts_read_all, a.tts_provider_id, a.tts_api_model, a.tts_api_voice, a.tts_api_daily_chars) == (
        True, "api", "id-ID-ArdiNeural", True, cfg.id, "kokoro-tts", "af_heart", 9000)


@_pytest.mark.parametrize("values", [{"tts_engine": "awan"}, {"tts_voice": "en-US-GuyNeural"}, {"tts_api_daily_chars": 499}, {"tts_api_daily_chars": 200001},
                                      {"tts_api_daily_chars": True}, {"tts_api_daily_chars": "5000"}, {"tts_provider_id": "tidak-ada"}, {"tts_api_voice": "x" * 100}])
def test_pengaturan_tts_tidak_valid(tmp_path, values):
    store = _Store(tmp_path / "s.json")
    with _pytest.raises(ValueError):
        store.update(values)
    s = store.settings
    assert (s.tts_engine, s.tts_voice, s.tts_api_daily_chars, s.tts_provider_id, s.tts_api_voice) == ("edge", "id-ID-GadisNeural", 5000, None, "")


def test_provider_tts_harus_kompatibel_openai(tmp_path):
    store = _Store(tmp_path / "s.json")
    gem = _provider(store, kind="gemini", name="Gemini")
    with _pytest.raises(ValueError, match="kompatibel OpenAI"):
        store.update({"tts_provider_id": gem.id})


def test_pengaturan_tts_rusak_di_file_jatuh_ke_bawaan(tmp_path):
    import json

    path = tmp_path / "s.json"
    path.write_text(json.dumps({"tts_engine": "awan", "tts_voice": "x", "tts_api_daily_chars": -1, "tts_provider_id": 5, "tts_api_model": 3}), encoding="utf-8")
    s = _Store(path).settings
    assert (s.tts_engine, s.tts_voice, s.tts_api_daily_chars, s.tts_provider_id, s.tts_api_model) == ("edge", "id-ID-GadisNeural", 5000, None, "")


def test_pengaturan_voiceprint(tmp_path):
    store = _Store(tmp_path / "s.json")
    assert (store.settings.voiceprint_enabled, store.settings.voiceprint_strictness) == (False, "normal")
    store.update({"voiceprint_enabled": True, "voiceprint_strictness": "ketat"})
    again = _Store(tmp_path / "s.json").settings
    assert (again.voiceprint_enabled, again.voiceprint_strictness) == (True, "ketat")
    with _pytest.raises(ValueError):
        store.update({"voiceprint_strictness": "super"})
