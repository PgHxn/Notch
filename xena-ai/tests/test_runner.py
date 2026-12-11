from dataclasses import replace
from datetime import datetime

import pytest

from app.actions.bridge import BridgeResult
from app.actions.catalog import CATALOG
from app.actions.local import LocalActions
from app.actions.permissions import PermissionEngine, PermissionStore
from app.actions.runner import ActionCall, ActionRunner

pytestmark = pytest.mark.anyio

NOW = datetime(2026, 12, 11, 10, 0)


class FakeBroker:
    def __init__(self, *decisions):
        self.decisions = list(decisions)
        self.asked: list[dict] = []

    async def ask(self, **kwargs) -> str:
        self.asked.append(kwargs)
        return self.decisions.pop(0)


class FakeBridge:
    def __init__(self, result=None):
        self.result = result or BridgeResult(True, {"volume": 30, "muted": False})
        self.calls: list[tuple[str, dict]] = []

    async def call(self, action, args):
        self.calls.append((action, args))
        return self.result


class FakeLocal(LocalActions):
    def __init__(self):
        super().__init__(now=lambda: NOW)


def make(*decisions, bridge=None, tmp_path=None):
    store = PermissionStore(tmp_path / "permissions.json")
    broker = FakeBroker(*decisions)
    bridge = bridge or FakeBridge()
    runner = ActionRunner(PermissionEngine(store, broker), bridge, FakeLocal(), now=lambda: NOW)
    return runner, broker, bridge, store


async def test_aksi_tidak_dikenal(tmp_path):
    runner, broker, bridge, _ = make(tmp_path=tmp_path)
    out = await runner.run(ActionCall("rm.rf", {}))
    assert out.status == "invalid" and "tidak ada dalam daftar" in out.text
    assert broker.asked == [] and bridge.calls == []


async def test_argumen_tidak_valid_tidak_sampai_ke_izin(tmp_path):
    runner, broker, bridge, _ = make(tmp_path=tmp_path)
    out = await runner.run(ActionCall("volume.set", {"level": "banyak"}))
    assert out.status == "invalid" and out.text.startswith("Argumen tidak valid:")
    assert broker.asked == [] and bridge.calls == []


async def test_tier1_lokal_langsung_jalan(tmp_path):
    runner, broker, bridge, _ = make(tmp_path=tmp_path)
    out = await runner.run(ActionCall("time.now"))
    assert out.ok and out.text == "Sekarang Jumat, 11 Desember 2026 pukul 10:00."
    assert broker.asked == [] and bridge.calls == []


async def test_tier1_notch_langsung_jalan(tmp_path):
    bridge = FakeBridge(BridgeResult(True, {"volume": 40, "muted": False, "brightness": 70, "night_light": False, "dnd": False}))
    runner, broker, _, _ = make(bridge=bridge, tmp_path=tmp_path)
    out = await runner.run(ActionCall("controls.get"))
    assert out.ok and "Volume 40%" in out.text
    assert bridge.calls == [("controls.get", {})] and broker.asked == []


async def test_tier2_diizinkan_sekali_lalu_dijalankan_di_notch(tmp_path):
    runner, broker, bridge, store = make("once", tmp_path=tmp_path)
    out = await runner.run(ActionCall("volume.set", {"level": "30%", "kebun": 1}))
    assert out.ok and out.text == "Volume laptop diatur ke 30%."
    assert bridge.calls == [("volume.set", {"level": 30})]  # argumen sudah bersih
    assert broker.asked[0]["title"] == "Atur volume laptop ke 30%"
    assert not store.is_always("volume.set")


async def test_tier2_ditolak_tidak_menyentuh_notch(tmp_path):
    runner, _, bridge, _ = make("deny", tmp_path=tmp_path)
    out = await runner.run(ActionCall("volume.set", {"level": 30}))
    assert out.status == "denied" and out.text == "Pengguna menolak aksi ini."
    assert bridge.calls == []


@pytest.mark.parametrize(
    "decision, text",
    [("timeout", "Izin tidak dijawab"), ("unavailable", "Notch tidak terhubung")],
)
async def test_izin_tidak_terjawab(tmp_path, decision, text):
    runner, _, bridge, _ = make(decision, tmp_path=tmp_path)
    out = await runner.run(ActionCall("dnd.set", {"enabled": True}))
    assert out.status == "denied" and text in out.text and bridge.calls == []


