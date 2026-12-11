import httpx
import pytest

from app.brain.ram_guard import GIB
from app.brain.router import MSG_NO_BRAIN, BrainRouter, clean_reply
from app.settings_store import OLLAMA_ID
from tests.conftest import CLOUD, add_cloud, ollama_ok, openai_ok

pytestmark = pytest.mark.anyio


def make_router(settings, secrets, client, ram=16 * GIB):
    return BrainRouter(settings, secrets, client, available_ram=lambda: ram)


async def test_tanpa_otak_dan_tanpa_ollama(router, net):
    status = await router.status()
    assert status.mode == "none" and status.needs_setup
    reply = await router.reply("halo")
    assert reply.kind == "setup" and reply.text == MSG_NO_BRAIN


async def test_onboarding_ditunda_menghilangkan_needs_setup(router, settings):
    settings.update({"onboarding_dismissed": True})
    assert not (await router.status()).needs_setup


async def test_ollama_terdeteksi_dipakai_otomatis(router, net):
    ollama_ok(net)
    status = await router.status()
    assert status.mode == "ollama" and "qwen2.5:3b" in status.label
    reply = await router.reply("halo")
    assert reply.kind == "llm" and reply.text == "Halo dari Ollama."


async def test_cloud_dipakai_dan_system_prompt_terkirim(router, settings, secrets, net):
    add_cloud(settings, secrets)
    openai_ok(net)
    reply = await router.reply("siapa kamu?")
    assert reply.text == "Halo dari cloud."
    body = net.calls_to("chat/completions")[0].body
    assert body["messages"][0]["role"] == "system" and "Xena" in body["messages"][0]["content"]
    assert body["messages"][-1] == {"role": "user", "content": "siapa kamu?"}
    assert net.calls_to("chat/completions")[0].headers["authorization"] == "Bearer kunci-rahasia-123"


async def test_data_sensitif_tidak_pernah_dikirim(router, settings, secrets, net):
    add_cloud(settings, secrets)
    openai_ok(net)
    await router.reply("pin saya 987654 dan kartu 4111 1111 1111 1111")
    await router.reply("lanjut ya")  # riwayat ikut terkirim; harus tetap tersaring
    for call in net.calls_to("chat/completions"):
        raw = str(call.body)
        assert "987654" not in raw and "4111" not in raw
    assert "[disembunyikan]" in str(net.calls_to("chat/completions")[0].body)


async def test_riwayat_dikirim_sebagai_konteks(router, settings, secrets, net):
    add_cloud(settings, secrets)
    openai_ok(net)
    await router.reply("pertama")
    await router.reply("kedua")
    roles = [m["role"] for m in net.calls_to("chat/completions")[1].body["messages"]]
    assert roles == ["system", "user", "assistant", "user"]


async def test_fallback_ke_ollama_saat_offline(router, settings, secrets, net):
    add_cloud(settings, secrets)
    net.add("POST", "api.example.com", httpx.ConnectError("offline"))
    ollama_ok(net)
    reply = await router.reply("halo")
    assert reply.kind == "llm" and reply.text == "Halo dari Ollama."
    assert any("offline" in n for n in reply.notices)


async def test_ollama_baru_dinyalakan_terdeteksi_saat_gagal(router, settings, secrets, net):
    add_cloud(settings, secrets)
    net.add("POST", "api.example.com", httpx.ConnectError("offline"))
    first = await router.ollama_status()  # Ollama belum nyala -> di-cache sebagai tidak ada
    assert not first.detected
    ollama_ok(net)  # lalu pengguna menyalakannya
    reply = await router.reply("halo")
    assert reply.text == "Halo dari Ollama."


async def test_auth_error_tidak_fallback(router, settings, secrets, net):
    add_cloud(settings, secrets)
    net.add("POST", "api.example.com", (401, {"error": {"message": "bad"}}))
    ollama_ok(net)
    reply = await router.reply("halo")
    assert reply.kind == "error" and "Kunci API ditolak" in reply.text
    assert not net.calls_to("/api/chat")
    assert reply.notices == []


async def test_fallback_dimatikan(router, settings, secrets, net):
    add_cloud(settings, secrets)
    settings.update({"fallback_to_ollama": False})
    net.add("POST", "api.example.com", httpx.ConnectError("offline"))
    ollama_ok(net)
    reply = await router.reply("halo")
    assert reply.kind == "error" and not net.calls_to("/api/chat")


async def test_ollama_dipilih_eksplisit(router, settings, secrets, net):
    add_cloud(settings, secrets)
    settings.select(OLLAMA_ID)
    openai_ok(net)
    ollama_ok(net)
    reply = await router.reply("halo")
    assert reply.text == "Halo dari Ollama." and not net.calls_to("chat/completions")


async def test_provider_tanpa_kunci_dilewati(router, settings, secrets, net):
    add_cloud(settings, secrets, key=None)
    ollama_ok(net)
    assert (await router.status()).mode == "ollama"


