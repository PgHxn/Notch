"""Alur lengkap lewat WebSocket: pesan -> Kartu Izin -> aksi di notch -> hasil.

Notch palsu = klien WebSocket berperan `notch` yang menjawab izin dan menjalankan aksi.
"""
import json

import pytest
from fastapi.testclient import TestClient

from app.actions.permissions import PermissionStore
from app.main import create_app

TOKEN = "token-uji"


@pytest.fixture
def api(services):
    return TestClient(create_app(TOKEN, services))


def connect(api, role=None):
    ws = api.websocket_connect("/ws")
    c = ws.__enter__()
    auth = {"type": "auth", "token": TOKEN}
    if role:
        auth["role"] = role
    c.send_json(auth)
    assert c.receive_json()["type"] == "ready"
    assert c.receive_json()["type"] == "brain_status"
    return ws, c


def receive_until(c, kind, limit=20):
    for _ in range(limit):
        msg = c.receive_json()
        if msg["type"] == kind:
            return msg
    raise AssertionError(f"tidak menerima {kind}")


def frames_until_turn_end(c):
    """Semua pesan sampai `brain_status`, yang selalu menutup satu giliran chat."""
    frames = []
    for _ in range(40):
        msg = c.receive_json()
        frames.append(msg)
        if msg["type"] == "brain_status":
            return frames
    raise AssertionError("giliran chat tidak selesai")


def assistant_text(c):
    while True:
        msg = receive_until(c, "message")
        if msg["role"] == "assistant":
            return msg["text"]


def test_alur_penuh_volume_diizinkan_sekali(api):
    ws, notch = connect(api, "notch")
    try:
        notch.send_json({"type": "user_message", "text": "kecilkan volume ke 30%"})

        card = receive_until(notch, "approval_request")
        assert card["tier"] == 2 and card["title"] == "Atur volume laptop ke 30%"
        assert card["preview"] == "volume.set(level=30)"

        notch.send_json({"type": "approval_response", "id": card["id"], "decision": "once"})
        request = receive_until(notch, "action_request")
        assert request["action"] == "volume.set" and request["args"] == {"level": 30}

        notch.send_json({"type": "action_result", "id": request["id"], "ok": True, "data": {"volume": 30, "muted": False}})
        assert assistant_text(notch) == "Volume laptop diatur ke 30%."
    finally:
        ws.__exit__(None, None, None)


def test_status_menunggu_izin_dan_kembali(api):
    ws, notch = connect(api, "notch")
    try:
        notch.send_json({"type": "user_message", "text": "volume 20"})
        states = []
        card = None
        while card is None:
            msg = notch.receive_json()
            if msg["type"] == "state":
                states.append(msg["state"])
            elif msg["type"] == "approval_request":
                card = msg
        notch.send_json({"type": "approval_response", "id": card["id"], "decision": "deny"})
        while True:
            msg = notch.receive_json()
            if msg["type"] == "state":
                states.append(msg["state"])
            if msg["type"] == "message":
                break
        assert states[0] == "thinking" and "awaiting_approval" in states
        assert states.index("awaiting_approval") < len(states) - 1
    finally:
        ws.__exit__(None, None, None)


def test_izin_ditolak_aksi_tidak_dikirim_ke_notch(api):
    ws, notch = connect(api, "notch")
    try:
        notch.send_json({"type": "user_message", "text": "nyalakan dnd"})
        card = receive_until(notch, "approval_request")
        notch.send_json({"type": "approval_response", "id": card["id"], "decision": "deny"})
        assert assistant_text(notch) == "Pengguna menolak aksi ini."
    finally:
        ws.__exit__(None, None, None)


def test_selalu_izinkan_tersimpan_dan_dipakai_berikutnya(api, permissions):
    ws, notch = connect(api, "notch")
    try:
        notch.send_json({"type": "user_message", "text": "volume 40"})
        card = receive_until(notch, "approval_request")
        notch.send_json({"type": "approval_response", "id": card["id"], "decision": "always"})
        request = receive_until(notch, "action_request")
        notch.send_json({"type": "action_result", "id": request["id"], "ok": True, "data": {"volume": 40}})
        assistant_text(notch)
        assert permissions.is_always("volume.set")

        # Kedua kalinya: langsung ke notch tanpa Kartu Izin.
        notch.send_json({"type": "user_message", "text": "volume 70"})
        request = receive_until(notch, "action_request")
        assert request["args"] == {"level": 70}
        notch.send_json({"type": "action_result", "id": request["id"], "ok": True, "data": {"volume": 70}})
        assert assistant_text(notch) == "Volume laptop diatur ke 70%."
    finally:
        ws.__exit__(None, None, None)


