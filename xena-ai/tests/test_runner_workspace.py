"""Aksi proyek/file/terminal lewat ActionRunner: izin Tier 1/2/3, preview di Kartu Izin, dan penolakan."""
from datetime import datetime

import pytest

from app.actions.catalog import CATALOG
from app.actions.local import LocalActions
from app.actions.permissions import TAINT_NOTE, PermissionEngine, PermissionStore
from app.actions.projects import ProjectStore
from app.actions.runner import ActionCall, ActionRunner
from app.actions.workspace import CommandResult, Workspace
from tests.test_runner import FakeBridge, FakeBroker

pytestmark = pytest.mark.anyio
NOW = datetime(2026, 12, 11, 10, 0)


class Env:
    def __init__(self, tmp_path, *decisions, workspace=True):
        self.root = tmp_path / "Widget"
        self.root.mkdir()
        (self.root / "README.md").write_bytes(b"# Widget\nhalo\n")
        projects = ProjectStore(tmp_path / "projects.json")
        projects.add(str(self.root))
        self.launched: list[list[str]] = []
        self.commands: list[tuple] = []
        self.changed = 0
        self.projects = projects
        self.ws = Workspace(
            projects,
            launch=self.launched.append,
            find_exe=lambda app: f"C:/fake/{app}.exe",
            run_command=self._run,
            open_url=lambda url: True,
            on_projects_changed=self._changed,
        )
        self.store = PermissionStore(tmp_path / "permissions.json")
        self.broker = FakeBroker(*decisions)
        self.bridge = FakeBridge()
        self.runner = ActionRunner(
            PermissionEngine(self.store, self.broker), self.bridge, LocalActions(now=lambda: NOW),
            self.ws if workspace else None, now=lambda: NOW,
        )

    async def _changed(self):
        self.changed += 1

    def _run(self, command, cwd, timeout, env):
        self.commands.append((command, cwd, timeout))
        return CommandResult(0, "selesai", False, False)

    async def run(self, action_id, **args):
        return await self.runner.run(ActionCall(action_id, args))

    async def add(self, path, said, tainted=False):
        return await self.runner.run(ActionCall("project.add", {"path": path}), tainted=tainted, said=said)


@pytest.fixture
def env(tmp_path):
    return Env(tmp_path)


async def test_tier1_baca_file_otomatis_tanpa_kartu_dan_ditandai_dari_luar(tmp_path):
    e = Env(tmp_path)
    out = await e.run("fs.read", project="Widget", path="README.md")
    assert out.ok and "# Widget" in out.text and out.untrusted is True
    assert e.broker.asked == []


async def test_tier1_daftar_proyek_otomatis(env):
    out = await env.run("project.list")
    assert out.ok and out.text == "Proyek terdaftar: Widget." and not out.untrusted
    assert env.broker.asked == []


async def test_proyek_tidak_dikenal_tidak_memunculkan_kartu(env):
    out = await env.run("fs.list", project="Lain")
    assert out.status == "invalid" and "tidak terdaftar" in out.text and "Widget" in out.text
    assert env.broker.asked == []


async def test_tier2_buka_proyek_minta_izin_lalu_jalan(tmp_path):
    e = Env(tmp_path, "once")
    out = await e.run("project.open", project="widget")
    assert out.ok and out.text == "Proyek Widget dibuka di Antigravity."
    ask = e.broker.asked[0]
    assert ask["tier"] == 2 and ask["title"] == "Buka proyek widget di Antigravity"
    assert "Antigravity" in ask["preview"] and str(e.root.resolve()) in ask["preview"]
    assert e.launched == [["C:/fake/antigravity.exe", str(e.root.resolve())]]


async def test_tier2_ditolak_tidak_membuka_apa_apa(tmp_path):
    e = Env(tmp_path, "deny")
    out = await e.run("project.open", project="Widget")
    assert out.status == "denied" and e.launched == []


async def test_tier2_selalu_izinkan_berlaku_tetapi_tidak_setelah_membaca_teks_luar(tmp_path):
    e = Env(tmp_path, "always", "once")
    assert (await e.run("project.open", project="Widget")).ok
    assert e.store.is_always("project.open")
    assert (await e.run("project.open", project="Widget")).ok and len(e.broker.asked) == 1  # tanpa kartu
    tainted = await e.runner.run(ActionCall("project.open", {"project": "Widget"}), tainted=True)
    assert tainted.ok and len(e.broker.asked) == 2 and TAINT_NOTE in e.broker.asked[1]["preview"]


async def test_terminal_tier3_kartu_berisi_perintah_folder_dan_peringatan(tmp_path):
    e = Env(tmp_path, "once")
    out = await e.run("terminal.run", project="Widget", command="git reset --hard HEAD~1")
    assert out.ok and out.text.startswith("Perintah selesai dengan kode 0.") and "selesai" in out.text
    ask = e.broker.asked[0]
    assert ask["tier"] == 3 and ask["title"] == "Jalankan perintah terminal di Widget"
    assert ask["preview"].startswith("git reset --hard HEAD~1") and ask["cwd"] == str(e.root.resolve())
    assert "git" in ask["danger"]
    assert e.commands == [("git reset --hard HEAD~1", str(e.root.resolve()), 30)]
    assert out.untrusted is True  # keluaran terminal dianggap teks dari luar


