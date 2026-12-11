import json
from dataclasses import replace

import pytest

from app.actions.catalog import CATALOG
from app.actions.permissions import TAINT_NOTE, PermissionEngine, PermissionStore

pytestmark = pytest.mark.anyio


class FakeBroker:
    """Pengganti ApprovalBroker: jawaban diambil dari antrean, permintaan dicatat."""

    def __init__(self, *decisions):
        self.decisions = list(decisions)
        self.asked: list[dict] = []

    async def ask(self, **kwargs) -> str:
        self.asked.append(kwargs)
        return self.decisions.pop(0)


@pytest.fixture
def store(tmp_path):
    return PermissionStore(tmp_path / "permissions.json")


# ── PermissionStore ─────────────────────────────────────────
def test_store_menyimpan_dan_memuat_ulang(tmp_path):
    path = tmp_path / "permissions.json"
    first = PermissionStore(path)
    first.allow("volume.set")
    first.allow("media.next")
    assert json.loads(path.read_text(encoding="utf-8")) == {
        "version": 1, "always_allow": ["media.next", "volume.set"],
    }
    second = PermissionStore(path)
    assert second.is_always("volume.set") and second.ids() == {"volume.set", "media.next"}


def test_store_cabut_dan_hapus_semua(store):
    store.allow("volume.set")
    assert store.revoke("volume.set") is True
    assert store.revoke("volume.set") is False
    store.allow("a")
    store.allow("b")
    store.clear()
    assert store.ids() == set()


def test_store_file_rusak_dicadangkan(tmp_path):
    path = tmp_path / "permissions.json"
    path.write_text("{bukan json", encoding="utf-8")
    store = PermissionStore(path)
    assert store.ids() == set()
    assert path.with_suffix(".json.bak").exists()


@pytest.mark.parametrize("content", ["[]", '{"always_allow": "volume.set"}', '{"always_allow": [1, null, "ok"]}', "{}"])
def test_store_isi_aneh_tidak_membuat_crash(tmp_path, content):
    path = tmp_path / "permissions.json"
    path.write_text(content, encoding="utf-8")
    assert PermissionStore(path).ids() <= {"ok"}


def test_store_tanpa_file_kosong(tmp_path):
    assert PermissionStore(tmp_path / "belum-ada.json").ids() == set()


# ── PermissionEngine ────────────────────────────────────────
async def test_tier1_otomatis_tanpa_bertanya(store):
    broker = FakeBroker()
    engine = PermissionEngine(store, broker)
    auth = await engine.authorize(CATALOG["system.status"], {})
    assert auth.allowed and auth.how == "auto" and broker.asked == []


async def test_tier2_bertanya_dengan_judul_dan_pratinjau(store):
    broker = FakeBroker("once")
    engine = PermissionEngine(store, broker)
    auth = await engine.authorize(CATALOG["volume.set"], {"level": 30})
    assert auth.allowed and auth.how == "once"
    asked = broker.asked[0]
    assert asked["tier"] == 2 and asked["title"] == "Atur volume laptop ke 30%"
    assert asked["preview"] == "volume.set(level=30)"
    assert not store.is_always("volume.set")  # sekali saja, tidak masuk daftar


async def test_selalu_izinkan_disimpan_dan_dipakai_berikutnya(store):
    broker = FakeBroker("always")
    engine = PermissionEngine(store, broker)
    first = await engine.authorize(CATALOG["volume.set"], {"level": 30})
    assert first.allowed and first.how == "always" and store.is_always("volume.set")
    second = await engine.authorize(CATALOG["volume.set"], {"level": 80})
    assert second.allowed and second.how == "always"
    assert len(broker.asked) == 1  # kedua kalinya tidak ditanya


async def test_izin_selalu_hanya_berlaku_untuk_aksi_itu(store):
    broker = FakeBroker("always", "deny")
    engine = PermissionEngine(store, broker)
    await engine.authorize(CATALOG["volume.set"], {"level": 30})
    other = await engine.authorize(CATALOG["brightness.set"], {"level": 30})
    assert not other.allowed and len(broker.asked) == 2