async def test_selalu_izinkan_membuat_aksi_berikutnya_langsung_jalan(tmp_path):
    runner, broker, bridge, _ = make("always", tmp_path=tmp_path)
    await runner.run(ActionCall("volume.set", {"level": 30}))
    out = await runner.run(ActionCall("volume.set", {"level": 50}))
    assert out.ok and len(broker.asked) == 1 and len(bridge.calls) == 2


async def test_tainted_tetap_bertanya_walau_sudah_selalu_izinkan(tmp_path):
    runner, broker, bridge, store = make("once", tmp_path=tmp_path)
    store.allow("volume.set")
    out = await runner.run(ActionCall("volume.set", {"level": 90}), tainted=True)
    assert out.ok and len(broker.asked) == 1 and len(bridge.calls) == 1


async def test_kegagalan_notch_dilaporkan(tmp_path):
    bridge = FakeBridge(BridgeResult(False, error="Notch tidak merespons."))
    runner, _, _, _ = make("once", bridge=bridge, tmp_path=tmp_path)
    out = await runner.run(ActionCall("media.next"))
    assert out.status == "failed" and out.text == "Gagal: Notch tidak merespons."


async def test_data_aneh_dari_notch_tidak_membuat_aksi_gagal(tmp_path):
    bridge = FakeBridge(BridgeResult(True, {"items": "bukan daftar"}))
    runner, _, _, _ = make(bridge=bridge, tmp_path=tmp_path)
    out = await runner.run(ActionCall("todo.list"))
    assert out.ok and out.text == "Daftar tugas kosong."


async def test_ringkasan_yang_error_diganti_teks_umum(tmp_path, monkeypatch):
    def boom(args, data):
        raise ValueError("bentuk data tak terduga")

    monkeypatch.setitem(CATALOG, "todo.list", replace(CATALOG["todo.list"], summarize=boom))
    runner, _, _, _ = make(tmp_path=tmp_path)
    out = await runner.run(ActionCall("todo.list"))
    assert out.ok and out.text == "Aksi selesai dijalankan."


async def test_aksi_lokal_yang_error(tmp_path):
    runner, _, _, _ = make(tmp_path=tmp_path)

    async def boom(action_id, args):
        raise RuntimeError("psutil rusak")

    runner._local.run = boom
    out = await runner.run(ActionCall("system.status"))
    assert out.status == "failed" and "Xena Core" in out.text


async def test_hasil_yang_memuat_teks_luar_ditandai(tmp_path):
    bridge = FakeBridge(BridgeResult(True, {"items": [{"text": "beli susu", "done": False}]}))
    runner, _, _, _ = make(bridge=bridge, tmp_path=tmp_path)
    todo = await runner.run(ActionCall("todo.list"))
    assert todo.untrusted and "beli susu" in todo.text
    clock = await runner.run(ActionCall("time.now"))
    assert not clock.untrusted


async def test_tambah_tugas_mengirim_tenggat_dalam_milidetik(tmp_path):
    bridge = FakeBridge(BridgeResult(True, {"due_ms": 1, "has_time": True}))
    runner, _, _, _ = make("once", bridge=bridge, tmp_path=tmp_path)
    out = await runner.run(ActionCall("todo.add", {"text": "bayar listrik", "due": "2026-12-12 09:30", "priority": "high"}))
    assert out.ok
    action, wire = bridge.calls[0]
    assert action == "todo.add"
    assert wire["text"] == "bayar listrik" and wire["priority"] == "high" and wire["has_time"] is True
    assert datetime.fromtimestamp(wire["due_ms"] / 1000) == datetime(2026, 12, 12, 9, 30)
    assert "due" not in wire


async def test_tenggat_lampau_ditolak_sebelum_bertanya(tmp_path):
    runner, broker, _, _ = make(tmp_path=tmp_path)
    out = await runner.run(ActionCall("todo.add", {"text": "a", "due": "2020-01-01"}))
    assert out.status == "invalid" and "sudah lewat" in out.text and broker.asked == []


def test_daftar_prompt_mengikuti_katalog(tmp_path):
    runner, *_ = make(tmp_path=tmp_path)
    assert len(runner.prompt_lines()) == len(CATALOG)
