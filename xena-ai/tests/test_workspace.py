"""Workspace: jalur aman, baca/tulis/ubah/hapus file, terminal, dan buka aplikasi."""
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from app.actions.catalog import CATALOG, ActionError, validate_args
from app.actions.projects import ProjectStore
from app.actions.workspace import (
    MAX_FIND,
    MAX_LIST,
    MAX_READ_BYTES,
    MAX_READ_CHARS,
    CommandResult,
    Workspace,
    run_powershell,
)
from datetime import datetime

pytestmark = pytest.mark.anyio
NOW = datetime(2026, 12, 11, 10, 0)


class Rig:
    def __init__(self, tmp_path):
        self.root = tmp_path / "Widget"
        self.root.mkdir()
        (self.root / "src").mkdir()
        (self.root / "src" / "App.tsx").write_bytes(b"export const a = 1;\n")
        (self.root / "README.md").write_bytes(b"# Widget\nhalo\n")
        self.store = ProjectStore(tmp_path / "projects.json")
        self.store.add(str(self.root))
        self.launched: list[list[str]] = []
        self.commands: list[tuple] = []
        self.urls: list[str] = []
        self.exe_missing: set[str] = set()
        self.command_result = CommandResult(0, "ok", False, False)
        self.url_result: object = True
        self.ws = Workspace(
            self.store,
            launch=self.launched.append,
            find_exe=lambda app: None if app in self.exe_missing else f"C:/fake/{app}.exe",
            run_command=self._run,
            open_url=lambda url: (self.urls.append(url), self.url_result)[1],
        )

    def _run(self, command, cwd, timeout, env):
        self.commands.append((command, cwd, timeout, env))
        return self.command_result

    async def prep(self, action_id, **raw):
        spec = CATALOG[action_id]
        args = validate_args(spec, raw, NOW)
        return args, await self.ws.prepare(spec, args)

    async def go(self, action_id, **raw):
        args, prepared = await self.prep(action_id, **raw)
        return prepared, await self.ws.run(action_id, args, prepared)


@pytest.fixture
def rig(tmp_path):
    return Rig(tmp_path)


# ── baca ────────────────────────────────────────────────────
async def test_project_list(rig):
    _, data = await rig.go("project.list")
    assert data == {"projects": [{"name": "Widget", "path": str(rig.root.resolve())}]}


async def test_fs_list_akar_dan_subfolder(rig):
    _, data = await rig.go("fs.list", project="widget")
    assert data["path"] == "." and [e["name"] for e in data["entries"]] == ["src", "README.md"]  # folder dulu
    assert data["entries"][0]["dir"] is True and data["entries"][1]["size"] > 0
    _, sub = await rig.go("fs.list", project="Widget", path="src")
    assert sub["path"] == "src" and [e["name"] for e in sub["entries"]] == ["App.tsx"]


async def test_fs_list_dipotong(rig):
    for i in range(MAX_LIST + 20):
        (rig.root / f"f{i:04}.txt").write_text("x")
    _, data = await rig.go("fs.list", project="Widget")
    assert len(data["entries"]) == MAX_LIST and data["truncated"] is True


async def test_fs_list_folder_tidak_ada(rig):
    with pytest.raises(ActionError, match="tidak ditemukan"):
        await rig.prep("fs.list", project="Widget", path="gaib")


async def test_fs_find_substring_dan_wildcard_serta_lewati_folder_berat(rig):
    (rig.root / "node_modules" / "x").mkdir(parents=True)
    (rig.root / "node_modules" / "x" / "App.tsx").write_text("x")
    (rig.root / "src" / "Panel.tsx").write_text("x")
    (rig.root / ".git").mkdir()
    (rig.root / ".git" / "app.cfg").write_text("x")
    _, by_name = await rig.go("fs.find", project="Widget", pattern="app")
    assert by_name["matches"] == ["src/App.tsx"]
    _, wild = await rig.go("fs.find", project="Widget", pattern="*.TSX")
    assert wild["matches"] == ["src/App.tsx", "src/Panel.tsx"]
    _, scoped = await rig.go("fs.find", project="Widget", pattern="*", path="src")
    assert scoped["matches"] == ["src/App.tsx", "src/Panel.tsx"]
    _, none = await rig.go("fs.find", project="Widget", pattern="tidakada")
    assert none["matches"] == []


