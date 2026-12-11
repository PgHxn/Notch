import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.main import CLOSE_UNAUTHORIZED, create_app

TOKEN = "token-uji"


@pytest.fixture
def client():
    return TestClient(create_app(TOKEN))


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_auth_ok_dan_ping(client):
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "auth", "token": TOKEN})
        assert ws.receive_json()["type"] == "ready"
        ws.send_json({"type": "ping"})
        assert ws.receive_json() == {"type": "pong"}
        ws.send_json({"type": "get_state"})
        assert ws.receive_json() == {"type": "state", "state": "idle"}


def test_token_salah_ditolak(client):
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "auth", "token": "salah"})
        with pytest.raises(WebSocketDisconnect) as e:
            ws.receive_json()
        assert e.value.code == CLOSE_UNAUTHORIZED


def test_pesan_pertama_bukan_auth_ditolak(client):
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "ping"})
        with pytest.raises(WebSocketDisconnect) as e:
            ws.receive_json()
        assert e.value.code == CLOSE_UNAUTHORIZED


def test_origin_asing_ditolak(client):
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws", headers={"origin": "https://evil.example"}):
            pass


def test_origin_tauri_diterima(client):
    with client.websocket_connect("/ws", headers={"origin": "http://tauri.localhost"}) as ws:
        ws.send_json({"type": "auth", "token": TOKEN})
        assert ws.receive_json()["type"] == "ready"


def test_user_message_dibalas_sementara(client):
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "auth", "token": TOKEN})
        ws.receive_json()
        ws.send_json({"type": "user_message", "text": "halo"})
        reply = ws.receive_json()
        assert reply["type"] == "message" and reply["role"] == "assistant"
