import asyncio

import pytest

from app.actions.approvals import ApprovalBroker
from app.actions.bridge import IslandBridge

pytestmark = pytest.mark.anyio


class Notch:
    """Notch palsu: mencatat pesan dan bisa dimatikan."""

    def __init__(self, connected=True):
        self.connected = connected
        self.sent: list[dict] = []

    async def send(self, payload: dict) -> bool:
        if not self.connected:
            return False
        self.sent.append(payload)
        return True

    def last(self, kind: str) -> dict:
        return [m for m in self.sent if m["type"] == kind][-1]


async def settle():
    await asyncio.sleep(0)
    await asyncio.sleep(0)


# ── ApprovalBroker ──────────────────────────────────────────
async def test_kartu_izin_dikirim_lalu_diputuskan_pengguna():
    notch = Notch()
    broker = ApprovalBroker(notch.send, timeout=2)
    task = asyncio.create_task(broker.ask(tier=2, title="Atur volume ke 30%", preview="volume.set(level=30)"))
    await settle()
    request = notch.last("approval_request")
    assert request["tier"] == 2 and request["title"] == "Atur volume ke 30%"
    assert request["preview"] == "volume.set(level=30)" and "cwd" not in request
    assert broker.pending == 1
    assert broker.resolve(request["id"], "once") is True
    assert await task == "once"
    assert broker.pending == 0


async def test_tier3_membawa_cwd_dan_peringatan():
    notch = Notch()
    broker = ApprovalBroker(notch.send, timeout=2)
    task = asyncio.create_task(
        broker.ask(tier=3, title="Jalankan perintah", preview="pnpm install", cwd="D:\\Widget", danger="Mengubah file.")
    )
    await settle()
    request = notch.last("approval_request")
    assert request["tier"] == 3 and request["cwd"] == "D:\\Widget" and request["danger"] == "Mengubah file."
    broker.resolve(request["id"], "deny")
    assert await task == "deny"


async def test_id_izin_acak_dan_unik():
    notch = Notch()
    broker = ApprovalBroker(notch.send, timeout=0.05)
    await broker.ask(tier=2, title="a", preview="a")
    await broker.ask(tier=2, title="b", preview="b")
    ids = [m["id"] for m in notch.sent if m["type"] == "approval_request"]
    assert len(ids) == 2 and ids[0] != ids[1] and all(len(i) >= 12 for i in ids)


async def test_izin_tidak_dijawab_kedaluwarsa_dan_kartu_dibatalkan():
    notch = Notch()
    broker = ApprovalBroker(notch.send, timeout=0.05)
    assert await broker.ask(tier=2, title="a", preview="a") == "timeout"
    request = notch.last("approval_request")
    assert notch.last("approval_cancel")["id"] == request["id"]
    assert broker.resolve(request["id"], "once") is False  # terlambat: diabaikan


async def test_tanpa_notch_langsung_tidak_tersedia():
    notch = Notch(connected=False)
    broker = ApprovalBroker(notch.send, timeout=2)
    assert await broker.ask(tier=2, title="a", preview="a") == "unavailable"
    assert broker.pending == 0


async def test_resolve_id_asing_atau_dua_kali_diabaikan():
    notch = Notch()
    broker = ApprovalBroker(notch.send, timeout=2)
    task = asyncio.create_task(broker.ask(tier=2, title="a", preview="a"))
    await settle()
    request_id = notch.last("approval_request")["id"]
    assert broker.resolve("tebak-tebakan", "once") is False
    assert broker.resolve(None, "once") is False
    assert broker.resolve(request_id, "once") is True
    assert broker.resolve(request_id, "deny") is False
    assert await task == "once"


@pytest.mark.parametrize("decision", ["selalu", "", None, 5, "ONCE"])
async def test_keputusan_tidak_dikenal_dianggap_tolak(decision):
    notch = Notch()
    broker = ApprovalBroker(notch.send, timeout=2)
    task = asyncio.create_task(broker.ask(tier=2, title="a", preview="a"))
    await settle()
    broker.resolve(notch.last("approval_request")["id"], decision)
    assert await task == "deny"


async def test_notch_terputus_membatalkan_semua_yang_menunggu():
    notch = Notch()
    broker = ApprovalBroker(notch.send, timeout=5)
    task = asyncio.create_task(broker.ask(tier=2, title="a", preview="a"))
    await settle()
    broker.cancel_all()
    assert await task == "unavailable"