def test_selalu_izinkan_dari_kartu_menyegarkan_tab_izin(api):
    ws_n, notch = connect(api, "notch")
    ws_s, settings = connect(api, "settings")
    try:
        notch.send_json({"type": "user_message", "text": "volume 40"})
        card = receive_until(notch, "approval_request")
        notch.send_json({"type": "approval_response", "id": card["id"], "decision": "always"})
        request = receive_until(notch, "action_request")
        notch.send_json({"type": "action_result", "id": request["id"], "ok": True, "data": {"volume": 40}})
        frames = frames_until_turn_end(settings)
        payloads = [m for m in frames if m["type"] == "permissions"]
        assert len(payloads) == 1
        assert {a["id"]: a for a in payloads[0]["actions"]}["volume.set"]["always"] is True
    finally:
        ws_s.__exit__(None, None, None)
        ws_n.__exit__(None, None, None)


def test_izin_sekali_tidak_menyiarkan_daftar_izin(api):
    ws_n, notch = connect(api, "notch")
    ws_s, settings = connect(api, "settings")
    try:
        notch.send_json({"type": "user_message", "text": "volume 40"})
        card = receive_until(notch, "approval_request")
        notch.send_json({"type": "approval_response", "id": card["id"], "decision": "once"})
        request = receive_until(notch, "action_request")
        notch.send_json({"type": "action_result", "id": request["id"], "ok": True, "data": {"volume": 40}})
        frames = frames_until_turn_end(settings)
        assert any(m["type"] == "message" for m in frames)
        assert not any(m["type"] == "permissions" for m in frames)
    finally:
        ws_s.__exit__(None, None, None)
        ws_n.__exit__(None, None, None)


def test_aksi_tier1_tanpa_kartu_izin(api):
    ws, notch = connect(api, "notch")
    try:
        notch.send_json({"type": "user_message", "text": "lagu apa ini"})
        request = receive_until(notch, "action_request")
        assert request["action"] == "media.now_playing"
        notch.send_json(
            {"type": "action_result", "id": request["id"], "ok": True,
             "data": {"has_session": True, "title": "Judul", "artist": "Penyanyi", "playing": True, "app": "Spotify"}}
        )
        assert assistant_text(notch) == 'Sedang diputar: "Judul" oleh Penyanyi di Spotify.'
    finally:
        ws.__exit__(None, None, None)


def test_aksi_lokal_tidak_butuh_notch(api):
    ws, settings_client = connect(api, "settings")
    try:
        settings_client.send_json({"type": "user_message", "text": "jam berapa sekarang"})
        assert assistant_text(settings_client).startswith("Sekarang ")
    finally:
        ws.__exit__(None, None, None)


def test_kegagalan_di_notch_dilaporkan(api):
    ws, notch = connect(api, "notch")
    try:
        notch.send_json({"type": "user_message", "text": "lagu berikutnya"})
        card = receive_until(notch, "approval_request")
        notch.send_json({"type": "approval_response", "id": card["id"], "decision": "once"})
        request = receive_until(notch, "action_request")
        notch.send_json({"type": "action_result", "id": request["id"], "ok": False, "error": "Tidak ada pemutar media."})
        assert assistant_text(notch) == "Gagal: Tidak ada pemutar media."
    finally:
        ws.__exit__(None, None, None)


def test_jendela_pengaturan_tidak_bisa_menyetujui_izin(api):
    ws_n, notch = connect(api, "notch")
    ws_s, settings_client = connect(api, "settings")
    try:
        notch.send_json({"type": "user_message", "text": "nyalakan dnd"})
        card = receive_until(notch, "approval_request")
        # Klien non-notch mencoba menyetujui: harus diabaikan.
        settings_client.send_json({"type": "approval_response", "id": card["id"], "decision": "once"})
        settings_client.send_json({"type": "ping"})
        assert receive_until(settings_client, "pong")
        notch.send_json({"type": "approval_response", "id": card["id"], "decision": "deny"})
        assert assistant_text(notch) == "Pengguna menolak aksi ini."
    finally:
        ws_s.__exit__(None, None, None)
        ws_n.__exit__(None, None, None)


def test_hanya_notch_yang_menerima_kartu_izin(api):
    ws_n, notch = connect(api, "notch")
    ws_s, settings_client = connect(api, "settings")
    try:
        settings_client.send_json({"type": "user_message", "text": "nyalakan dnd"})
        card = receive_until(notch, "approval_request")
        notch.send_json({"type": "approval_response", "id": card["id"], "decision": "deny"})
        seen = []
        while True:
            msg = settings_client.receive_json()
            seen.append(msg["type"])
            if msg["type"] == "message":
                break
        assert "approval_request" not in seen and "action_request" not in seen
    finally:
        ws_s.__exit__(None, None, None)
        ws_n.__exit__(None, None, None)


def test_tanpa_notch_izin_tidak_bisa_diminta(api):
    ws, settings_client = connect(api, "settings")
    try:
        settings_client.send_json({"type": "user_message", "text": "volume 30"})
        assert assistant_text(settings_client) == "Notch tidak terhubung, jadi izin tidak bisa diminta."
    finally:
        ws.__exit__(None, None, None)