async def test_fs_find_dibatasi(rig):
    for i in range(MAX_FIND + 10):
        (rig.root / f"log{i:03}.txt").write_text("x")
    _, data = await rig.go("fs.find", project="Widget", pattern="log")
    assert len(data["matches"]) == MAX_FIND and data["truncated"] is True


async def test_fs_read(rig):
    _, data = await rig.go("fs.read", project="Widget", path="src/App.tsx")
    assert data == {"path": "src/App.tsx", "text": "export const a = 1;\n", "truncated": False, "chars": 20}
    _, win = await rig.go("fs.read", project="Widget", path="src\\App.tsx")  # pemisah Windows juga boleh
    assert win["path"] == "src/App.tsx"


@pytest.mark.parametrize("path", [".env", "config/.env.local", "server.pem", "id_rsa", ".git/config", "credentials.json"])
async def test_fs_read_file_rahasia_ditolak(rig, path):
    target = rig.root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("RAHASIA=1")
    with pytest.raises(ActionError, match="rahasia"):
        await rig.prep("fs.read", project="Widget", path=path)


async def test_fs_read_terlalu_besar_biner_dan_hilang(rig):
    (rig.root / "besar.txt").write_text("x" * (MAX_READ_BYTES + 1))
    with pytest.raises(ActionError, match="terlalu besar"):
        await rig.prep("fs.read", project="Widget", path="besar.txt")
    (rig.root / "a.bin").write_bytes(b"MZ\x00\x01\x02" + b"x" * 100)
    with pytest.raises(ActionError, match="biner"):
        await rig.go("fs.read", project="Widget", path="a.bin")
    with pytest.raises(ActionError, match="tidak ditemukan"):
        await rig.prep("fs.read", project="Widget", path="gaib.txt")
    with pytest.raises(ActionError, match="tidak ditemukan"):
        await rig.prep("fs.read", project="Widget", path="src")  # folder bukan file


async def test_fs_read_dipotong_di_batas_karakter(rig):
    (rig.root / "panjang.txt").write_text("a" * (MAX_READ_CHARS + 500))
    _, data = await rig.go("fs.read", project="Widget", path="panjang.txt")
    assert len(data["text"]) == MAX_READ_CHARS and data["truncated"] is True


# ── jalur: tidak boleh keluar dari proyek ───────────────────
@pytest.mark.parametrize(
    "path",
    [
        "../x.txt", "..\\x.txt", "src/../../x.txt", "C:\\Windows\\win.ini", "C:/Windows/win.ini", "/etc/passwd",
        "\\\\server\\share\\a", "~/x", "con", "src/nul.txt", "a:b", "x.", "a?b", "..",
    ],
)
async def test_jalur_keluar_proyek_ditolak(rig, path):
    with pytest.raises(ActionError):
        await rig.prep("fs.read", project="Widget", path=path)
    with pytest.raises(ActionError):
        await rig.prep("fs.write", project="Widget", path=path, content="x")
    with pytest.raises(ActionError):
        await rig.prep("fs.delete", project="Widget", path=path)


async def test_symlink_keluar_proyek_ditolak(rig, tmp_path):
    outside = tmp_path / "luar"
    outside.mkdir()
    (outside / "rahasia.txt").write_text("isi luar")
    link = rig.root / "tautan"
    if sys.platform == "win32":
        made = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(outside)], capture_output=True).returncode == 0
    else:
        os.symlink(outside, link)
        made = True
    if not made:
        pytest.skip("tidak bisa membuat junction/symlink di mesin ini")
    with pytest.raises(ActionError, match="luar folder proyek"):
        await rig.prep("fs.read", project="Widget", path="tautan/rahasia.txt")
    with pytest.raises(ActionError, match="luar folder proyek"):
        await rig.prep("fs.write", project="Widget", path="tautan/baru.txt", content="x")
    with pytest.raises(ActionError, match="luar folder proyek"):
        await rig.prep("fs.list", project="Widget", path="tautan")
    assert not (outside / "baru.txt").exists()


async def test_proyek_tidak_dikenal_atau_folder_hilang(rig):
    with pytest.raises(ActionError, match="tidak terdaftar"):
        await rig.prep("fs.list", project="Lain")
    rig.root.rename(rig.root.with_name("Dipindah"))
    with pytest.raises(ActionError, match="sudah tidak ada"):
        await rig.prep("fs.list", project="Widget")


