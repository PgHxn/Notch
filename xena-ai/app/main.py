"""Xena Core: server FastAPI + WebSocket lokal (hanya 127.0.0.1)."""
import asyncio
import hmac
import json
import os
import secrets
import socket

import uvicorn
from fastapi import FastAPI, WebSocket, WebSocketDisconnect

from . import __version__, config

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

STATES = {"offline", "idle", "listening", "thinking", "speaking", "awaiting_approval"}


def create_app(token: str) -> FastAPI:
    app = FastAPI(title="Xena Core", version=__version__, docs_url=None, redoc_url=None)
    app.state.xena_state = "idle"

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
        try:
            raw = await asyncio.wait_for(ws.receive_text(), timeout=AUTH_TIMEOUT)
            msg = json.loads(raw)
            supplied = msg.get("token", "") if msg.get("type") == "auth" else ""
        except (asyncio.TimeoutError, ValueError, WebSocketDisconnect, AttributeError):
            supplied = ""
        if not (isinstance(supplied, str) and hmac.compare_digest(supplied, token)):
            await ws.close(code=CLOSE_UNAUTHORIZED)
            return

        await ws.send_json({"type": "ready", "state": app.state.xena_state, "version": __version__})
        try:
            while True:
                try:
                    msg = json.loads(await ws.receive_text())
                except ValueError:
                    await ws.send_json({"type": "error", "message": "pesan bukan JSON"})
                    continue
                kind = msg.get("type") if isinstance(msg, dict) else None
                if kind == "ping":
                    await ws.send_json({"type": "pong"})
                elif kind == "get_state":
                    await ws.send_json({"type": "state", "state": app.state.xena_state})
                elif kind == "user_message":
                    # Sementara: otak AI baru ada di Step 3.
                    await ws.send_json(
                        {"type": "message", "role": "assistant", "text": "Otak AI belum disiapkan. Atur provider di pengaturan Xena."}
                    )
                else:
                    await ws.send_json({"type": "error", "message": f"tipe tidak dikenal: {kind}"})
        except WebSocketDisconnect:
            pass

    return app


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def run() -> None:
    token = os.environ.get("XENA_TOKEN") or secrets.token_urlsafe(32)
    port = int(os.environ.get("XENA_PORT", "0")) or _free_port()
    config.write_session(port, token)
    try:
        uvicorn.run(create_app(token), host="127.0.0.1", port=port, log_level="warning", access_log=False)
    finally:
        config.clear_session()


if __name__ == "__main__":
    run()
