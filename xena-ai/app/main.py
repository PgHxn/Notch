"""Xena Core: server FastAPI + WebSocket lokal (hanya 127.0.0.1)."""
from __future__ import annotations

import asyncio
import hmac
import json
import logging
import os
import re
import secrets
import socket
import sys
import threading
from collections.abc import Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass

import httpx
import psutil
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
from .brain.redactor import redact_text
from .brain.quick import QuickReplies, fixed_phrases
from .brain.router import BrainRouter, Reply
from .hub import ROLE_NOTCH, ROLE_SETTINGS, Client, Hub, normalize_role
from .memory.manager import MemoryManager
from .memory.store import MemoryError_, MemoryStore
from .vision.command import wants_screen
from .vision.screen import ScreenReader, VisionError
from .voice.api_stt import ApiTranscriber
from .voice.cache import PhraseCache
from .voice.offline import OfflineVoice
from .voice.player import Player
from .voice.speaker_id import MAX_SAMPLES, MIN_SAMPLES, SpeakerError, SpeakerModel, Verdict, Voiceprint, VoiceprintStore
from .voice.spoken import READ_ALL_NOW, STOP_SPEAKING, SUMMARY_MODE, chunk_for_speech, parse_speech_command, to_speech
from .voice.synth import Speaker, Synth
from .voice.tts_vendors import VENDORS, vendor_key_id, vendor_synthesize, vendor_voices
from .voice.tts import EDGE_PITCH, EDGE_RATE, EDGE_VOICES, TtsError, api_synthesize, decode_audio_bytes, default_tts_model, edge_synthesize, resolve_tts_target
from .voice.engine import SpeechEngine, UsageStore, default_stt_model, resolve_api_target
from .voice.flow import VoiceFlow
from .voice.recorder import Recorder, RecorderError, list_input_devices, to_whisper_audio
from .voice.stt import MODELS as STT_MODELS
from .voice.stt import Transcriber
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
NOTCH_SETTLE_SECONDS = 0.15


@dataclass
class Services:
    settings: SettingsStore
    secrets: SecretStore
    router: BrainRouter
    http: httpx.AsyncClient
    permissions: PermissionStore
    projects: ProjectStore | None = None  # None = kontrol proyek dan file tidak aktif
    memory_store: MemoryStore | None = None  # None = memori tidak aktif
    voice: VoiceFlow | None = None  # None = suara tidak aktif (dibuat saat server nyata berjalan)
    speaker: Speaker | None = None
    voiceprint: Voiceprint | None = None
    screen: ScreenReader | None = None  # None = Xena tidak bisa melihat layar
    use_voice: bool = False
    quick_replies: bool = False  # jawaban siap pakai + audio tersimpan

    @classmethod
    def build(cls) -> "Services":
        settings = SettingsStore()
        secrets_store = KeyringSecretStore()
        http = httpx.AsyncClient(timeout=httpx.Timeout(10.0, connect=5.0))
        return cls(
            settings, secrets_store, BrainRouter(settings, secrets_store, http), http, PermissionStore(), ProjectStore(),
            MemoryStore(),
            use_voice=True,
            quick_replies=True,
            screen=ScreenReader(),
        )