async def test_terminal_ditolak_tidak_dijalankan(tmp_path):
    e = Env(tmp_path, "deny")
    out = await e.run("terminal.run", project="Widget", command="npm test")
    assert out.status == "denied" and e.commands == []


async def test_terminal_tier3_selalu_ditanya_walau_dipaksa_masuk_daftar(tmp_path):
    e = Env(tmp_path, "once", "once")
    e.store.allow("terminal.run")  # misalnya file permissions.json diedit tangan
    await e.run("terminal.run", project="Widget", command="dir")
    await e.run("terminal.run", project="Widget", command="dir")
    assert len(e.broker.asked) == 2 and len(e.commands) == 2


async def test_terminal_selalu_izinkan_tidak_tersimpan_untuk_tier3(tmp_path):
    e = Env(tmp_path, "always")
    out = await e.run("terminal.run", project="Widget", command="dir")
    assert out.ok and not e.store.is_always("terminal.run")


async def test_terminal_perintah_ekstrem_diblokir_tanpa_kartu(env):
    out = await env.run("terminal.run", project="Widget", command="Remove-Item -Recurse -Force C:\\")
    assert out.status == "invalid" and "diblokir" in out.text
    assert env.broker.asked == [] and env.commands == []


async def test_terminal_dihentikan_karena_timeout_dilaporkan(tmp_path):
    e = Env(tmp_path, "once")
    e.ws._run_command = lambda *a: CommandResult(None, "setengah jalan", False, True)
    out = await e.run("terminal.run", project="Widget", command="npm run dev", timeout=10)
    assert out.ok and "dihentikan karena lebih dari 10 detik" in out.text and "setengah jalan" in out.text


async def test_tulis_file_hanya_setelah_izin(tmp_path):
    e = Env(tmp_path, "deny", "once")
    denied = await e.run("fs.write", project="Widget", path="baru.txt", content="isi")
    assert denied.status == "denied" and not (e.root / "baru.txt").exists()
    done = await e.run("fs.write", project="Widget", path="baru.txt", content="isi")
    assert done.ok and done.text == "File baru.txt dibuat (3 byte)." and (e.root / "baru.txt").read_bytes() == b"isi"
    ask = e.broker.asked[1]
    assert ask["tier"] == 3 and "baru.txt" in ask["preview"] and "isi" in ask["preview"] and ask["cwd"] == str(e.root.resolve())


async def test_timpa_file_menampilkan_peringatan(tmp_path):
    e = Env(tmp_path, "once")
    await e.run("fs.write", project="Widget", path="README.md", content="x")
    assert "ditimpa" in e.broker.asked[0]["danger"]


async def test_ubah_dan_hapus_file(tmp_path):
    e = Env(tmp_path, "once", "once")
    edit = await e.run("fs.edit", project="Widget", path="README.md", find="halo", replace="hai")
    assert edit.ok and (e.root / "README.md").read_bytes() == b"# Widget\nhai\n"
    delete = await e.run("fs.delete", project="Widget", path="README.md")
    assert delete.ok and delete.text == "File README.md dihapus." and not (e.root / "README.md").exists()
    assert "permanen" in e.broker.asked[1]["danger"]


async def test_gagal_saat_jalan_setelah_izin_dilaporkan(tmp_path):
    e = Env(tmp_path, "once")

    async def boom(*a, **k):
        raise OSError("disk penuh C:\\rahasia")

    e.ws.run = boom
    out = await e.run("fs.write", project="Widget", path="a.txt", content="x")
    assert out.status == "failed" and "rahasia" not in out.text  # detail internal tidak bocor


async def test_error_prepare_tak_terduga_tidak_bocor(tmp_path):
    e = Env(tmp_path)

    async def boom(*a, **k):
        raise RuntimeError("jalur internal D:\\x")

    e.ws.prepare = boom
    out = await e.run("fs.list", project="Widget")
    assert out.status == "failed" and "internal" not in out.text


async def test_tanpa_workspace_aksi_proyek_gagal_dengan_pesan_jelas(tmp_path):
    e = Env(tmp_path, workspace=False)
    out = await e.run("fs.list", project="Widget")
    assert out.status == "failed" and "belum aktif" in out.text and e.broker.asked == []


async def test_argumen_teks_beberapa_baris_dipertahankan_persis(tmp_path):
    e = Env(tmp_path, "once")
    code = "def a():\n\treturn 1\n\n\n# akhir"
    await e.run("fs.write", project="Widget", path="a.py", content=code)
    assert (e.root / "a.py").read_bytes() == code.encode()