# ── tulis ───────────────────────────────────────────────────
async def test_fs_write_file_baru(rig):
    prepared, data = None, None
    args, prepared = await rig.prep("fs.write", project="Widget", path="docs/catatan.md", content="Halo\nDunia ✓\n")
    assert prepared.danger is None and prepared.cwd == str(rig.root.resolve())
    assert "docs/catatan.md" in prepared.preview and "file baru" in prepared.preview and "Halo" in prepared.preview
    assert not (rig.root / "docs").exists()  # prepare tidak mengubah apa pun
    data = await rig.ws.run("fs.write", args, prepared)
    assert data == {"path": "docs/catatan.md", "bytes": len("Halo\nDunia ✓\n".encode()), "created": True}
    assert (rig.root / "docs" / "catatan.md").read_bytes() == "Halo\nDunia ✓\n".encode()  # LF dipertahankan
    assert not list(rig.root.rglob("*.xena-tmp"))


async def test_fs_write_menimpa_diberi_peringatan(rig):
    args, prepared = await rig.prep("fs.write", project="Widget", path="README.md", content="baru")
    assert "ditimpa" in prepared.danger and "file timpa" in prepared.preview
    data = await rig.ws.run("fs.write", args, prepared)
    assert data["created"] is False and (rig.root / "README.md").read_bytes() == b"baru"


@pytest.mark.parametrize(
    ("path", "keyword"),
    [(".env", "rahasia"), ("pasang.bat", "dijalankan oleh Windows"), ("x.ps1", "dijalankan oleh Windows")],
)
async def test_fs_write_jenis_berisiko_diberi_peringatan(rig, path, keyword):
    _, prepared = await rig.prep("fs.write", project="Widget", path=path, content="x")
    assert keyword in prepared.danger


async def test_fs_write_ditolak_di_git_folder_dan_folder(rig):
    (rig.root / ".git").mkdir()
    with pytest.raises(ActionError, match=".git"):
        await rig.prep("fs.write", project="Widget", path=".git/hooks/pre-commit", content="x")
    with pytest.raises(ActionError, match="folder"):
        await rig.prep("fs.write", project="Widget", path="src", content="x")
    with pytest.raises(ActionError, match="nama file"):
        await rig.prep("fs.write", project="Widget", path=".", content="x")


async def test_fs_write_preview_dipotong_untuk_isi_panjang(rig):
    content = "\n".join(f"baris {i}" for i in range(500))
    _, prepared = await rig.prep("fs.write", project="Widget", path="besar.txt", content=content)
    assert "baris 0" in prepared.preview and "baris 400" not in prepared.preview and prepared.preview.endswith("…")


async def test_fs_write_diperiksa_ulang_saat_jalan_jika_jalur_berubah(rig, tmp_path):
    """Setelah izin diberikan, folder tujuan diganti tautan ke luar proyek: tulis harus ditolak."""
    if sys.platform != "win32":
        pytest.skip("uji junction khusus Windows")
    (rig.root / "build").mkdir()
    args, prepared = await rig.prep("fs.write", project="Widget", path="build/out.txt", content="x")
    outside = tmp_path / "luar"
    outside.mkdir()
    (rig.root / "build").rmdir()
    if subprocess.run(["cmd", "/c", "mklink", "/J", str(rig.root / "build"), str(outside)], capture_output=True).returncode != 0:
        pytest.skip("tidak bisa membuat junction")
    with pytest.raises(ActionError, match="luar folder proyek"):
        await rig.ws.run("fs.write", args, prepared)
    assert not (outside / "out.txt").exists()


# ── ubah ────────────────────────────────────────────────────
async def test_fs_edit(rig):
    args, prepared = await rig.prep("fs.edit", project="Widget", path="src/App.tsx", find="a = 1", replace="a = 2")
    assert "- a = 1" in prepared.preview and "+ a = 2" in prepared.preview
    assert (rig.root / "src" / "App.tsx").read_bytes() == b"export const a = 1;\n"  # belum berubah
    data = await rig.ws.run("fs.edit", args, prepared)
    assert data["path"] == "src/App.tsx"
    assert (rig.root / "src" / "App.tsx").read_bytes() == b"export const a = 2;\n"


async def test_fs_edit_hapus_potongan(rig):
    args, prepared = await rig.prep("fs.edit", project="Widget", path="README.md", find="halo\n")
    assert "(dihapus)" in prepared.preview
    await rig.ws.run("fs.edit", args, prepared)
    assert (rig.root / "README.md").read_bytes() == b"# Widget\n"


