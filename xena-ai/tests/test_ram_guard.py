from app.brain.providers.ollama import OllamaModel
from app.brain.ram_guard import GIB, choose_model

M3B = OllamaModel("qwen2.5:3b", 2 * GIB)
M15B = OllamaModel("qwen2.5:1.5b", 1 * GIB)
M7B = OllamaModel("qwen2.5:7b", 5 * GIB)
EMBED = OllamaModel("nomic-embed-text", GIB // 4)


def test_muat_model_pilihan_jika_ram_cukup():
    d = choose_model("qwen2.5:3b", [M3B, M15B], set(), 8 * GIB)
    assert d.ok and d.model == "qwen2.5:3b" and not d.downgraded


def test_turun_ke_model_lebih_kecil_jika_ram_terbatas():
    d = choose_model("qwen2.5:3b", [M3B, M15B], set(), 3 * GIB)
    assert d.ok and d.model == "qwen2.5:1.5b" and d.downgraded


def test_tidak_naik_ke_model_lebih_besar():
    d = choose_model("qwen2.5:3b", [M3B, M7B], set(), 3 * GIB)
    assert not d.ok and d.reason == "ram"


def test_tidak_ada_yang_muat():
    d = choose_model("qwen2.5:3b", [M3B, M15B], set(), GIB)
    assert not d.ok and d.reason == "ram" and d.model is None


def test_model_yang_sudah_termuat_tidak_butuh_ram_tambahan():
    d = choose_model("qwen2.5:3b", [M3B], {"qwen2.5:3b"}, 0)
    assert d.ok and d.model == "qwen2.5:3b"


def test_pilihan_belum_terpasang_memakai_model_lain():
    d = choose_model("qwen2.5:3b", [M7B, M15B], set(), 4 * GIB)
    assert d.ok and d.model == "qwen2.5:1.5b" and d.substituted and not d.downgraded


def test_model_embedding_dilewati():
    d = choose_model("qwen2.5:3b", [EMBED], set(), 8 * GIB)
    assert not d.ok and d.reason == "no_models"


def test_tanpa_model():
    d = choose_model("qwen2.5:3b", [], set(), 8 * GIB)
    assert not d.ok and d.reason == "no_models"