async def test_semua_aksi_workspace_punya_tier_yang_benar():
    tiers = {s.id: s.tier for s in CATALOG.values() if s.where == "workspace"}
    assert tiers == {
        "project.list": 1, "fs.list": 1, "fs.find": 1, "fs.read": 1,
        "project.open": 2, "app.open": 2, "url.open": 2,
        "terminal.run": 3, "fs.write": 3, "fs.edit": 3, "fs.delete": 3, "project.add": 3,
    }


# ── Daftarkan proyek lewat percakapan ───────────────────────
def mobil(tmp_path):
    path = tmp_path / "kode" / "mobil"
    path.mkdir(parents=True)
    return str(path)


async def test_project_add_kartu_tier3_menampilkan_alamat_lengkap_lalu_terdaftar(tmp_path):
    e = Env(tmp_path, "once")
    path = mobil(tmp_path)
    out = await e.add(path, said=f"tolong buka proyek {path} di antigravity")
    assert out.ok and 'sebagai proyek "mobil"' in out.text
    ask = e.broker.asked[0]
    assert ask["tier"] == 3 and ask["title"] == "Daftarkan folder proyek baru"
    assert path in ask["preview"] and "Nama proyek: mobil" in ask["preview"] and ask["cwd"] == path
    assert "membaca file" in ask["danger"]
    assert [p.name for p in e.projects.list()] == ["Widget", "mobil"] and e.changed == 1  # jendela Pengaturan diberi tahu


async def test_project_add_lalu_proyek_langsung_bisa_dipakai(tmp_path):
    e = Env(tmp_path, "once", "once")
    path = mobil(tmp_path)
    await e.add(path, said=f"buka {path}")
    out = await e.run("project.open", project="mobil")
    assert out.ok and e.launched[0][1] == str(tmp_path.joinpath("kode", "mobil").resolve())


@pytest.mark.parametrize("variant", [lambda p: p.replace("\\", "/"), lambda p: p.upper(), lambda p: f'"{p}"', lambda p: p + "\\"])
async def test_project_add_penulisan_alamat_pengguna_dikenali(tmp_path, variant):
    e = Env(tmp_path, "once")
    path = mobil(tmp_path)
    out = await e.add(path, said=f"buka proyek {variant(path)} ya")
    assert out.ok, out.text


async def test_project_add_ditolak_bila_alamat_tidak_ditulis_pengguna(tmp_path):
    e = Env(tmp_path, "once")
    path = mobil(tmp_path)
    out = await e.add(path, said="buka proyek mobil")  # hanya nama: model mengarang alamatnya
    assert out.status == "denied" and "tidak kamu tulis sendiri" in out.text
    assert e.broker.asked == [] and len(e.projects.list()) == 1


async def test_project_add_ditolak_total_setelah_membaca_data_luar(tmp_path):
    e = Env(tmp_path, "once")
    path = mobil(tmp_path)
    out = await e.add(path, said=f"buka {path}", tainted=True)  # biarpun alamatnya memang ditulis pengguna
    assert out.status == "denied" and "setelah membaca data dari luar" in out.text
    assert e.broker.asked == [] and len(e.projects.list()) == 1


async def test_project_add_ditolak_pengguna_tidak_mendaftarkan(tmp_path):
    e = Env(tmp_path, "deny")
    path = mobil(tmp_path)
    out = await e.add(path, said=path)
    assert out.status == "denied" and len(e.projects.list()) == 1 and e.changed == 0


async def test_project_add_tidak_bisa_selalu_izinkan(tmp_path):
    e = Env(tmp_path, "always")
    path = mobil(tmp_path)
    assert (await e.add(path, said=path)).ok
    assert not e.store.is_always("project.add")


@pytest.mark.parametrize("target", ["{tmp}\\tidak-ada", "relatif\\folder", "C:\\", "C:\\Windows", "C:\\Windows\\System32", "C:\\Program Files", "C:\\Users"])
async def test_project_add_folder_tidak_layak_ditolak_tanpa_kartu(tmp_path, target):
    e = Env(tmp_path, "once")
    path = target.format(tmp=tmp_path)
    out = await e.add(path, said=path)
    assert out.status == "invalid" and e.broker.asked == [] and len(e.projects.list()) == 1


async def test_project_add_folder_akun_windows_ditolak(tmp_path):
    from pathlib import Path

    e = Env(tmp_path, "once")
    for blocked in (Path.home(), Path.home() / "AppData"):
        out = await e.add(str(blocked), said=str(blocked))
        assert out.status == "invalid" and "terlalu luas" in out.text, blocked
    assert e.broker.asked == []


async def test_project_add_duplikat_atau_nama_kembar_ditolak(tmp_path):
    e = Env(tmp_path, "once")
    out = await e.add(str(e.root), said=str(e.root))
    assert out.status == "invalid" and "sudah terdaftar" in out.text
    kembar = tmp_path / "lain" / "widget"
    kembar.mkdir(parents=True)
    out = await e.add(str(kembar), said=str(kembar))
    assert out.status == "invalid" and "Nama folder tiap proyek harus berbeda" in out.text
    assert e.broker.asked == []