async def test_fs_edit_cocok_nol_atau_lebih_dari_satu(rig):
    (rig.root / "dua.txt").write_text("ab ab")
    with pytest.raises(ActionError, match="tidak ditemukan"):
        await rig.prep("fs.edit", project="Widget", path="dua.txt", find="zz", replace="y")
    with pytest.raises(ActionError, match="muncul 2 kali"):
        await rig.prep("fs.edit", project="Widget", path="dua.txt", find="ab", replace="y")


async def test_fs_edit_file_berubah_setelah_izin(rig):
    args, prepared = await rig.prep("fs.edit", project="Widget", path="README.md", find="halo", replace="hai")
    (rig.root / "README.md").write_bytes(b"# Widget\nhalo\nbaris baru dari program lain\n")
    with pytest.raises(ActionError, match="berubah sejak izin"):
        await rig.ws.run("fs.edit", args, prepared)
    assert b"program lain" in (rig.root / "README.md").read_bytes()


async def test_fs_edit_tolak_biner_git_dan_hilang(rig):
    (rig.root / "a.bin").write_bytes(b"\xff\xfe\x00\x00")
    with pytest.raises(ActionError, match="bukan teks UTF-8"):
        await rig.prep("fs.edit", project="Widget", path="a.bin", find="x", replace="y")
    (rig.root / ".git").mkdir()
    (rig.root / ".git" / "HEAD").write_text("ref")
    with pytest.raises(ActionError, match=".git"):
        await rig.prep("fs.edit", project="Widget", path=".git/HEAD", find="ref", replace="x")
    with pytest.raises(ActionError, match="tidak ditemukan"):
        await rig.prep("fs.edit", project="Widget", path="gaib.txt", find="a", replace="b")


async def test_fs_edit_file_crlf_cocok_dengan_find_berbaris_baru_dan_gaya_dipertahankan(rig):
    (rig.root / "win.txt").write_bytes(b"baris satu\r\nbaris dua\r\nbaris tiga\r\n")
    args, prepared = await rig.prep("fs.edit", project="Widget", path="win.txt", find="satu\nbaris dua", replace="1\nbaris 2")
    await rig.ws.run("fs.edit", args, prepared)
    assert (rig.root / "win.txt").read_bytes() == b"baris 1\r\nbaris 2\r\nbaris tiga\r\n"


async def test_fs_edit_file_campuran_tidak_dikonversi(rig):
    (rig.root / "campur.txt").write_bytes(b"a\r\nb\nc\n")
    args, prepared = await rig.prep("fs.edit", project="Widget", path="campur.txt", find="c", replace="C")
    await rig.ws.run("fs.edit", args, prepared)
    assert (rig.root / "campur.txt").read_bytes() == b"a\nb\nC\n"  # sudah campuran: baris baru dinormalkan LF


async def test_fs_write_menimpa_file_crlf_mempertahankan_gayanya(rig):
    (rig.root / "win.txt").write_bytes(b"lama\r\n")
    args, prepared = await rig.prep("fs.write", project="Widget", path="win.txt", content="a\nb\n")
    await rig.ws.run("fs.write", args, prepared)
    assert (rig.root / "win.txt").read_bytes() == b"a\r\nb\r\n"


# ── hapus ───────────────────────────────────────────────────
async def test_fs_delete(rig):
    args, prepared = await rig.prep("fs.delete", project="Widget", path="README.md")
    assert "permanen" in prepared.danger and "README.md" in prepared.preview
    assert (rig.root / "README.md").exists()
    data = await rig.ws.run("fs.delete", args, prepared)
    assert data == {"path": "README.md"} and not (rig.root / "README.md").exists()


async def test_fs_delete_hanya_file_biasa(rig):
    with pytest.raises(ActionError, match="bukan folder"):
        await rig.prep("fs.delete", project="Widget", path="src")
    with pytest.raises(ActionError, match="tidak ditemukan"):
        await rig.prep("fs.delete", project="Widget", path="gaib.txt")
    (rig.root / ".git").mkdir()
    (rig.root / ".git" / "HEAD").write_text("ref")
    with pytest.raises(ActionError, match=".git"):
        await rig.prep("fs.delete", project="Widget", path=".git/HEAD")
    with pytest.raises(ActionError, match="nama file"):
        await rig.prep("fs.delete", project="Widget", path=".")
    assert (rig.root / "src" / "App.tsx").exists()