def create_app(token: str, services: Services | None = None) -> FastAPI:
    hub = Hub()
    chat_lock = asyncio.Lock()
    tasks: set[asyncio.Task] = set()
    holder: dict[str, Services] = {}
    engines: dict[str, PermissionEngine] = {}
    ptt_error: dict[str, str | None] = {}  # galat pemasangan tombol PTT dari notch

    async def set_waiting(waiting: bool) -> None:
        await set_state("awaiting_approval" if waiting else "thinking")

    broker = ApprovalBroker(hub.send_notch, on_waiting=set_waiting)
    bridge = IslandBridge(hub.send_notch)

    def memory_payload(s: Services) -> dict:
        if s.memory_store is None:
            return {"type": "memory", "items": [], "labels": {}, "max_items": 0, "no_cloud": False}
        return s.memory_store.payload(no_cloud=s.settings.settings.no_memory_to_cloud)

    async def voice_payload(s: Services) -> dict:
        st = s.settings.settings
        flow = s.voice
        stt = flow.transcriber if flow else None
        api = stt.api_status if stt is not None else {
            "ready": False, "provider": None, "problem": None, "used_seconds": 0, "limit_seconds": 0, "cooldown": False,
        }
        stt_cfg = s.settings.get_provider(st.stt_provider_id) if st.stt_provider_id else None
        api_providers = [{"id": p.id, "name": p.name} for p in st.providers if p.kind == "openai_compat"]
        devices = await asyncio.to_thread(list_input_devices)
        return {
            "type": "voice",
            "shortcut": st.ptt_shortcut,
            "mic": st.mic_device,
            "stt_model": st.stt_model,
            "stt_models": list(STT_MODELS),
            "engine": st.stt_engine,
            "api_provider": st.stt_provider_id,
            "api_providers": api_providers,
            "api_model": st.stt_api_model,
            "api_default_model": default_stt_model(stt_cfg.base_url) if stt_cfg else "",
            "api_daily_minutes": st.api_daily_minutes,
            "api": api,
            "devices": devices,
            "enabled": flow is not None,
            "stt": {
                "state": stt.state if stt else "idle",
                "downloaded": stt.downloaded if stt else False,
                "error": stt.error if stt else None,
            },
            "ptt_error": ptt_error.get("text"),
            "tts": tts_payload(s),
            "voiceprint": voiceprint_payload(s),
        }

    enroll = {"recording": False, "message": None}  # pendaftaran voiceprint dari jendela Pengaturan

    def voiceprint_payload(s: Services) -> dict:
        vp, st = s.voiceprint, s.settings.settings
        if vp is None:
            return {"available": False}
        return {
            "available": True,
            "model": {"state": vp.model.state, "downloaded": vp.model.downloaded, "error": vp.model.error},
            "enrolled": vp.store.exists,
            "enabled": st.voiceprint_enabled,
            "strictness": st.voiceprint_strictness,
            "threshold": vp.threshold,
            "pending": len(vp.pending),
            "min_samples": MIN_SAMPLES,
            "max_samples": MAX_SAMPLES,
            "recording": enroll["recording"],
            "last_score": vp.last_score,
            "last_ok": vp.last_ok,
            "message": enroll["message"],
        }

    def make_voiceprint(s: Services) -> Voiceprint:
        async def on_status() -> None:
            await hub.broadcast(await voice_payload(s))

        return Voiceprint(
            SpeakerModel(s.http, on_status=on_status),
            VoiceprintStore(),
            get_strictness=lambda: s.settings.settings.voiceprint_strictness,
        )

    def vendor_choice(s: Services, vendor: str) -> tuple[str, str]:
        """(model, id suara) untuk ElevenLabs/Cartesia."""
        st = s.settings.settings
        model, voice = (st.tts_eleven_model, st.tts_eleven_voice) if vendor == "elevenlabs" else (st.tts_cartesia_model, st.tts_cartesia_voice)
        return model or VENDORS[vendor].models[0], voice

    def vendor_key(s: Services, vendor: str) -> str | None:
        try:
            return s.secrets.get(vendor_key_id(vendor))
        except SecretStoreError:
            return None

    def vendor_problem(s: Services, vendor: str) -> str | None:
        if not vendor_key(s, vendor):
            return f"Kunci API {VENDORS[vendor].label} belum disimpan."
        if not vendor_choice(s, vendor)[1]:
            return f"Suara {VENDORS[vendor].label} belum dipilih."
        return None

    def vendors_payload(s: Services) -> dict:
        synth = s.speaker.synth if s.speaker else None
        result = {}
        for name, info in VENDORS.items():
            model, voice = vendor_choice(s, name)
            result[name] = {
                "label": info.label, "models": list(info.models), "model": model, "voice": voice,
                "has_key": bool(vendor_key(s, name)), "problem": vendor_problem(s, name),
                "cooldown": bool(synth and synth.cooling(name)),
            }
        return result

    def make_phrase_cache(s: Services) -> PhraseCache:
        def identity(engine: str) -> str:
            st = s.settings.settings
            if engine in VENDORS:
                return "|".join(vendor_choice(s, engine))
            if engine == "api":
                return "|".join((st.tts_provider_id or "", st.tts_api_model, st.tts_api_voice))
            return "|".join((st.tts_voice, EDGE_RATE, EDGE_PITCH))

        chunks = [chunk for phrase in fixed_phrases() for chunk in chunk_for_speech(phrase)]
        return PhraseCache(config.data_dir() / "voice_cache", chunks, identity=identity)

    prewarm: dict[str, asyncio.Task] = {}

    def prewarm_voice() -> None:
        s = holder.get("s")
        if s is None or not s.quick_replies or s.speaker is None or s.settings.settings.tts_muted:
            return
        if "task" in prewarm:
            prewarm["task"].cancel()  # suara bisa baru saja diganti
        task = prewarm["task"] = asyncio.create_task(s.speaker.synth.prewarm(fixed_phrases()))
        tasks.add(task)
        task.add_done_callback(tasks.discard)

    def tts_payload(s: Services) -> dict:
        st = s.settings.settings
        spk = s.speaker
        cfg = s.settings.get_provider(st.tts_provider_id) if st.tts_provider_id else None
        offline = spk.synth.offline if spk else None
        return {
            "muted": st.tts_muted,
            "engine": st.tts_engine,
            "voice": st.tts_voice,
            "voices": list(EDGE_VOICES),
            "read_all": st.tts_read_all,
            "provider": st.tts_provider_id,
            "model": st.tts_api_model,
            "default_model": default_tts_model(cfg.base_url) if cfg else "",
            "api_voice": st.tts_api_voice,
            "daily_chars": st.tts_api_daily_chars,
            "vendors": vendors_payload(s),
            "used_chars": spk.synth.used_chars if spk else 0,
            "api": spk.synth.api_status if spk else {"ready": False, "problem": None, "used_chars": 0, "limit_chars": 0, "cooldown": False},
            "offline": {"checked": bool(offline and offline._checked), "voice": offline._voice if offline else None},
        }

    def tts_problem(s: Services) -> str | None:
        try:
            resolve_tts_target(s.settings, s.secrets)
        except TtsError as exc:
            return exc.message
        return None

    def make_local_stt(s: Services, name: str) -> Transcriber:
        async def on_status() -> None:
            await hub.broadcast(await voice_payload(s))
            if s.voice is not None and s.voice.transcriber.state == "downloading":
                await hub.broadcast({"type": "transcript", "text": "Mengunduh model suara (sekali saja, ±150 MB)…"})

        return Transcriber(name, on_status=on_status)

    def make_engine(s: Services, name: str, notify) -> SpeechEngine:
        return SpeechEngine(
            make_local_stt(s, name),
            ApiTranscriber(s.http, lambda: resolve_api_target(s.settings, s.secrets)),
            get_engine=lambda: s.settings.settings.stt_engine,
            usage=UsageStore(config.data_dir() / "voice_usage.json"),
            get_limit_seconds=lambda: s.settings.settings.api_daily_minutes * 60,
            notify=notify,
        )

    def wire(s: Services) -> Services:
        """Pasang penjalan aksi (izin + notch), memori, dan suara ke otak AI."""
        if s.use_voice and s.voice is None:
            async def notify(text: str) -> None:
                await hub.broadcast({"type": "notice", "text": text})

            s.voiceprint = make_voiceprint(s)

            async def verify(audio):
                if not s.settings.settings.voiceprint_enabled:
                    return Verdict(True, None)
                verdict = await s.voiceprint.verify(audio)
                await hub.broadcast(await voice_payload(s))  # skor terakhir tampil di tab Suara
                return verdict

            s.voice = VoiceFlow(
                Recorder(device_name=lambda: s.settings.settings.mic_device),
                make_engine(s, s.settings.settings.stt_model, notify),
                get_state=lambda: app.state.xena_state,
                set_state=lambda state: set_state(state),
                broadcast=hub.broadcast,
                submit=lambda text: submit_chat(text, "voice"),
                notify=notify,
                stop_speech=lambda: stop_speaking(),
                verify=verify,
            )
            async def api_tts(text: str) -> bytes:
                return await api_synthesize(s.http, resolve_tts_target(s.settings, s.secrets), text)

            async def vendor_tts(vendor: str, text: str) -> bytes:
                model, voice = vendor_choice(s, vendor)
                return await vendor_synthesize(s.http, vendor, vendor_key(s, vendor) or "", model, voice, text)

            s.speaker = Speaker(
                Synth(
                    get_engine=lambda: s.settings.settings.tts_engine,
                    get_voice=lambda: s.settings.settings.tts_voice,
                    edge=lambda text, voice: edge_synthesize(text, voice),
                    api=api_tts,
                    vendor=vendor_tts,
                    vendor_problem=lambda name: vendor_problem(s, name),
                    api_problem=lambda: tts_problem(s),
                    decode=decode_audio_bytes,
                    player=Player(),
                    offline=OfflineVoice(),
                    usage=UsageStore(config.data_dir() / "tts_usage.json"),
                    get_limit_chars=lambda: s.settings.settings.tts_api_daily_chars,
                    notify=notify,
                    cache=make_phrase_cache(s) if s.quick_replies else None,
                ),
                get_state=lambda: app.state.xena_state,
                set_state=lambda state: set_state(state),
                broadcast=hub.broadcast,
            )
        if s.memory_store is not None and s.router.memory is None:
            async def memory_changed() -> None:
                await hub.broadcast(memory_payload(s))

            s.router.memory = MemoryManager(s.memory_store, s.router.ask_for_memory, memory_changed)
        if s.quick_replies and s.router.quick is None:
            s.router.quick = QuickReplies()
        s.router.can_see = s.screen is not None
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
    async def stop_speaking() -> bool:
        spk = holder["s"].speaker if "s" in holder else None
        return await spk.stop() if spk is not None else False

    speech_state = {"read_all_asks": 0}  # berapa kali pengguna minta "bacakan semua" (belajar kebiasaan)

    async def reply_text(text: str) -> None:
        await hub.broadcast({"type": "message", "role": "assistant", "text": text})

    async def handle_speech_command(text: str) -> bool:
        """Perintah tentang cara membaca ("bacakan semua", "ringkas saja", "stop"). True = sudah ditangani."""
        cmd = parse_speech_command(text)
        if cmd is None:
            return False
        s = svc()
        if cmd == STOP_SPEAKING:
            return True  # bacaan sudah dihentikan di awal giliran ini
        st = s.settings.settings
        if cmd == SUMMARY_MODE:
            speech_state["read_all_asks"] = 0
            s.settings.update({"tts_read_all": False})
            await hub.broadcast(await voice_payload(s))
            await reply_text("Siap, mulai sekarang jawaban panjang kubacakan ringkasnya saja.")
            return True
        last = next((m for m in reversed(s.router.history) if m.role == "assistant"), None)
        if last is None:
            await reply_text("Belum ada jawaban yang bisa kubacakan.")
        elif st.tts_muted or s.speaker is None:
            await reply_text("Suaraku sedang dibisukan. Nyalakan lagi lewat tombol speaker di panel.")
        else:
            speech_state["read_all_asks"] += 1
            if speech_state["read_all_asks"] >= 3 and not st.tts_read_all:
                s.settings.update({"tts_read_all": True})
                if s.memory_store is not None:
                    try:
                        await asyncio.to_thread(s.memory_store.add, "style", "Pengguna lebih suka jawaban panjang dibacakan lengkap.")
                    except MemoryError_:
                        pass
                await hub.broadcast(await voice_payload(s))
                await reply_text('Baik, mulai sekarang jawaban kubacakan lengkap. Bilang "ringkas saja" kalau mau kembali.')
            else:
                await reply_text("Baik, kubacakan lengkap.")
            s.speaker.speak(to_speech(last.content, read_all=True))
        return True

    @asynccontextmanager
    async def notch_see_through():
        """Selama cuplikan diambil, notch tidak ikut terfoto. Gagal = lanjut saja (notch ikut terlihat)."""
        hidden = hub.has_notch() and (await bridge.call("screen.exclude", {"on": True})).ok
        try:
            if hidden:
                await asyncio.sleep(NOTCH_SETTLE_SECONDS)  # beri Windows waktu menggambar ulang
            yield
        finally:
            if hidden:
                await bridge.call("screen.exclude", {"on": False})

    async def look_at_screen(text: str) -> Reply:
        """Satu cuplikan, hanya atas perintah eksplisit; gambarnya dibuang begitu jawaban diterima."""
        s = svc()
        if not await s.router.can_answer():
            return Reply("Belum ada otak AI yang siap, jadi layarmu tidak kuambil.", "setup")
        await hub.broadcast({"type": "notice", "text": "Mengambil 1 cuplikan layar..."})
        try:
            shot = await s.screen.capture(notch_see_through)
        except VisionError as exc:
            return Reply(str(exc), "error")
        if shot.hidden_lines:
            await hub.broadcast({"type": "notice", "text": f"{shot.hidden_lines} baris berisi data rahasia kuhitamkan sebelum dikirim."})
        return await s.router.vision_reply(text, shot.jpeg)

    async def run_chat(text: str, via: str = "text") -> None:
        async with chat_lock:
            await stop_speaking()  # pesan baru memotong bacaan yang masih berjalan
            if await handle_speech_command(text):
                return
            await set_state("thinking")
            always_before: set[str] = set()
            try:
                always_before = svc().permissions.ids()
                if svc().screen is not None and wants_screen(text):
                    reply = await look_at_screen(text)
                else:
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
            s = holder["s"]
            if via == "voice" and s.speaker is not None and not s.settings.settings.tts_muted:
                # Masuk lewat suara, dijawab lewat suara; yang panjang diringkas, lengkapnya di panel.
                # Pembuat suara juga layanan online, jadi teksnya disaring dulu.
                s.speaker.speak(to_speech(redact_text(reply.text).text, read_all=s.settings.settings.tts_read_all))

    def submit_chat(text: str, via: str = "text") -> None:
        task = asyncio.create_task(run_chat(text.strip()[:MAX_USER_CHARS], via))
        tasks.add(task)
        task.add_done_callback(tasks.discard)

    async def on_user_message(client: Client, msg: dict) -> None:
        text = msg.get("text")
        if not isinstance(text, str) or not text.strip():
            await client.send({"type": "error", "message": "Pesan kosong."})
            return
        submit_chat(text)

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

    # ── Suara: Push-to-Talk dan Pengaturan Suara ────────────
    # Hanya notch yang menekan tombol PTT; jendela lain tidak boleh mulai merekam.
    async def on_ptt_start(client: Client, msg: dict) -> None:
        flow = svc().voice
        if client.role == ROLE_NOTCH and flow is not None:
            await flow.ptt_start()

    async def on_ptt_stop(client: Client, msg: dict) -> None:
        flow = svc().voice
        if client.role == ROLE_NOTCH and flow is not None:
            task = asyncio.create_task(flow.ptt_stop())  # pengenalan suara tidak menahan koneksi
            tasks.add(task)
            task.add_done_callback(tasks.discard)

    async def on_ptt_status(client: Client, msg: dict) -> None:
        if client.role != ROLE_NOTCH:
            return
        error = msg.get("error")
        ptt_error["text"] = None if msg.get("ok") is True else (error[:200] if isinstance(error, str) else "Tombol tidak bisa dipasang.")
        await hub.broadcast(await voice_payload(svc()))

    async def on_voice_get(client: Client, msg: dict) -> None:
        s = svc()
        await client.send(await voice_payload(s))
        offline = s.speaker.synth.offline if s.speaker else None
        if offline is not None and not offline._checked:
            async def detect() -> None:  # cek suara offline di latar belakang (PowerShell, bisa beberapa detik)
                await offline.voice()
                await hub.broadcast(await voice_payload(s))

            task = asyncio.create_task(detect())
            tasks.add(task)
            task.add_done_callback(tasks.discard)

    # ── Voiceprint: pendaftaran dan pengelolaan (hanya dari jendela Pengaturan) ──
    async def voiceprint_changed(s: Services, message: str | None = None) -> None:
        enroll["message"] = message
        await hub.broadcast(await voice_payload(s))

    async def on_voiceprint(client: Client, msg: dict) -> None:
        s = svc()
        flow, vp = s.voice, s.voiceprint
        if client.role != ROLE_SETTINGS or flow is None or vp is None:
            return
        action = msg.get("action")
        if action == "prepare":
            async def prepare() -> None:
                try:
                    await vp.model.ensure_ready()
                except SpeakerError:
                    pass  # status galat sudah disiarkan lewat payload

            task = asyncio.create_task(prepare())
            tasks.add(task)
            task.add_done_callback(tasks.discard)
        elif action == "record_start":
            if flow.recorder.recording or app.state.xena_state != "idle":
                await voiceprint_changed(s, "Xena sedang sibuk. Coba lagi sebentar.")
                return
            await stop_speaking()
            try:
                flow.recorder.start()
            except RecorderError as exc:
                await voiceprint_changed(s, str(exc))
                return
            enroll["recording"] = True
            await set_state("listening")  # tombol bicara tidak bisa memotong rekaman ini
            await voiceprint_changed(s)
        elif action in ("record_stop", "record_cancel"):
            if not enroll["recording"]:
                return
            enroll["recording"] = False
            rec = await asyncio.to_thread(flow.recorder.stop)
            await set_state("idle")
            if action == "record_cancel":
                await voiceprint_changed(s, "Rekaman dibatalkan.")
                return
            if rec.silent:
                await voiceprint_changed(s, "Tidak ada suara terekam. Periksa mikrofon.")
                return
            await voiceprint_changed(s, "Memproses sampel…")

            async def process() -> None:
                try:
                    message = await vp.add_sample(await asyncio.to_thread(to_whisper_audio, rec))
                except SpeakerError as exc:
                    message = str(exc)
                except Exception:  # noqa: BLE001
                    log.exception("Sampel voiceprint gagal diproses")
                    message = "Sampel gagal diproses. Coba lagi."
                await voiceprint_changed(s, message)

            task = asyncio.create_task(process())
            tasks.add(task)
            task.add_done_callback(tasks.discard)
        elif action == "save":
            try:
                vp.save()
            except SpeakerError as exc:
                await voiceprint_changed(s, str(exc))
                return
            s.settings.update({"voiceprint_enabled": True})
            await voiceprint_changed(s, "Voiceprint tersimpan. Mulai sekarang tombol bicara hanya menerima suaramu.")
        elif action == "reset":
            vp.reset()
            await voiceprint_changed(s, "Sampel dibuang.")
        elif action == "delete":
            vp.delete()
            s.settings.update({"voiceprint_enabled": False})
            await voiceprint_changed(s, "Voiceprint dihapus permanen.")

    async def on_tts_mute(client: Client, msg: dict) -> None:
        s = svc()
        muted = msg.get("muted") is True
        s.settings.update({"tts_muted": muted})
        if muted:
            await stop_speaking()
        else:
            prewarm_voice()
        await hub.broadcast(await voice_payload(s))

    # Kunci dan daftar suara ElevenLabs/Cartesia: hanya dari jendela Pengaturan.
    async def on_tts_key(client: Client, msg: dict) -> None:
        s = svc()
        vendor = msg.get("vendor")
        if client.role != ROLE_SETTINGS or vendor not in VENDORS:
            return
        try:
            if msg.get("clear") is True:
                s.secrets.delete(vendor_key_id(vendor))
            else:
                s.secrets.set(vendor_key_id(vendor), clean_api_key(msg.get("api_key")))
        except (ValueError, SecretStoreError) as exc:
            await client.send({"type": "error", "context": "tts_key", "message": str(exc)})
            return
        if s.speaker is not None:
            s.speaker.synth.reset_cooldown(vendor)  # kunci baru: boleh dicoba lagi sekarang
        await hub.broadcast(await voice_payload(s))

    async def on_tts_voices(client: Client, msg: dict) -> None:
        s = svc()
        vendor = msg.get("vendor")
        if client.role != ROLE_SETTINGS or vendor not in VENDORS:
            return
        result: dict = {"type": "tts_voices", "vendor": vendor, "voices": [], "message": None}
        key = vendor_key(s, vendor)
        if not key:
            result["message"] = "Simpan kunci API dulu."
        else:
            try:
                result["voices"] = await vendor_voices(s.http, vendor, key)
                if not result["voices"]:
                    result["message"] = "Tidak ada suara yang dikembalikan."
            except TtsError as exc:
                result["message"] = exc.message
        await client.send(result)

    async def on_tts_test(client: Client, msg: dict) -> None:
        s = svc()
        if s.speaker is None:
            return
        if s.speaker.speak("Halo, aku Xena. Beginilah suaraku sekarang.") is None:
            await client.send({"type": "notice", "text": "Xena sedang sibuk. Coba lagi sebentar."})

    async def on_voice_update(client: Client, msg: dict) -> None:
        s = svc()
        values = msg.get("values")
        if not isinstance(values, dict):
            return
        wanted = {
            k: v
            for k, v in values.items()
            if k in (
                "ptt_shortcut", "mic_device", "stt_model", "stt_engine", "stt_provider_id", "stt_api_model", "api_daily_minutes",
                "tts_muted", "tts_engine", "tts_voice", "tts_read_all", "tts_provider_id", "tts_api_model", "tts_api_voice", "tts_api_daily_chars",
                "tts_eleven_voice", "tts_eleven_model", "tts_cartesia_voice", "tts_cartesia_model",
                "voiceprint_enabled", "voiceprint_strictness",
            )
        }
        before = s.settings.settings.stt_model
        try:
            s.settings.update(wanted)
        except ValueError as exc:
            await client.send({"type": "error", "context": "voice_update", "message": str(exc)})
            return
        if "ptt_shortcut" in wanted:
            ptt_error.clear()  # notch akan melaporkan hasil pemasangan yang baru
        if s.voice is not None and s.settings.settings.stt_model != before and not s.voice.recorder.recording:
            s.voice.transcriber.local = make_local_stt(s, s.settings.settings.stt_model)
        if {"tts_voice", "tts_engine", "tts_muted"} & wanted.keys():
            prewarm_voice()
        await hub.broadcast(await voice_payload(s))

    _STT_MODEL_HINT = re.compile(r"(?i)whisper|stt|transcri|speech|asr|audio|voice")
    _TTS_MODEL_HINT = re.compile(r"(?i)tts|speech|voice|kokoro|audio|playai")

    async def on_voice_api_models(client: Client, msg: dict) -> None:
        """Daftar model dari provider terpilih, disaring ke yang tampak seperti model suara."""
        s = svc()
        pid = msg.get("provider_id")
        cfg = s.settings.get_provider(pid) if isinstance(pid, str) else None
        kind = "tts" if msg.get("kind") == "tts" else "stt"
        hint = _TTS_MODEL_HINT if kind == "tts" else _STT_MODEL_HINT
        result: dict = {"type": "voice_models", "kind": kind, "provider_id": pid, "models": [], "filtered": False, "message": None}
        if cfg is None or cfg.kind != "openai_compat":
            result["message"] = "Pilih provider dulu."
        else:
            try:
                key = s.secrets.get(provider_key_id(cfg.id))
            except SecretStoreError:
                key = None
            test = await s.router.test_provider(cfg, key)
            if not test.ok:
                result["message"] = test.message
            else:
                hits = [m for m in test.models if hint.search(m)]
                result["models"] = hits or test.models
                result["filtered"] = bool(hits)
                if not test.models:
                    result["message"] = "Provider tidak mengirim daftar model. Isi nama model dari dokumentasinya."
        await client.send(result)

    async def on_voice_prepare(client: Client, msg: dict) -> None:
        flow = svc().voice
        if flow is None:
            return

        async def prepare() -> None:
            try:
                await flow.transcriber.ensure_ready()
            except Exception:  # noqa: BLE001 - status galat sudah disiarkan lewat voice_payload
                pass

        task = asyncio.create_task(prepare())
        tasks.add(task)
        task.add_done_callback(tasks.discard)

    handlers = {
        "ptt_start": on_ptt_start,
        "ptt_stop": on_ptt_stop,
        "ptt_status": on_ptt_status,
        "voice_get": on_voice_get,
        "tts_mute": on_tts_mute,
        "voiceprint": on_voiceprint,
        "tts_test": on_tts_test,
        "tts_key": on_tts_key,
        "tts_voices": on_tts_voices,
        "voice_update": on_voice_update,
        "voice_prepare": on_voice_prepare,
        "voice_api_models": on_voice_api_models,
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
            if client.role == ROLE_NOTCH:
                prewarm_voice()  # audio sapaan disiapkan sebelum dibutuhkan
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
                if "s" in holder and holder["s"].voice is not None:
                    await holder["s"].voice.cancel()  # rekaman yang sedang berjalan dibuang
            if client.role == ROLE_SETTINGS and enroll["recording"] and "s" in holder and holder["s"].voice is not None:
                enroll["recording"] = False  # jendela ditutup saat merekam sampel
                holder["s"].voice.recorder.abort()  # langsung: mikrofon tetap mati walau tugas koneksi ini dibatalkan
                await set_state("idle")

    return app


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def watch_parent(pid: str | None, *, stop: Callable[[], None] | None = None) -> threading.Thread | None:
    """Matikan server begitu notch yang menyalakannya berhenti (termasuk kalau notch crash)."""
    if not pid or not pid.isdigit():
        return None

    def end() -> None:
        config.clear_session()
        os._exit(0)

    def wait() -> None:
        try:
            psutil.Process(int(pid)).wait()
        except psutil.NoSuchProcess:
            pass
        (stop or end)()

    thread = threading.Thread(target=wait, daemon=True)
    thread.start()
    return thread


def run() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    watch_parent(os.environ.get("XENA_PARENT_PID"))
    token = os.environ.get("XENA_TOKEN") or secrets.token_urlsafe(32)
    port = int(os.environ.get("XENA_PORT", "0")) or _free_port()
    config.write_session(port, token)
    try:
        uvicorn.run(create_app(token), host="127.0.0.1", port=port, log_level="warning", access_log=False)
    finally:
        config.clear_session()


if __name__ == "__main__":
    run()
