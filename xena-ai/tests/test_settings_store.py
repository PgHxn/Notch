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
