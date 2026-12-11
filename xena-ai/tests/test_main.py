import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.main import CLOSE_UNAUTHORIZED, create_app
from app.secrets_store import provider_key_id
from tests.conftest import CLOUD, add_cloud, ollama_ok, openai_ok

TOKEN = "token-uji"


@pytest.fixture
def api(services):
    return TestClient(create_app(TOKEN, services))


def open_ws(api):
    """Sambung + auth; lewati `ready` dan `brain_status` awal."""
    ws = api.websocket_connect("/ws")
    ws_ctx = ws.__enter__()
    ws_ctx.send_json({"type": "auth", "token": TOKEN})
    assert ws_ctx.receive_json()["type"] == "ready"
    assert ws_ctx.receive_json()["type"] == "brain_status"
    return ws, ws_ctx


def receive_until(ws, kind, limit=12):
    for _ in range(limit):
        msg = ws.receive_json()
        if msg["type"] == kind:
            return msg
    raise AssertionError(f"tidak menerima {kind}")


def test_health(api):
    r = api.get("/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"


def test_auth_ok_dan_ping(api):
    ws, c = open_ws(api)
    try:
        c.send_json({"type": "ping"})
        assert c.receive_json() == {"type": "pong"}
        c.send_json({"type": "get_state"})
        assert c.receive_json() == {"type": "state", "state": "idle"}
    finally:
        ws.__exit__(None, None, None)


def test_token_salah_ditolak(api):
    with api.websocket_connect("/ws") as ws:
        ws.send_json({"type": "auth", "token": "salah"})
        with pytest.raises(WebSocketDisconnect) as e:
            ws.receive_json()
        assert e.value.code == CLOSE_UNAUTHORIZED


def test_pesan_pertama_bukan_auth_ditolak(api):
    with api.websocket_connect("/ws") as ws:
        ws.send_json({"type": "ping"})
        with pytest.raises(WebSocketDisconnect) as e:
            ws.receive_json()
        assert e.value.code == CLOSE_UNAUTHORIZED


def test_origin_asing_ditolak(api):
    with pytest.raises(WebSocketDisconnect):
        with api.websocket_connect("/ws", headers={"origin": "https://evil.example"}):
            pass


def test_origin_tauri_diterima(api):
    with api.websocket_connect("/ws", headers={"origin": "http://tauri.localhost"}) as ws:
        ws.send_json({"type": "auth", "token": TOKEN})
        assert ws.receive_json()["type"] == "ready"


def test_tipe_tak_dikenal(api):
    ws, c = open_ws(api)
    try:
        c.send_json({"type": "aneh"})
        assert c.receive_json()["type"] == "error"
    finally:
        ws.__exit__(None, None, None)


def test_user_message_tanpa_otak(api):
    ws, c = open_ws(api)
    try:
        c.send_json({"type": "user_message", "text": "halo"})
        assert receive_until(c, "state")["state"] == "thinking"
        msg = receive_until(c, "message")
        assert msg["role"] == "assistant" and "belum punya otak AI" in msg["text"]
        assert receive_until(c, "state")["state"] == "idle"
    finally:
        ws.__exit__(None, None, None)


def test_user_message_dengan_ollama(api, net):
    ollama_ok(net, reply="Siap membantu.")
    ws, c = open_ws(api)
    try:
        c.send_json({"type": "user_message", "text": "halo"})
        assert receive_until(c, "message")["text"] == "Siap membantu."
    finally:
        ws.__exit__(None, None, None)


def test_pesan_kosong_ditolak(api):
    ws, c = open_ws(api)
    try:
        c.send_json({"type": "user_message", "text": "   "})
        assert c.receive_json()["type"] == "error"
    finally:
        ws.__exit__(None, None, None)


def test_simpan_provider_tidak_membocorkan_kunci(api, secrets, settings):
    ws, c = open_ws(api)
    try:
        c.send_json({"type": "provider_save", "provider": dict(CLOUD), "api_key": "kunci-super-rahasia"})
        msg = receive_until(c, "settings")
        assert "kunci-super-rahasia" not in str(msg)
        saved = next(p for p in msg["providers"] if p["id"] == msg["saved_id"])
        assert saved["has_key"] is True and msg["active_id"] == saved["id"]
        assert secrets.get(provider_key_id(saved["id"])) == "kunci-super-rahasia"
        brain = receive_until(c, "brain_status")
        assert brain["mode"] == "cloud" and "Contoh" in brain["label"]
        assert "kunci-super-rahasia" not in (settings._path).read_text(encoding="utf-8")
    finally:
        ws.__exit__(None, None, None)


def test_simpan_provider_tanpa_kunci_ditolak(api):
    ws, c = open_ws(api)
    try:
        c.send_json({"type": "provider_save", "provider": dict(CLOUD)})
        err = receive_until(c, "error")
        assert err["context"] == "provider_save" and "Kunci API" in err["message"]
    finally:
        ws.__exit__(None, None, None)


def test_ubah_provider_tanpa_kunci_baru_mempertahankan_kunci_lama(api, settings, secrets):
    cfg = add_cloud(settings, secrets)
    ws, c = open_ws(api)
    try:
        c.send_json({"type": "provider_save", "provider": {**CLOUD, "id": cfg.id, "model": "m-b"}})
        msg = receive_until(c, "settings")
        assert msg["providers"][0]["model"] == "m-b" and msg["providers"][0]["has_key"]
        assert secrets.get(provider_key_id(cfg.id)) == "kunci-rahasia-123"
    finally:
        ws.__exit__(None, None, None)


def test_input_provider_tidak_valid(api):
    ws, c = open_ws(api)
    try:
        c.send_json({"type": "provider_save", "provider": {**CLOUD, "base_url": "bukan-url"}, "api_key": "k"})
        assert receive_until(c, "error")["context"] == "provider_save"
    finally:
        ws.__exit__(None, None, None)


def test_hapus_provider_menghapus_kunci(api, settings, secrets):
    cfg = add_cloud(settings, secrets)
    ws, c = open_ws(api)
    try:
        c.send_json({"type": "provider_delete", "id": cfg.id})
        assert receive_until(c, "settings")["providers"] == []
        assert secrets.get(provider_key_id(cfg.id)) is None
    finally:
        ws.__exit__(None, None, None)


def test_pilih_provider_dan_ganti_tanpa_restart(api, settings, secrets, net):
    first = add_cloud(settings, secrets)
    ollama_ok(net)
    openai_ok(net)
    ws, c = open_ws(api)
    try:
        c.send_json({"type": "provider_select", "id": "ollama"})
        assert receive_until(c, "settings")["active_id"] == "ollama"
        assert receive_until(c, "brain_status")["mode"] == "ollama"
        c.send_json({"type": "user_message", "text": "halo"})
        assert receive_until(c, "message")["text"] == "Halo dari Ollama."
        c.send_json({"type": "provider_select", "id": first.id})
        receive_until(c, "settings")
        c.send_json({"type": "user_message", "text": "halo lagi"})
        assert receive_until(c, "message")["text"] == "Halo dari cloud."
    finally:
        ws.__exit__(None, None, None)


def test_tes_koneksi(api, net):
    net.add("GET", "/v1/models", {"data": [{"id": "m-a"}]})
    ws, c = open_ws(api)
    try:
        c.send_json({"type": "provider_test", "request_id": "r1", "provider": dict(CLOUD), "api_key": "kunci"})
        res = receive_until(c, "provider_test_result")
        assert res["request_id"] == "r1" and res["ok"] and res["models"] == ["m-a"]
        assert "kunci" not in str(res)
    finally:
        ws.__exit__(None, None, None)


def test_tes_koneksi_memakai_kunci_tersimpan(api, settings, secrets, net):
    cfg = add_cloud(settings, secrets)
    net.add("GET", "/v1/models", {"data": [{"id": "m-a"}]})
    ws, c = open_ws(api)
    try:
        c.send_json({"type": "provider_test", "request_id": "r2", "provider": {**CLOUD, "id": cfg.id}})
        assert receive_until(c, "provider_test_result")["ok"]
        assert net.calls_to("/v1/models")[0].headers["authorization"] == "Bearer kunci-rahasia-123"
    finally:
        ws.__exit__(None, None, None)


def test_settings_update_dan_onboarding(api):
    ws, c = open_ws(api)
    try:
        c.send_json({"type": "settings_update", "values": {"onboarding_dismissed": True, "fallback_to_ollama": False}})
        msg = receive_until(c, "settings")
        assert msg["onboarding_dismissed"] is True and msg["fallback_to_ollama"] is False
        assert receive_until(c, "brain_status")["needs_setup"] is False
    finally:
        ws.__exit__(None, None, None)


def test_deteksi_ollama_dan_bebaskan_ram(api, net):
    ollama_ok(net, loaded=("qwen2.5:3b",))
    net.add("POST", "/api/generate", {"done": True})
    ws, c = open_ws(api)
    try:
        c.send_json({"type": "ollama_detect"})
        msg = receive_until(c, "settings")
        assert msg["ollama"]["detected"] and msg["ollama"]["models"][0]["name"] == "qwen2.5:3b"
        c.send_json({"type": "ram_free"})
        assert receive_until(c, "ram_freed")["models"] == ["qwen2.5:3b"]
    finally:
        ws.__exit__(None, None, None)


def test_siaran_ke_semua_klien(api):
    ws1, c1 = open_ws(api)
    ws2, c2 = open_ws(api)
    try:
        c1.send_json({"type": "settings_update", "values": {"onboarding_dismissed": True}})
        receive_until(c1, "settings")
        assert receive_until(c2, "brain_status")["needs_setup"] is False
    finally:
        ws2.__exit__(None, None, None)
        ws1.__exit__(None, None, None)