# ── terminal ────────────────────────────────────────────────
async def test_terminal_run(rig, monkeypatch):
    monkeypatch.setenv("XENA_TOKEN", "token-rahasia-sesi")
    monkeypatch.setenv("XENA_PORT", "1234")
    args, prepared = await rig.prep("terminal.run", project="Widget", command="  git status\n")
    assert prepared.preview.startswith("git status\n") and "30 detik" in prepared.preview
    assert prepared.cwd == str(rig.root.resolve()) and prepared.danger is None
    rig.command_result = CommandResult(0, "On branch main", False, False)
    data = await rig.ws.run("terminal.run", args, prepared)
    assert data == {"exit_code": 0, "output": "On branch main", "truncated": False, "timed_out": False, "seconds": 30}
    command, cwd, timeout, env = rig.commands[0]
    assert command == "git status" and cwd == str(rig.root.resolve()) and timeout == 30
    assert not any(k.upper().startswith("XENA_") for k in env)  # token sesi tidak diwariskan ke perintah
    assert "PATH" in env or "Path" in env


async def test_terminal_run_subfolder_dan_timeout(rig):
    args, prepared = await rig.prep("terminal.run", project="Widget", command="dir", path="src", timeout=5000)
    assert prepared.cwd == str((rig.root / "src").resolve()) and prepared.ctx["timeout"] == 120  # dipotong ke batas
    _, short = await rig.prep("terminal.run", project="Widget", command="dir", timeout=1)
    assert short.ctx["timeout"] == 5


async def test_terminal_run_diblokir_dan_peringatan(rig):
    with pytest.raises(ActionError, match="diblokir"):
        await rig.prep("terminal.run", project="Widget", command="Remove-Item -Recurse -Force C:\\")
    _, prepared = await rig.prep("terminal.run", project="Widget", command="git reset --hard")
    assert "git" in prepared.danger
    assert rig.commands == []  # tidak ada yang dijalankan saat prepare


async def test_terminal_run_folder_kerja_di_luar_proyek(rig):
    with pytest.raises(ActionError, match="keluar dari folder proyek"):
        await rig.prep("terminal.run", project="Widget", command="dir", path="..")
    with pytest.raises(ActionError, match="tidak ditemukan"):
        await rig.prep("terminal.run", project="Widget", command="dir", path="gaib")


async def test_terminal_run_perintah_kosong(rig):
    with pytest.raises(ActionError, match="wajib diisi"):
        await rig.prep("terminal.run", project="Widget", command="   \n ")


# ── buka proyek / aplikasi / web ────────────────────────────
async def test_project_open_bawaan_antigravity(rig):
    prepared, data = await rig.go("project.open", project="widget")
    assert rig.launched == [["C:/fake/antigravity.exe", str(rig.root.resolve())]]
    assert data == {"project": "Widget", "app": "Antigravity"} and prepared.preview.startswith("Antigravity")


@pytest.mark.parametrize(("app", "label"), [("vscode", "VS Code"), ("explorer", "File Explorer")])
async def test_project_open_aplikasi_lain(rig, app, label):
    _, data = await rig.go("project.open", project="Widget", app=app)
    assert rig.launched[0][0] == f"C:/fake/{app}.exe" and data["app"] == label


async def test_project_open_aplikasi_tidak_terpasang(rig):
    rig.exe_missing.add("antigravity")
    with pytest.raises(ActionError, match="Antigravity tidak ditemukan"):
        await rig.prep("project.open", project="Widget")
    assert rig.launched == []


async def test_app_open_hanya_daftar_izin(rig):
    _, data = await rig.go("app.open", name="Kalkulator")
    assert rig.launched == [["calc.exe"]] and data == {"name": "Kalkulator"}
    for bad in ("cmd", "powershell", "regedit", "C:\\Windows\\System32\\cmd.exe", "calc.exe & del x"):
        with pytest.raises(ActionError, match="tidak ada di daftar"):
            await rig.prep("app.open", name=bad)
    assert len(rig.launched) == 1


async def test_url_open(rig):
    prepared, data = await rig.go("url.open", url="https://ai.google.dev/gemini-api/docs?hl=id")
    assert rig.urls == ["https://ai.google.dev/gemini-api/docs?hl=id"] and data == {"host": "ai.google.dev"}
    assert prepared.danger is None


