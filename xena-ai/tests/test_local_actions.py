from datetime import datetime
from types import SimpleNamespace

import pytest

from app.actions.local import GIB, LocalActions

pytestmark = pytest.mark.anyio


def make(battery=None, now=datetime(2026, 12, 11, 13, 45)):
    return LocalActions(
        now=lambda: now,
        cpu=lambda: 12.5,
        memory=lambda: SimpleNamespace(percent=63.0, used=10 * GIB, total=16 * GIB),
        battery=battery or (lambda: None),
    )


async def test_waktu_sekarang():
    assert await make().run("time.now", {}) == {"text": "Jumat, 11 Desember 2026 pukul 13:45"}


async def test_status_laptop_dengan_baterai():
    battery = lambda: SimpleNamespace(percent=82, power_plugged=True)  # noqa: E731
    data = await make(battery).run("system.status", {})
    assert data == {
        "cpu_percent": 12.5,
        "ram_percent": 63.0,
        "ram_used_gb": 10.0,
        "ram_total_gb": 16.0,
        "battery_percent": 82.0,
        "charging": True,
    }


async def test_status_pc_desktop_tanpa_baterai():
    data = await make().run("system.status", {})
    assert data["battery_percent"] is None and data["charging"] is None


async def test_sensor_baterai_rusak_tidak_membuat_gagal():
    def broken():
        raise RuntimeError("sensor tidak ada")

    data = await make(broken).run("system.status", {})
    assert data["battery_percent"] is None and data["cpu_percent"] == 12.5


async def test_status_baterai_tanpa_info_charging():
    battery = lambda: SimpleNamespace(percent=50, power_plugged=None)  # noqa: E731
    assert (await make(battery).run("system.status", {}))["charging"] is False


async def test_aksi_tak_dikenal():
    with pytest.raises(KeyError):
        await make().run("volume.set", {})


async def test_status_nyata_psutil_mengembalikan_angka_masuk_akal():
    data = await LocalActions().run("system.status", {})
    assert 0 <= data["cpu_percent"] <= 100 and 0 < data["ram_percent"] <= 100 and data["ram_total_gb"] > 0