@pytest.mark.parametrize("decision", ["deny", "timeout", "unavailable"])
async def test_ditolak_atau_tidak_terjawab(store, decision):
    engine = PermissionEngine(store, FakeBroker(decision))
    auth = await engine.authorize(CATALOG["dnd.set"], {"enabled": True})
    assert not auth.allowed and auth.how == decision


async def test_data_dari_luar_mengabaikan_selalu_izinkan(store):
    store.allow("volume.set")
    broker = FakeBroker("once")
    engine = PermissionEngine(store, broker)
    auth = await engine.authorize(CATALOG["volume.set"], {"level": 100}, tainted=True)
    assert auth.allowed and auth.how == "once"
    assert broker.asked and TAINT_NOTE in broker.asked[0]["preview"]
    assert store.is_always("volume.set")  # daftar tidak diubah


async def test_data_dari_luar_tidak_memengaruhi_tier1(store):
    broker = FakeBroker()
    engine = PermissionEngine(store, broker)
    auth = await engine.authorize(CATALOG["time.now"], {}, tainted=True)
    assert auth.allowed and broker.asked == []


TIER3 = replace(CATALOG["volume.set"], id="terminal.run", tier=3)


async def test_tier3_selalu_bertanya_walau_ada_di_daftar(store):
    store.allow("terminal.run")  # misalnya file diubah manual
    broker = FakeBroker("once", "once")
    engine = PermissionEngine(store, broker)
    for _ in range(2):
        auth = await engine.authorize(TIER3, {"level": 1})
        assert auth.allowed and auth.how == "once"
    assert len(broker.asked) == 2 and broker.asked[0]["tier"] == 3


async def test_tier3_selalu_izinkan_dianggap_sekali(store):
    broker = FakeBroker("always")
    engine = PermissionEngine(store, broker)
    auth = await engine.authorize(TIER3, {"level": 1})
    assert auth.allowed and auth.how == "once"
    assert not store.is_always("terminal.run")


async def test_tier3_meneruskan_folder_dan_peringatan(store):
    broker = FakeBroker("deny")
    engine = PermissionEngine(store, broker)
    await engine.authorize(TIER3, {"level": 1}, cwd="D:\\Widget", danger="Hapus file.")
    assert broker.asked[0]["cwd"] == "D:\\Widget" and broker.asked[0]["danger"] == "Hapus file."


def test_set_always_hanya_untuk_tier2(store):
    engine = PermissionEngine(store, FakeBroker())
    assert engine.set_always("volume.set", True) is True and store.is_always("volume.set")
    assert engine.set_always("volume.set", False) is True and not store.is_always("volume.set")
    assert engine.set_always("system.status", True) is False  # Tier 1 tidak perlu
    assert engine.set_always("tidak.ada", True) is False
    assert store.ids() == set()


def test_payload_untuk_tab_izin(store):
    engine = PermissionEngine(store, FakeBroker())
    engine.set_always("media.next", True)
    payload = engine.payload()
    assert payload["type"] == "permissions"
    by_id = {a["id"]: a for a in payload["actions"]}
    assert set(by_id) == set(CATALOG)
    assert by_id["media.next"]["always"] is True and by_id["media.next"]["tier"] == 2
    assert by_id["volume.set"]["always"] is False
    assert by_id["system.status"]["tier"] == 1 and by_id["system.status"]["always"] is False
    assert by_id["volume.set"]["title"][0].isupper()


def test_payload_mengabaikan_id_tier1_di_file(tmp_path):
    path = tmp_path / "permissions.json"
    path.write_text(json.dumps({"always_allow": ["system.status", "volume.set"]}), encoding="utf-8")
    engine = PermissionEngine(PermissionStore(path), FakeBroker())
    by_id = {a["id"]: a for a in engine.payload()["actions"]}
    assert by_id["system.status"]["always"] is False and by_id["volume.set"]["always"] is True