def test_notch_putus_saat_menunggu_izin_membatalkan_aksi(api):
    ws_s, settings_client = connect(api, "settings")
    ws_n, notch = connect(api, "notch")
    settings_client.send_json({"type": "user_message", "text": "volume 30"})
    receive_until(notch, "approval_request")
    ws_n.__exit__(None, None, None)  # notch ditutup saat kartu izin tampil
    assert assistant_text(settings_client) == "Notch tidak terhubung, jadi izin tidak bisa diminta."
    ws_s.__exit__(None, None, None)


def test_hasil_aksi_dari_klien_non_notch_diabaikan(api):
    ws_n, notch = connect(api, "notch")
    ws_s, settings_client = connect(api, "settings")
    try:
        notch.send_json({"type": "user_message", "text": "lagu apa ini"})
        request = receive_until(notch, "action_request")
        # Klien palsu mengirim hasil lebih dulu: tidak boleh dipercaya.
        settings_client.send_json({"type": "action_result", "id": request["id"], "ok": True, "data": {"has_session": False}})
        settings_client.send_json({"type": "ping"})
        receive_until(settings_client, "pong")
        notch.send_json({"type": "action_result", "id": request["id"], "ok": True, "data": {"has_session": True, "title": "Asli", "artist": "", "playing": True, "app": ""}})
        assert assistant_text(notch) == 'Sedang diputar: "Asli".'
    finally:
        ws_s.__exit__(None, None, None)
        ws_n.__exit__(None, None, None)


def test_id_izin_asing_tidak_membuat_error(api):
    ws, notch = connect(api, "notch")
    try:
        notch.send_json({"type": "approval_response", "id": "tidak-ada", "decision": "once"})
        notch.send_json({"type": "action_result", "id": "tidak-ada", "ok": True})
        notch.send_json({"type": "ping"})
        assert receive_until(notch, "pong")
    finally:
        ws.__exit__(None, None, None)


def test_peran_tidak_dikenal_menjadi_ui_biasa(api):
    ws, c = connect(api, "admin")
    try:
        c.send_json({"type": "user_message", "text": "volume 30"})
        assert assistant_text(c) == "Notch tidak terhubung, jadi izin tidak bisa diminta."
    finally:
        ws.__exit__(None, None, None)


# ── Tab Izin di jendela Pengaturan ──────────────────────────
def test_permissions_get_dan_set(api, permissions):
    ws, c = connect(api, "settings")
    try:
        c.send_json({"type": "permissions_get"})
        payload = receive_until(c, "permissions")
        by_id = {a["id"]: a for a in payload["actions"]}
        assert by_id["volume.set"]["tier"] == 2 and by_id["volume.set"]["always"] is False

        c.send_json({"type": "permission_set", "id": "volume.set", "always": True})
        updated = receive_until(c, "permissions")
        assert {a["id"]: a for a in updated["actions"]}["volume.set"]["always"] is True
        assert permissions.is_always("volume.set")

        c.send_json({"type": "permission_set", "id": "volume.set", "always": False})
        assert {a["id"]: a for a in receive_until(c, "permissions")["actions"]}["volume.set"]["always"] is False
    finally:
        ws.__exit__(None, None, None)


def test_permission_set_menolak_tier1_dan_id_asing(api, permissions):
    ws, c = connect(api, "settings")
    try:
        for bad in ("system.status", "tidak.ada", None, 5):
            c.send_json({"type": "permission_set", "id": bad, "always": True})
            assert receive_until(c, "error")["context"] == "permission_set"
        assert permissions.ids() == set()
    finally:
        ws.__exit__(None, None, None)


def test_permissions_clear_menyiarkan_ke_semua_klien(api, permissions):
    permissions.allow("volume.set")
    permissions.allow("media.next")
    ws_a, a = connect(api, "settings")
    ws_b, b = connect(api, "notch")
    try:
        a.send_json({"type": "permissions_clear"})
        for client in (a, b):
            payload = receive_until(client, "permissions")
            assert not any(x["always"] for x in payload["actions"])
        assert permissions.ids() == set()
    finally:
        ws_b.__exit__(None, None, None)
        ws_a.__exit__(None, None, None)


def test_izin_tersimpan_di_file(api, tmp_path, permissions):
    ws, c = connect(api, "settings")
    try:
        c.send_json({"type": "permission_set", "id": "dnd.set", "always": True})
        receive_until(c, "permissions")
        saved = json.loads((tmp_path / "permissions.json").read_text(encoding="utf-8"))
        assert saved["always_allow"] == ["dnd.set"]
        assert PermissionStore(tmp_path / "permissions.json").is_always("dnd.set")
    finally:
        ws.__exit__(None, None, None)


def test_klien_tanpa_peran_masih_bisa_masuk(api):
    ws, c = connect(api)
    try:
        c.send_json({"type": "ping"})
        assert c.receive_json() == {"type": "pong"}
    finally:
        ws.__exit__(None, None, None)
