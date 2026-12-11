"""Xena Core: server FastAPI + WebSocket lokal (hanya 127.0.0.1)."""
from __future__ import annotations

import asyncio
import hmac
import json
import logging
import os
import secrets
import socket
from contextlib import asynccontextmanager
from dataclasses import dataclass

import httpx
import uvicorn
from fastapi import FastAPI, WebSocket, WebSocketDisconnect

from . import __version__, config
from .actions.approvals import ApprovalBroker
from .actions.bridge import IslandBridge
from .actions.local import LocalActions
from .actions.permissions import PermissionEngine, PermissionStore
from .actions.projects import ProjectError, ProjectStore
from .actions.runner import ActionRunner
from .actions.workspace import Workspace
from .brain.router import BrainRouter, Reply
from .hub import ROLE_NOTCH, Client, Hub, normalize_role
from .memory.manager import MemoryManager
from .memory.store import MemoryError_, MemoryStore
from .secrets_store import KeyringSecretStore, SecretStore, SecretStoreError, provider_key_id
from .settings_store import SettingsStore, clean_api_key, provider_from_input

log = logging.getLogger("xena.main")

# Origin webview Tauri (prod Windows, dev Vite). Halaman web lain ditolak.
ALLOWED_ORIGINS = {
    "tauri://localhost",
    "http://tauri.localhost",
    "https://tauri.localhost",
    "http://localhost:1420",
    "http://127.0.0.1:1420",
}
AUTH_TIMEOUT = 3.0
CLOSE_UNAUTHORIZED = 4401
MAX_USER_CHARS = 4000


@dataclass
class Services:
    settings: SettingsStore
    secrets: SecretStore
    router: BrainRouter
    http: httpx.AsyncClient
    permissions: PermissionStore
    projects: ProjectStore | None = None  # None = kontrol proyek dan file tidak aktif
    memory_store: MemoryStore | None = None  # None = memori tidak aktif

    @classmethod
    def build(cls) -> "Services":
        settings = SettingsStore()
        secrets_store = KeyringSecretStore()
        http = httpx.AsyncClient(timeout=httpx.Timeout(10.0, connect=5.0))
        return cls(
            settings, secrets_store, BrainRouter(settings, secrets_store, http), http, PermissionStore(), ProjectStore(),
            MemoryStore(),
        )