async def test_ram_terbatas_turun_ke_model_kecil(settings, secrets, client, net):
    router = make_router(settings, secrets, client, ram=3 * GIB)
    ollama_ok(net, models=(("qwen2.5:3b", 2 * GIB), ("qwen2.5:1.5b", 1 * GIB)))
    reply = await router.reply("halo")
    assert reply.kind == "llm"
    assert net.calls_to("/api/chat")[0].body["model"] == "qwen2.5:1.5b"
    assert any("model lebih kecil" in n for n in reply.notices)


async def test_ram_tidak_cukup_memberi_pesan_bukan_crash(settings, secrets, client, net):
    router = make_router(settings, secrets, client, ram=1 * GIB)
    ollama_ok(net, models=(("qwen2.5:3b", 2 * GIB),))
    reply = await router.reply("halo")
    assert reply.kind == "error" and "RAM tidak cukup" in reply.text
    assert not net.calls_to("/api/chat")


async def test_model_pilihan_belum_terpasang(settings, secrets, client, net):
    router = make_router(settings, secrets, client)
    ollama_ok(net, models=(("llama3.2:3b", 2 * GIB),))
    reply = await router.reply("halo")
    assert net.calls_to("/api/chat")[0].body["model"] == "llama3.2:3b"
    assert any("belum terpasang" in n for n in reply.notices)


async def test_perintah_tanpa_ai_saat_tak_ada_otak(router):
    reply = await router.reply("atur volume ke 30%")
    assert reply.kind == "offline_cmd" and "volume ke 30%" in reply.text


async def test_perintah_tanpa_ai_saat_cloud_gagal(router, settings, secrets, net):
    add_cloud(settings, secrets)
    settings.update({"fallback_to_ollama": False})
    net.add("POST", "api.example.com", httpx.ConnectError("offline"))
    reply = await router.reply("pause musik")
    assert reply.kind == "offline_cmd"


async def test_free_ram_membuang_model_termuat(router, net):
    ollama_ok(net, loaded=("qwen2.5:3b",))
    net.add("POST", "/api/generate", {"done": True})
    assert await router.free_ram() == ["qwen2.5:3b"]
    assert net.calls_to("/api/generate")[0].body["keep_alive"] == 0


async def test_free_ram_saat_ollama_mati(router):
    assert await router.free_ram() == []


async def test_test_provider_berhasil(router, net):
    from app.settings_store import provider_from_input

    cfg = provider_from_input(dict(CLOUD), set())
    net.add("GET", "/v1/models", {"data": [{"id": "m-a"}, {"id": "m-b"}]})
    result = await router.test_provider(cfg, "kunci")
    assert result.ok and result.models == ["m-a", "m-b"] and result.model_ok


async def test_test_provider_model_tidak_ada_di_daftar(router, net):
    from app.settings_store import provider_from_input

    cfg = provider_from_input({**CLOUD, "model": "tidak-ada"}, set())
    net.add("GET", "/v1/models", {"data": [{"id": "m-a"}]})
    result = await router.test_provider(cfg, "kunci")
    assert result.ok and not result.model_ok and "pilih model lain" in result.message


async def test_test_provider_kunci_salah(router, net):
    from app.settings_store import provider_from_input

    cfg = provider_from_input(dict(CLOUD), set())
    net.add("GET", "/v1/models", (401, {"error": {"message": "x"}}))
    result = await router.test_provider(cfg, "salah")
    assert not result.ok and "Kunci API ditolak" in result.message


async def test_test_provider_tanpa_endpoint_models_pakai_chat(router, net):
    from app.settings_store import provider_from_input

    cfg = provider_from_input(dict(CLOUD), set())
    net.add("GET", "/v1/models", (404, {}))
    net.add("POST", "/chat/completions", {"choices": [{"message": {"content": "ok"}}]})
    result = await router.test_provider(cfg, "kunci")
    assert result.ok and "daftar model tidak tersedia" in result.message


async def test_test_provider_wajib_kunci(router):
    from app.settings_store import provider_from_input

    cfg = provider_from_input(dict(CLOUD), set())
    result = await router.test_provider(cfg, None)
    assert not result.ok


async def test_settings_payload_tidak_memuat_kunci(router, settings, secrets):
    add_cloud(settings, secrets, key="kunci-sangat-rahasia")
    payload = await router.settings_payload()
    assert payload["providers"][0]["has_key"] is True
    assert "kunci-sangat-rahasia" not in str(payload)
    assert {p["preset"] for p in payload["presets"]} >= {"gemini", "openai", "groq", "custom"}


def test_clean_reply_membuang_think():
    assert clean_reply("<think>mikir dulu</think>Jawabannya 4.") == "Jawabannya 4."
    assert clean_reply("<think>x</think>") == "(tidak ada jawaban)"

