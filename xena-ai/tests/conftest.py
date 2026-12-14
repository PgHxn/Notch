import faulthandler
import json
from dataclasses import dataclass, field

import httpx
import pytest

from app.actions.permissions import PermissionStore
from app.brain.ram_guard import GIB
from app.brain.router import BrainRouter
from app.main import Services
from app.secrets_store import MemorySecretStore
from app.settings_store import SettingsStore


@pytest.fixture(autouse=True)
def _data_pengguna_sementara(tmp_path, monkeypatch):
    """Tes tidak boleh menulis ke %APPDATA% asli (memori, proyek, pemakaian Groq, model). Semua ke folder sementara."""
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))


@pytest.fixture(autouse=True)
def _jaga_tes_menggantung():
    """Tes WebSocket menunggu frame tanpa batas waktu. Kalau ada yang menggantung (mis. regresi),
    hentikan proses dengan jejak tumpukan alih-alih menunggu selamanya."""
    faulthandler.dump_traceback_later(60, exit=True)
    yield
    faulthandler.cancel_dump_traceback_later()


@dataclass
class Call:
    method: str
    url: str
    body: dict | None
    headers: dict


@dataclass
class FakeNet:
    """Pengganti jaringan: cocokkan (method, potongan URL) -> respons. Tanpa rute = koneksi ditolak."""

    routes: list = field(default_factory=list)
    calls: list = field(default_factory=list)

    def add(self, method: str, url_part: str, response):
        """response: dict/list (200 JSON), (status, json), Exception, atau callable(request)."""
        self.routes.append((method.upper(), url_part, response))

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = None
        if request.content:
            try:
                body = json.loads(request.content)
            except ValueError:
                body = None
        self.calls.append(Call(request.method, str(request.url), body, dict(request.headers)))
        for method, part, response in self.routes:
            if method == request.method and part in str(request.url):
                if callable(response):
                    return response(request)
                if isinstance(response, Exception):
                    raise response
                if isinstance(response, tuple):
                    return httpx.Response(response[0], json=response[1])
                return httpx.Response(200, json=response)
        raise httpx.ConnectError("koneksi ditolak", request=request)

    def calls_to(self, url_part: str) -> list[Call]:
        return [c for c in self.calls if url_part in c.url]


@pytest.fixture
def net():
    return FakeNet()


@pytest.fixture
def client(net):
    return httpx.AsyncClient(transport=httpx.MockTransport(net))


@pytest.fixture
def secrets():
    return MemorySecretStore()


@pytest.fixture
def settings(tmp_path):
    return SettingsStore(tmp_path / "settings.json")


@pytest.fixture
def router(settings, secrets, client):
    return BrainRouter(settings, secrets, client, available_ram=lambda: 16 * GIB)


@pytest.fixture
def permissions(tmp_path):
    return PermissionStore(tmp_path / "permissions.json")


@pytest.fixture
def services(settings, secrets, client, router, permissions):
    return Services(settings, secrets, router, client, permissions)


def ollama_ok(net, models=(("qwen2.5:3b", 2 * GIB),), loaded=(), reply="Halo dari Ollama."):
    net.add("GET", "/api/tags", {"models": [{"name": n, "size": s} for n, s in models]})
    net.add("GET", "/api/ps", {"models": [{"name": n} for n in loaded]})
    net.add("POST", "/api/chat", {"message": {"role": "assistant", "content": reply}})


def openai_ok(net, host="api.example.com", reply="Halo dari cloud."):
    net.add("POST", f"{host}/v1/chat/completions", {"choices": [{"message": {"content": reply}}]})
    net.add("GET", f"{host}/v1/models", {"data": [{"id": "m-b"}, {"id": "m-a"}]})


CLOUD = {
    "kind": "openai_compat",
    "name": "Contoh",
    "base_url": "https://api.example.com/v1",
    "model": "m-a",
    "needs_key": True,
}


def add_cloud(settings, secrets, key="kunci-rahasia-123"):
    from app.secrets_store import provider_key_id
    from app.settings_store import provider_from_input

    cfg = provider_from_input(dict(CLOUD), set())
    settings.upsert_provider(cfg)
    if key:
        secrets.set(provider_key_id(cfg.id), key)
    return cfg


@pytest.fixture
def anyio_backend():
    return "asyncio"