def create_app(token: str, services: Services | None = None) -> FastAPI:
    hub = Hub()
    chat_lock = asyncio.Lock()
    tasks: set[asyncio.Task] = set()
    holder: dict[str, Services] = {}
    engines: dict[str, PermissionEngine] = {}

    async def set_waiting(waiting: bool) -> None:
        await set_state("awaiting_approval" if waiting else "thinking")

    broker = ApprovalBroker(hub.send_notch, on_waiting=set_waiting)
    bridge = IslandBridge(hub.send_notch)

    def memory_payload(s: Services) -> dict:
        if s.memory_store is None:
            return {"type": "memory", "items": [], "labels": {}, "max_items": 0, "no_cloud": False}
        return s.memory_store.payload(no_cloud=s.settings.settings.no_memory_to_cloud)

    def wire(s: Services) -> Services:
        """Pasang penjalan aksi (izin + notch) dan memori ke otak AI."""
        if s.memory_store is not None and s.router.memory is None:
            async def memory_changed() -> None:
                await hub.broadcast(memory_payload(s))

            s.router.memory = MemoryManager(s.memory_store, s.router.ask_for_memory, memory_changed)
        engines["e"] = PermissionEngine(s.permissions, broker)
        if s.router.actions is None:
            async def projects_changed() -> None:
                if s.projects is not None:
                    await hub.broadcast(s.projects.payload())

            workspace = Workspace(s.projects, on_projects_changed=projects_changed) if s.projects is not None else None
            s.router.actions = ActionRunner(engines["e"], bridge, LocalActions(), workspace)
        return s

    def svc() -> Services:
        if "s" not in holder:
            holder["s"] = wire(Services.build())
        return holder["s"]

    def perms() -> PermissionEngine:
        svc()
        return engines["e"]

    if services is not None:
        holder["s"] = wire(services)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        yield
        for task in list(tasks):
            task.cancel()
        if "s" in holder:
            await holder["s"].http.aclose()

    app = FastAPI(title="Xena Core", version=__version__, docs_url=None, redoc_url=None, lifespan=lifespan)
    app.state.xena_state = "idle"

    async def set_state(state: str) -> None:
        app.state.xena_state = state
        await hub.broadcast({"type": "state", "state": state})

    async def broadcast_brain() -> None:
        status = await svc().router.status()
        await hub.broadcast(status.payload())

    # ── Chat ────────────────────────────────────────────────
    async def run_chat(text: str) -> None:
        async with chat_lock:
            await set_state("thinking")
            always_before: set[str] = set()
            try:
                always_before = svc().permissions.ids()
                reply = await svc().router.reply(text)
            except Exception:  # noqa: BLE001
                log.exception("Chat gagal")
                reply = Reply("Maaf, terjadi kesalahan saat memproses pesanmu.", "error")
            for notice in reply.notices:
                await hub.broadcast({"type": "notice", "text": notice})
            await hub.broadcast({"type": "message", "role": "assistant", "text": reply.text})
            # "Selalu izinkan" dari Kartu Izin mengubah daftar: segarkan tab Izin yang sedang terbuka.
            if "s" in holder and holder["s"].permissions.ids() != always_before:
                await hub.broadcast(perms().payload())
            await set_state("idle")
            await broadcast_brain()
            memory = holder["s"].router.memory if "s" in holder else None
            if memory is not None and reply.recordable:
                task = memory.schedule(text, reply.text)  # catat di latar belakang, tidak menghambat jawaban
                if task is not None:
                    tasks.add(task)
                    task.add_done_callback(tasks.discard)

    async def on_user_message(client: Client, msg: dict) -> None:
        text = msg.get("text")
        if not isinstance(text, str) or not text.strip():
            await client.send({"type": "error", "message": "Pesan kosong."})
            return
        task = asyncio.create_task(run_chat(text.strip()[:MAX_USER_CHARS]))
        tasks.add(task)
        task.add_done_callback(tasks.discard)

    # ── Pengaturan ──────────────────────────────────────────
    async def send_settings(client: Client, **extra) -> None:
        payload = await svc().router.settings_payload()
        payload.update(extra)
        await client.send(payload)

    async def on_settings_get(client: Client, msg: dict) -> None:
        await send_settings(client)

    async def on_provider_save(client: Client, msg: dict) -> None:
        s = svc()
        try:
            data = msg.get("provider")
            existing = {p.id for p in s.settings.settings.providers}
            cfg = provider_from_input(data, existing)
            new_key = msg.get("api_key")
            if new_key not in (None, ""):
                s.secrets.set(provider_key_id(cfg.id), clean_api_key(new_key))
            elif msg.get("clear_key"):
                s.secrets.delete(provider_key_id(cfg.id))
            elif cfg.needs_key and not s.secrets.get(provider_key_id(cfg.id)):
                raise ValueError("Kunci API wajib diisi untuk provider ini.")
            s.settings.upsert_provider(cfg)
        except (ValueError, SecretStoreError) as exc:
            await client.send({"type": "error", "context": "provider_save", "message": str(exc)})
            return
        await send_settings(client, saved_id=cfg.id)
        await broadcast_brain()

    async def on_provider_delete(client: Client, msg: dict) -> None:
        s = svc()
        pid = msg.get("id")
        if not isinstance(pid, str) or not s.settings.delete_provider(pid):
            await client.send({"type": "error", "context": "provider_delete", "message": "Provider tidak ditemukan."})
            return
        try:
            s.secrets.delete(provider_key_id(pid))
        except SecretStoreError:
            log.warning("Kunci provider %s tidak bisa dihapus dari penyimpanan aman", pid)
        await send_settings(client)
        await broadcast_brain()

    async def on_provider_select(client: Client, msg: dict) -> None:
        try:
            svc().settings.select(str(msg.get("id")))
        except ValueError as exc:
            await client.send({"type": "error", "context": "provider_select", "message": str(exc)})
            return
        await send_settings(client)
        await broadcast_brain()

    async def on_settings_update(client: Client, msg: dict) -> None:
        values = msg.get("values") or {}
        try:
            svc().settings.update(values)
        except ValueError as exc:
            await client.send({"type": "error", "context": "settings_update", "message": str(exc)})
            return
        await send_settings(client)
        await broadcast_brain()
        if isinstance(values, dict) and "no_memory_to_cloud" in values:
            await hub.broadcast(memory_payload(svc()))

    async def on_provider_test(client: Client, msg: dict) -> None:
        s = svc()
        request_id = msg.get("request_id")
        try:
            data = msg.get("provider")
            existing = {p.id for p in s.settings.settings.providers}
            cfg = provider_from_input(data, existing)
            api_key = msg.get("api_key")
            api_key = clean_api_key(api_key) if api_key not in (None, "") else s.secrets.get(provider_key_id(cfg.id))
        except (ValueError, SecretStoreError) as exc:
            await client.send(
                {"type": "provider_test_result", "request_id": request_id, "ok": False, "message": str(exc), "models": []}
            )
            return
        result = await s.router.test_provider(cfg, api_key)
        await client.send(
            {
                "type": "provider_test_result",
                "request_id": request_id,
                "ok": result.ok,
                "message": result.message,
                "models": result.models,
                "model_ok": result.model_ok,
            }
        )

    async def on_ollama_detect(client: Client, msg: dict) -> None:
        await send_settings_forced(client)
        await broadcast_brain()

    async def send_settings_forced(client: Client) -> None:
        payload = await svc().router.settings_payload(force_ollama=True)
        await client.send(payload)

    async def on_ram_free(client: Client, msg: dict) -> None:
        freed = await svc().router.free_ram()
        await client.send({"type": "ram_freed", "models": freed})
        await send_settings(client)

    # ── Izin & aksi ─────────────────────────────────────────
    # Hanya jendela notch yang boleh menjawab Kartu Izin dan mengirim hasil aksi.
    async def on_approval_response(client: Client, msg: dict) -> None:
        if client.role == ROLE_NOTCH:
            broker.resolve(msg.get("id"), msg.get("decision"))

    async def on_action_result(client: Client, msg: dict) -> None:
        if client.role == ROLE_NOTCH:
            bridge.resolve(msg.get("id"), msg.get("ok"), msg.get("data"), msg.get("error"))

    async def on_permissions_get(client: Client, msg: dict) -> None:
        await client.send(perms().payload())

    async def on_permission_set(client: Client, msg: dict) -> None:
        action_id = msg.get("id")
        if not isinstance(action_id, str) or not perms().set_always(action_id, msg.get("always") is True):
            await client.send({"type": "error", "context": "permission_set", "message": "Aksi tidak bisa diubah izinnya."})
            return
        await hub.broadcast(perms().payload())

    async def on_permissions_clear(client: Client, msg: dict) -> None:
        svc().permissions.clear()
        await hub.broadcast(perms().payload())

    # ── Proyek (folder yang boleh disentuh Xena) ────────────
    async def on_projects_get(client: Client, msg: dict) -> None:
        store = svc().projects
        await client.send(store.payload() if store else {"type": "projects", "projects": []})

    async def on_project_add(client: Client, msg: dict) -> None:
        store = svc().projects
        try:
            if store is None:
                raise ProjectError("Fitur proyek tidak aktif.")
            store.add(msg.get("path"))
        except ProjectError as exc:
            await client.send({"type": "error", "context": "project_add", "message": str(exc)})
            return
        await hub.broadcast(store.payload())

    async def on_project_remove(client: Client, msg: dict) -> None:
        store = svc().projects
        if store is not None and store.remove(msg.get("path")):
            await hub.broadcast(store.payload())

    # ── Memori (Kelola Memori di Pengaturan) ────────────────
    async def memory_action(client: Client, context: str, action) -> None:
        s = svc()
        try:
            if s.memory_store is None:
                raise MemoryError_("Memori tidak aktif.")
            await asyncio.to_thread(action, s.memory_store)
        except MemoryError_ as exc:
            await client.send({"type": "error", "context": context, "message": str(exc)})
            return
        await hub.broadcast(memory_payload(s))

    async def on_memory_get(client: Client, msg: dict) -> None:
        await client.send(memory_payload(svc()))

    async def on_memory_update(client: Client, msg: dict) -> None:
        await memory_action(client, "memory_update", lambda st: st.update(msg.get("id"), msg.get("text")))

    async def on_memory_delete(client: Client, msg: dict) -> None:
        await memory_action(client, "memory_delete", lambda st: st.delete(msg.get("id")))

    async def on_memory_delete_category(client: Client, msg: dict) -> None:
        await memory_action(client, "memory_delete", lambda st: st.delete_category(msg.get("category")))

    async def on_memory_delete_all(client: Client, msg: dict) -> None:
        await memory_action(client, "memory_delete", lambda st: st.delete_all())

    async def on_memory_seen(client: Client, msg: dict) -> None:
        s = svc()
        if s.memory_store is not None:
            await asyncio.to_thread(s.memory_store.mark_all_seen)

    handlers = {
        "memory_get": on_memory_get,
        "memory_update": on_memory_update,
        "memory_delete": on_memory_delete,
        "memory_delete_category": on_memory_delete_category,
        "memory_delete_all": on_memory_delete_all,
        "memory_seen": on_memory_seen,
        "projects_get": on_projects_get,
        "project_add": on_project_add,
        "project_remove": on_project_remove,
        "user_message": on_user_message,
        "settings_get": on_settings_get,
        "provider_save": on_provider_save,
        "provider_delete": on_provider_delete,
        "provider_select": on_provider_select,
        "settings_update": on_settings_update,
        "provider_test": on_provider_test,
        "ollama_detect": on_ollama_detect,
        "ram_free": on_ram_free,
        "approval_response": on_approval_response,
        "action_result": on_action_result,
        "permissions_get": on_permissions_get,
        "permission_set": on_permission_set,
        "permissions_clear": on_permissions_clear,
    }

    # ── Endpoint ────────────────────────────────────────────
    @app.get("/health")
    async def health():
        return {"status": "ok", "version": __version__}

    @app.websocket("/ws")
    async def ws_endpoint(ws: WebSocket):
        # Tolak halaman web lain sebelum handshake selesai. Klien non-browser tidak
        # mengirim Origin; mereka tetap wajib membawa token.
        origin = ws.headers.get("origin")
        if origin is not None and origin not in ALLOWED_ORIGINS:
            await ws.close(code=1008)
            return

        await ws.accept()

        # Token dikirim sebagai pesan pertama (bukan di URL, agar tidak masuk log).
        role = normalize_role(None)
        try:
            raw = await asyncio.wait_for(ws.receive_text(), timeout=AUTH_TIMEOUT)
            msg = json.loads(raw)
            supplied = msg.get("token", "") if msg.get("type") == "auth" else ""
            role = normalize_role(msg.get("role"))
        except (asyncio.TimeoutError, ValueError, WebSocketDisconnect, AttributeError):
            supplied = ""
        if not (isinstance(supplied, str) and hmac.compare_digest(supplied, token)):
            await ws.close(code=CLOSE_UNAUTHORIZED)
            return

        client = Client(ws, role)
        hub.add(client)
        log.info("Klien terhubung: %s", client.role)
        try:
            await client.send({"type": "ready", "state": app.state.xena_state, "version": __version__})
            await client.send((await svc().router.status()).payload())
            while True:
                try:
                    msg = json.loads(await ws.receive_text())
                except ValueError:
                    await client.send({"type": "error", "message": "pesan bukan JSON"})
                    continue
                kind = msg.get("type") if isinstance(msg, dict) else None
                if kind == "ping":
                    await client.send({"type": "pong"})
                elif kind == "get_state":
                    await client.send({"type": "state", "state": app.state.xena_state})
                elif kind in handlers:
                    try:
                        await handlers[kind](client, msg)
                    except Exception:  # noqa: BLE001
                        log.exception("Handler %s gagal", kind)
                        await client.send({"type": "error", "message": "Terjadi kesalahan di Xena Core."})
                else:
                    await client.send({"type": "error", "message": f"tipe tidak dikenal: {kind}"})
        except WebSocketDisconnect:
            pass
        finally:
            hub.discard(client)
            log.info("Klien terputus: %s", client.role)
            if client.role == ROLE_NOTCH and not hub.has_notch():
                # Tanpa notch, izin dan aksi yang menunggu tidak akan pernah terjawab.
                broker.cancel_all()
                bridge.fail_all()

    return app


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def run() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    token = os.environ.get("XENA_TOKEN") or secrets.token_urlsafe(32)
    port = int(os.environ.get("XENA_PORT", "0")) or _free_port()
    config.write_session(port, token)
    try:
        uvicorn.run(create_app(token), host="127.0.0.1", port=port, log_level="warning", access_log=False)
    finally:
        config.clear_session()


if __name__ == "__main__":
    run()