@pytest.mark.parametrize(
    "url", ["file:///C:/Windows/win.ini", "javascript:alert(1)", "ftp://x.com/a", "contoh.com", "http://", "https://user:pw@contoh.com/", "calc.exe"]
)
async def test_url_open_skema_dan_alamat_aneh_ditolak(rig, url):
    with pytest.raises(ActionError):
        await rig.prep("url.open", url=url)
    assert rig.urls == []


@pytest.mark.parametrize("url", ["http://192.168.1.5/admin", "https://xn--pple-43d.com/", "http://[::1]:8000/"])
async def test_url_open_alamat_mencurigakan_diberi_peringatan(rig, url):
    _, prepared = await rig.prep("url.open", url=url)
    assert prepared.danger and "IP" in prepared.danger


async def test_url_open_browser_gagal(rig):
    rig.url_result = False
    with pytest.raises(ActionError, match="Browser"):
        await rig.go("url.open", url="https://contoh.com")


# ── konsistensi ─────────────────────────────────────────────
def test_semua_aksi_workspace_ada_penanganannya():
    in_catalog = {s.id for s in CATALOG.values() if s.where == "workspace"}
    assert in_catalog == Workspace.ACTIONS


# ── PowerShell sungguhan ────────────────────────────────────
windows_only = pytest.mark.skipif(sys.platform != "win32", reason="PowerShell Windows")


def ps(command, cwd, timeout=20):
    return run_powershell(command, str(cwd), timeout, {k: v for k, v in os.environ.items()})


@windows_only
def test_powershell_keluaran_kode_dan_folder_kerja(tmp_path):
    out = ps("Write-Output 'halo dunia'; (Get-Location).Path", tmp_path)
    assert out.exit_code == 0 and not out.timed_out and not out.truncated
    assert out.output.splitlines()[0] == "halo dunia" and out.output.splitlines()[1].lower() == str(tmp_path).lower()


@windows_only
def test_powershell_kode_keluar_dan_stderr_digabung(tmp_path):
    assert ps("exit 3", tmp_path).exit_code == 3
    out = ps("[Console]::Error.WriteLine('galat uji'); exit 1", tmp_path)
    assert "galat uji" in out.output and out.exit_code == 1


@windows_only
def test_powershell_unicode(tmp_path):
    assert ps("Write-Output 'héllo ✓ 日本'", tmp_path).output == "héllo ✓ 日本"


@windows_only
def test_powershell_dihentikan_saat_timeout_beserta_anak_proses(tmp_path):
    start = time.time()
    out = ps("cmd /c ping -n 40 127.0.0.1", tmp_path, timeout=2)
    assert out.timed_out and out.exit_code is None
    assert time.time() - start < 12


@windows_only
def test_powershell_keluaran_dipotong(tmp_path):
    out = ps("1..3000 | ForEach-Object { 'x' * 100 }", tmp_path)
    assert out.truncated and len(out.output) <= 8000


@windows_only
def test_powershell_tidak_menunggu_input(tmp_path):
    out = ps("$x = Read-Host 'nama'; Write-Output \"[$x]\"", tmp_path, timeout=10)
    assert out.timed_out is False  # stdin ditutup: tidak menggantung menunggu pengguna


async def test_nama_pendek_windows_tidak_membuka_file_rahasia(tmp_path):
    """ENV~1.PRO adalah nama lain dari .env.production (drive C: bawaan Windows)."""
    import ctypes

    rig = Rig(tmp_path)
    secret = rig.root / ".env.production"
    secret.write_text("DB_PASSWORD=palsu")
    buf = ctypes.create_unicode_buffer(600)
    ctypes.windll.kernel32.GetShortPathNameW(str(secret), buf, 600)
    short = Path(buf.value).name
    if short.lower() == secret.name:
        pytest.skip("drive ini tidak membuat nama pendek")
    with pytest.raises(ActionError, match="rahasia"):
        await rig.ws.prepare(CATALOG["fs.read"], {"project": "Widget", "path": short})


@pytest.mark.parametrize(
    ("action", "args"),
    [
        ("fs.write", {"path": "README.md", "content": "KEY=[disembunyikan]"}),
        ("fs.edit", {"path": "README.md", "find": "halo", "replace": "[disembunyikan]"}),
    ],
)
async def test_tanda_penyaring_tidak_boleh_ditulis_ke_file(tmp_path, action, args):
    rig = Rig(tmp_path)
    with pytest.raises(ActionError, match="nilai asli"):
        await rig.ws.prepare(CATALOG[action], {"project": "Widget", **args})
