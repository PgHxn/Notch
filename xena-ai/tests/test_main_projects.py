"""Daftar proyek lewat WebSocket: tambah, hapus, dan siaran ke semua jendela."""
import pytest
from fastapi.testclient import TestClient

from app.actions.projects import ProjectStore
from app.main import create_app
from tests.test_main import TOKEN, open_ws, receive_until


@pytest.fixture
def api(services, tmp_path):
    services.projects = ProjectStore(tmp_path / "projects.json")
    return TestClient(create_app(TOKEN, services))


def make_dir(tmp_path, name):
    path = tmp_path / "kode" / name
    path.mkdir(parents=True)
    return str(path)


def test_daftar_kosong_di_awal(api):
    ws, c = open_ws(api)
    try:
        c.send_json({"type": "projects_get"})
        assert receive_until(c, "projects")["projects"] == []
    finally:
        ws.__exit__(None, None, None)


def test_tambah_proyek_disiarkan_ke_semua_jendela_dan_hapus(api, tmp_path):
    ws1, c1 = open_ws(api)
    ws2, c2 = open_ws(api)
    path = make_dir(tmp_path, "Widget")
    try:
        c1.send_json({"type": "project_add", "path": path})
        for client in (c1, c2):
            msg = receive_until(client, "projects")
            assert [(p["name"], p["exists"]) for p in msg["projects"]] == [("Widget", True)]
        c1.send_json({"type": "project_remove", "path": msg["projects"][0]["path"]})
        for client in (c1, c2):
            assert receive_until(client, "projects")["projects"] == []
    finally:
        ws2.__exit__(None, None, None)
        ws1.__exit__(None, None, None)


@pytest.mark.parametrize("value", ["", "relatif", None, 5, "D:\\folder\\yang\\tidak\\ada"])
def test_tambah_alamat_tidak_valid_menghasilkan_error(api, value):
    ws, c = open_ws(api)
    try:
        c.send_json({"type": "project_add", "path": value})
        err = receive_until(c, "error")
        assert err["context"] == "project_add" and err["message"]
        c.send_json({"type": "projects_get"})
        assert receive_until(c, "projects")["projects"] == []
    finally:
        ws.__exit__(None, None, None)


def test_hapus_yang_tidak_ada_tidak_menyiarkan_apa_apa(api):
    ws, c = open_ws(api)
    try:
        c.send_json({"type": "project_remove", "path": "D:\\tidak\\ada"})
        c.send_json({"type": "ping"})
        assert c.receive_json()["type"] == "pong"
    finally:
        ws.__exit__(None, None, None)


def test_tanpa_penyimpanan_proyek_fitur_nonaktif(services):
    services.projects = None
    ws, c = open_ws(TestClient(create_app(TOKEN, services)))
    try:
        c.send_json({"type": "project_add", "path": "C:\\x"})
        assert "tidak aktif" in receive_until(c, "error")["message"]
        c.send_json({"type": "projects_get"})
        assert receive_until(c, "projects")["projects"] == []
    finally:
        ws.__exit__(None, None, None)