async def test_satu_kartu_pada_satu_waktu():
    notch = Notch()
    broker = ApprovalBroker(notch.send, timeout=2)
    first = asyncio.create_task(broker.ask(tier=2, title="pertama", preview="a"))
    second = asyncio.create_task(broker.ask(tier=2, title="kedua", preview="b"))
    await settle()
    requests = [m for m in notch.sent if m["type"] == "approval_request"]
    assert [r["title"] for r in requests] == ["pertama"]  # yang kedua menunggu giliran
    broker.resolve(requests[0]["id"], "once")
    assert await first == "once"
    await settle()
    requests = [m for m in notch.sent if m["type"] == "approval_request"]
    assert [r["title"] for r in requests] == ["pertama", "kedua"]
    broker.resolve(requests[1]["id"], "deny")
    assert await second == "deny"


async def test_status_menunggu_diberitahukan():
    notch = Notch()
    events = []

    async def on_waiting(waiting: bool):
        events.append(waiting)

    broker = ApprovalBroker(notch.send, timeout=2, on_waiting=on_waiting)
    task = asyncio.create_task(broker.ask(tier=2, title="a", preview="a"))
    await settle()
    assert events == [True]
    broker.resolve(notch.last("approval_request")["id"], "once")
    await task
    assert events == [True, False]

    off = ApprovalBroker(Notch(connected=False).send, timeout=2, on_waiting=on_waiting)
    await off.ask(tier=2, title="a", preview="a")
    assert events == [True, False]  # tidak ada notch: tidak pernah menunggu


# ── IslandBridge ────────────────────────────────────────────
async def test_bridge_mengirim_aksi_dan_menerima_hasil():
    notch = Notch()
    bridge = IslandBridge(notch.send, timeout=2)
    task = asyncio.create_task(bridge.call("volume.set", {"level": 30}))
    await settle()
    request = notch.last("action_request")
    assert request["action"] == "volume.set" and request["args"] == {"level": 30}
    assert bridge.resolve(request["id"], True, {"volume": 30}, None) is True
    result = await task
    assert result.ok and result.data == {"volume": 30} and result.error is None
    assert bridge.pending == 0


async def test_bridge_meneruskan_error_dari_notch():
    notch = Notch()
    bridge = IslandBridge(notch.send, timeout=2)
    task = asyncio.create_task(bridge.call("media.next", {}))
    await settle()
    bridge.resolve(notch.last("action_request")["id"], False, None, "x" * 500)
    result = await task
    assert not result.ok and result.error == "x" * 200


@pytest.mark.parametrize("error", [None, "", "   ", 5])
async def test_bridge_error_kosong_diberi_pesan_bawaan(error):
    notch = Notch()
    bridge = IslandBridge(notch.send, timeout=2)
    task = asyncio.create_task(bridge.call("media.next", {}))
    await settle()
    bridge.resolve(notch.last("action_request")["id"], False, None, error)
    assert (await task).error == "Aksi gagal dijalankan."


async def test_bridge_hanya_ok_true_dianggap_berhasil():
    notch = Notch()
    bridge = IslandBridge(notch.send, timeout=2)
    task = asyncio.create_task(bridge.call("media.next", {}))
    await settle()
    bridge.resolve(notch.last("action_request")["id"], "true", {"a": 1}, None)
    assert not (await task).ok


async def test_bridge_data_bukan_objek_diganti_kosong():
    notch = Notch()
    bridge = IslandBridge(notch.send, timeout=2)
    task = asyncio.create_task(bridge.call("media.next", {}))
    await settle()
    bridge.resolve(notch.last("action_request")["id"], True, ["bukan", "objek"], None)
    result = await task
    assert result.ok and result.data == {}


async def test_bridge_timeout():
    notch = Notch()
    bridge = IslandBridge(notch.send, timeout=0.05)
    result = await bridge.call("media.next", {})
    assert not result.ok and "tidak merespons" in result.error
    assert bridge.pending == 0


async def test_bridge_tanpa_notch():
    bridge = IslandBridge(Notch(connected=False).send, timeout=2)
    result = await bridge.call("media.next", {})
    assert not result.ok and "tidak terhubung" in result.error


async def test_bridge_id_asing_diabaikan():
    bridge = IslandBridge(Notch().send, timeout=2)
    assert bridge.resolve("asing", True, {}, None) is False
    assert bridge.resolve(None, True, {}, None) is False


async def test_bridge_gagal_semua_saat_notch_putus():
    notch = Notch()
    bridge = IslandBridge(notch.send, timeout=5)
    task = asyncio.create_task(bridge.call("media.next", {}))
    await settle()
    bridge.fail_all()
    result = await task
    assert not result.ok and "terputus" in result.error
