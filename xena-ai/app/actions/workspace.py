"""Aksi proyek, file, dan terminal yang dijalankan Xena Core.

Semua akses file dibatasi ke folder proyek yang didaftarkan pengguna (projects.py). Alur tiap aksi:
`prepare` (validasi, cek jalur, siapkan preview/peringatan untuk Kartu Izin) -> izin -> `run`.
"""
from __future__ import annotations

import asyncio
import fnmatch
import os
import shutil
import subprocess
import threading
import webbrowser
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path, PurePath, PureWindowsPath
from urllib.parse import urlparse

from ..brain.redactor import PLACEHOLDER
from .catalog import APP_LABELS, ActionError, ActionSpec, clip
from .projects import ProjectError, ProjectStore
from .safety import RISKY_EXTENSIONS, SKIP_DIRS, assess_command, bad_windows_name, is_sensitive

MAX_LIST = 200
MAX_FIND = 50
MAX_SCAN = 20_000  # file yang diperiksa saat mencari
MAX_READ_BYTES = 200_000
MAX_READ_CHARS = 20_000
MAX_EDIT_BYTES = 1_000_000
MAX_OUTPUT_CHARS = 8_000
MAX_CAPTURE_BYTES = 256_000
DEFAULT_TIMEOUT = 30
PREVIEW_LINES = 25
PREVIEW_CHARS = 1_800

# Aplikasi bawaan Windows yang boleh dibuka lewat nama.
BUILTIN_APPS = {
    "notepad": "notepad.exe", "catatan": "notepad.exe",
    "calculator": "calc.exe", "calc": "calc.exe", "kalkulator": "calc.exe",
    "paint": "mspaint.exe", "mspaint": "mspaint.exe",
    "explorer": "explorer.exe", "file explorer": "explorer.exe",
    "task manager": "taskmgr.exe", "taskmgr": "taskmgr.exe",
    "snipping tool": "snippingtool.exe", "snippingtool": "snippingtool.exe",
}

_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_DETACHED = getattr(subprocess, "DETACHED_PROCESS", 0)


@dataclass
class Prepared:
    """Hasil `prepare`: yang ditampilkan di Kartu Izin dan data yang sudah tervalidasi untuk `run`."""

    cwd: str | None = None
    preview: str | None = None
    danger: str | None = None
    ctx: dict = field(default_factory=dict)


@dataclass
class CommandResult:
    exit_code: int | None
    output: str
    truncated: bool
    timed_out: bool


def _local_appdata() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local")))


def find_app_exe(app: str) -> str | None:
    """Cari program editor di PC ini. None = tidak terpasang."""
    local = _local_appdata()
    programs = local / "Programs"
    if app == "antigravity":
        candidates = [
            programs / "Antigravity IDE" / "Antigravity IDE.exe",
            programs / "Antigravity" / "Antigravity.exe",
        ]
        which = shutil.which("antigravity") or shutil.which("antigravity-ide")
    elif app == "vscode":
        candidates = [
            programs / "Microsoft VS Code" / "Code.exe",
            Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Microsoft VS Code" / "Code.exe",
        ]
        which = shutil.which("code")
    elif app == "explorer":
        return str(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "explorer.exe")
    else:
        return None
    for path in candidates:
        if path.is_file():
            return str(path)
    return which


def default_launch(args: list[str]) -> None:
    """Jalankan program lepas dari proses ini (tidak ikut mati bila Xena Core berhenti)."""
    subprocess.Popen(  # noqa: S603 - args disusun dari daftar tetap + jalur yang sudah divalidasi
        args,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
        creationflags=_DETACHED | _CREATE_NO_WINDOW,
    )


def _kill_tree(proc: subprocess.Popen) -> None:
    try:
        subprocess.run(  # noqa: S603,S607
            ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=_CREATE_NO_WINDOW,
            timeout=10,
        )
    except Exception:  # noqa: BLE001
        pass
    try:
        proc.kill()
    except Exception:  # noqa: BLE001
        pass


def run_powershell(command: str, cwd: str, timeout: int, env: dict[str, str]) -> CommandResult:
    """Jalankan perintah lewat PowerShell. Dihentikan (beserta anak prosesnya) setelah `timeout` detik."""
    prefix = "[Console]::OutputEncoding=[Text.Encoding]::UTF8; $ProgressPreference='SilentlyContinue'; "
    proc = subprocess.Popen(  # noqa: S603 - perintah memang dijalankan setelah izin manual Tier 3
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", prefix + command],
        cwd=cwd,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        creationflags=_CREATE_NO_WINDOW,
    )
    state = {"timed_out": False}

    def on_timeout() -> None:
        state["timed_out"] = True
        _kill_tree(proc)

    timer = threading.Timer(timeout, on_timeout)
    timer.start()
    chunks: list[bytes] = []
    total = 0
    truncated = False
    try:
        assert proc.stdout is not None
        while True:
            data = proc.stdout.read(8192)
            if not data:
                break
            if total < MAX_CAPTURE_BYTES:
                chunks.append(data)
                total += len(data)
            elif not truncated:
                truncated = True
                _kill_tree(proc)  # keluaran tak terbatas: hentikan
        proc.wait(timeout=10)
    finally:
        timer.cancel()
        if proc.poll() is None:
            _kill_tree(proc)
    text = b"".join(chunks).decode("utf-8", errors="replace").replace("\r\n", "\n").strip()
    if len(text) > MAX_OUTPUT_CHARS:
        text = text[:MAX_OUTPUT_CHARS].rstrip()
        truncated = True
    return CommandResult(None if state["timed_out"] else proc.returncode, text, truncated or total >= MAX_CAPTURE_BYTES, state["timed_out"])


def _child_env() -> dict[str, str]:
    """Lingkungan untuk perintah terminal, tanpa token sesi Xena."""
    return {k: v for k, v in os.environ.items() if not k.upper().startswith("XENA_")}


def _split_newlines(raw: bytes) -> tuple[str, bool]:
    """Teks (baris baru dinormalkan jadi LF) dan apakah file aslinya memakai CRLF di semua baris."""
    decoded = raw.decode("utf-8")
    crlf = "\r\n" in decoded and "\n" not in decoded.replace("\r\n", "")
    return decoded.replace("\r\n", "\n"), crlf


def _refuse_placeholder(text: str) -> None:
    """Model hanya melihat versi tersaring; menuliskannya kembali akan merusak nilai asli di file."""
    if PLACEHOLDER in text:
        raise ActionError(f"Isi barunya memuat tanda {PLACEHOLDER}, jadi nilai asli di file bisa hilang. Ubah bagian itu sendiri.")


def _human_size(n: int) -> str:
    return f"{n} byte" if n < 1024 else f"{n / 1024:.1f} KB"


class Workspace:
    ACTIONS = {
        "project.list", "fs.list", "fs.find", "fs.read", "project.open", "app.open", "url.open",
        "terminal.run", "fs.write", "fs.edit", "fs.delete", "project.add",
    }

    def __init__(
        self,
        projects: ProjectStore,
        *,
        launch: Callable[[list[str]], None] = default_launch,
        find_exe: Callable[[str], str | None] = find_app_exe,
        run_command: Callable[[str, str, int, dict[str, str]], CommandResult] = run_powershell,
        open_url: Callable[[str], object] = webbrowser.open,
        on_projects_changed: Callable[[], Awaitable[None]] | None = None,
    ) -> None:
        self._projects = projects
        self._launch = launch
        self._find_exe = find_exe
        self._run_command = run_command
        self._open_url = open_url
        self._on_projects_changed = on_projects_changed

    def handles(self, action_id: str) -> bool:
        return action_id in self.ACTIONS

    # ── jalur aman ──────────────────────────────────────────
    def _root(self, name: str) -> tuple[str, Path]:
        try:
            project = self._projects.find(name)
        except ProjectError as exc:
            raise ActionError(str(exc)) from None
        root = Path(project.path)
        if not root.is_dir():
            raise ActionError(f'Folder proyek "{project.name}" sudah tidak ada. Perbarui di Pengaturan Xena, tab Proyek.')
        return project.name, root.resolve()

    @staticmethod
    def _inside(root: Path, rel: str, *, allow_root: bool = True) -> tuple[Path, PurePath]:
        """Ubah alamat relatif jadi jalur absolut yang dijamin berada di dalam `root`."""
        text = (rel or "").strip().strip('"')
        if text in ("", "."):
            if not allow_root:
                raise ActionError("Sebutkan nama file di dalam proyek.")
            return root, PurePath(".")
        win = PureWindowsPath(text)
        if win.is_absolute() or win.drive or win.root or text.startswith(("/", "\\", "~")):
            raise ActionError("Pakai alamat relatif di dalam proyek (misalnya src/App.tsx), bukan alamat lengkap.")
        parts = [p for p in win.parts if p not in (".",)]
        if any(p == ".." for p in parts):
            raise ActionError("Alamat tidak boleh keluar dari folder proyek (..).")
        if any(bad_windows_name(p) for p in parts):
            raise ActionError("Nama file atau folder itu tidak valid di Windows.")
        rel_path = PurePath(*parts)
        target = (root / rel_path).resolve(strict=False)
        if target != root and root not in target.parents:
            raise ActionError("Alamat itu mengarah ke luar folder proyek, jadi ditolak.")
        # Pakai nama aslinya: nama pendek Windows (ENV~1) atau symlink bisa menyamarkan file rahasia.
        return target, PurePath(target.relative_to(root))

    @staticmethod
    def _relname(root: Path, target: Path) -> str:
        try:
            return str(target.relative_to(root)).replace("\\", "/") or "."
        except ValueError:
            return target.name

    # ── prepare ─────────────────────────────────────────────
    async def prepare(self, spec: ActionSpec, args: dict) -> Prepared:
        """Validasi dan siapkan Kartu Izin. ActionError = pesan siap tampil (aksi tidak jadi dijalankan)."""
        return await asyncio.to_thread(self._prepare, spec.id, args)

    def _prepare(self, action_id: str, a: dict) -> Prepared:
        if action_id == "project.list":
            return Prepared()
        if action_id == "app.open":
            return self._prep_app(a)
        if action_id == "url.open":
            return self._prep_url(a)
        if action_id == "project.add":
            return self._prep_project_add(a)

        name, root = self._root(a.get("project", ""))
        if action_id == "project.open":
            return self._prep_project_open(name, root, a)
        if action_id == "fs.list":
            target, rel = self._inside(root, a.get("path", ""))
            if not target.is_dir():
                raise ActionError("Folder itu tidak ditemukan di proyek.")
            return Prepared(ctx={"root": root, "target": target})
        if action_id == "fs.find":
            target, _ = self._inside(root, a.get("path", ""))
            if not target.is_dir():
                raise ActionError("Folder pencarian tidak ditemukan di proyek.")
            return Prepared(ctx={"root": root, "target": target})
        if action_id == "fs.read":
            return self._prep_read(root, a)
        if action_id == "terminal.run":
            return self._prep_terminal(name, root, a)
        if action_id == "fs.write":
            return self._prep_write(root, a)
        if action_id == "fs.edit":
            return self._prep_edit(root, a)
        if action_id == "fs.delete":
            return self._prep_delete(root, a)
        raise ActionError("Aksi ini belum didukung.")

    def _prep_read(self, root: Path, a: dict) -> Prepared:
        target, rel = self._inside(root, a["path"], allow_root=False)
        if is_sensitive(rel):
            raise ActionError("File itu biasanya berisi rahasia (kunci, token, kata sandi), jadi Xena tidak membacanya.")
        if not target.is_file():
            raise ActionError("File itu tidak ditemukan di proyek.")
        size = target.stat().st_size
        if size > MAX_READ_BYTES:
            raise ActionError(f"File terlalu besar untuk dibaca ({_human_size(size)}, maksimal {_human_size(MAX_READ_BYTES)}).")
        return Prepared(ctx={"root": root, "target": target})

    def _prep_terminal(self, name: str, root: Path, a: dict) -> Prepared:
        command = a["command"].strip()
        if not command:
            raise ActionError("Perintahnya kosong.")
        cwd, _ = self._inside(root, a.get("path", ""))
        if not cwd.is_dir():
            raise ActionError("Folder kerja itu tidak ditemukan di proyek.")
        verdict = assess_command(command)
        if verdict.blocked:
            raise ActionError(verdict.blocked)
        timeout = int(a.get("timeout") or DEFAULT_TIMEOUT)
        preview = command if len(command) <= 2000 else command[:2000] + " …"
        return Prepared(
            cwd=str(cwd),
            preview=f"{preview}\n\n(PowerShell, batas {timeout} detik)",
            danger=verdict.danger,
            ctx={"cwd": cwd, "command": command, "timeout": timeout},
        )

    def _prep_write(self, root: Path, a: dict) -> Prepared:
        target, rel = self._inside(root, a["path"], allow_root=False)
        if ".git" in (p.lower() for p in rel.parts):
            raise ActionError("Xena tidak mengubah isi folder .git.")
        if target.is_dir():
            raise ActionError("Alamat itu adalah folder, bukan file.")
        content = a.get("content", "")
        _refuse_placeholder(content)
        existed = target.exists()
        crlf = False
        if existed and target.is_file() and target.stat().st_size <= MAX_EDIT_BYTES:
            try:
                crlf = _split_newlines(target.read_bytes())[1]  # file lama CRLF: pertahankan gayanya
            except UnicodeDecodeError:
                pass
        warns = []
        if existed:
            warns.append("File ini sudah ada dan isinya akan ditimpa.")
        if is_sensitive(rel):
            warns.append("File ini biasanya berisi rahasia.")
        if rel.suffix.lower() in RISKY_EXTENSIONS:
            warns.append("Jenis file ini bisa dijalankan oleh Windows.")
        kind = "timpa" if existed else "baru"
        shown = "\n".join(content.split("\n")[:PREVIEW_LINES])[:PREVIEW_CHARS]
        more = "\n…" if len(shown) < len(content) else ""
        preview = f"{self._relname(root, target)}  ({len(content)} karakter, file {kind})\n{'-' * 24}\n{shown}{more}"
        return Prepared(cwd=str(root), preview=preview, danger=" ".join(warns) or None, ctx={"target": target, "existed": existed, "root": root, "crlf": crlf})

    def _prep_edit(self, root: Path, a: dict) -> Prepared:
        target, rel = self._inside(root, a["path"], allow_root=False)
        if ".git" in (p.lower() for p in rel.parts):
            raise ActionError("Xena tidak mengubah isi folder .git.")
        if not target.is_file():
            raise ActionError("File itu tidak ditemukan di proyek.")
        if target.stat().st_size > MAX_EDIT_BYTES:
            raise ActionError("File terlalu besar untuk diubah lewat Xena.")
        try:
            raw = target.read_bytes()
            text, crlf = _split_newlines(raw)
        except (UnicodeDecodeError, OSError):
            raise ActionError("File itu bukan teks UTF-8, jadi tidak bisa diubah.") from None
        find, replace = a["find"], a.get("replace", "")
        _refuse_placeholder(replace)
        count = text.count(find)
        if count == 0:
            raise ActionError("Teks yang akan diganti tidak ditemukan di file itu.")
        if count > 1:
            raise ActionError(f"Teks yang akan diganti muncul {count} kali. Beri potongan yang lebih spesifik agar hanya satu yang cocok.")
        warns = []
        if is_sensitive(rel):
            warns.append("File ini biasanya berisi rahasia.")
        if rel.suffix.lower() in RISKY_EXTENSIONS:
            warns.append("Jenis file ini bisa dijalankan oleh Windows.")
        old = "\n".join(f"- {line}" for line in find.split("\n"))[:PREVIEW_CHARS]
        new = ("\n".join(f"+ {line}" for line in replace.split("\n")) if replace else "+ (dihapus)")[:PREVIEW_CHARS]
        preview = f"{self._relname(root, target)}\n{'-' * 24}\n{old}\n{new}"
        return Prepared(cwd=str(root), preview=preview, danger=" ".join(warns) or None, ctx={"target": target, "raw": raw, "text": text, "crlf": crlf})

    def _prep_delete(self, root: Path, a: dict) -> Prepared:
        target, rel = self._inside(root, a["path"], allow_root=False)
        if ".git" in (p.lower() for p in rel.parts):
            raise ActionError("Xena tidak mengubah isi folder .git.")
        if target.is_dir():
            raise ActionError("Xena hanya menghapus satu file, bukan folder.")
        if not target.is_file():
            raise ActionError("File itu tidak ditemukan di proyek.")
        size = target.stat().st_size
        return Prepared(
            cwd=str(root),
            preview=f"{self._relname(root, target)}  ({_human_size(size)})",
            danger="File dihapus permanen, tidak masuk Recycle Bin.",
            ctx={"target": target},
        )

    def _prep_project_open(self, name: str, root: Path, a: dict) -> Prepared:
        app = a.get("app") or "antigravity"
        exe = self._find_exe(app)
        if not exe:
            raise ActionError(f"{APP_LABELS.get(app, app)} tidak ditemukan di komputer ini.")
        return Prepared(preview=f'{APP_LABELS.get(app, app)}  "{root}"', ctx={"exe": exe, "root": root, "app": app, "name": name})

    def _prep_project_add(self, a: dict) -> Prepared:
        try:
            project = self._projects.validate_new(a["path"])
        except ProjectError as exc:
            raise ActionError(str(exc)) from None
        return Prepared(
            cwd=project.path,
            preview=f"Nama proyek: {project.name}\nFolder: {project.path}",
            danger="Setelah didaftarkan, Xena boleh membaca file di folder ini (isinya bisa dikirim ke penyedia AI) dan, dengan izinmu, mengubahnya.",
            ctx={"path": project.path},
        )

    def _prep_app(self, a: dict) -> Prepared:
        key = " ".join(a["name"].lower().split())
        exe = BUILTIN_APPS.get(key)
        if exe is None:
            raise ActionError(
                f'Aplikasi "{clip(a["name"], 30)}" tidak ada di daftar yang diizinkan. '
                "Yang bisa dibuka: notepad, kalkulator, paint, explorer, task manager, snipping tool."
            )
        return Prepared(preview=exe, ctx={"exe": exe, "name": a["name"]})

    def _prep_url(self, a: dict) -> Prepared:
        url = a["url"].strip()
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise ActionError("Alamat web harus diawali http:// atau https://")
        if parsed.username or parsed.password:
            raise ActionError("Alamat web yang memuat nama pengguna atau kata sandi ditolak.")
        host = parsed.hostname
        danger = None
        if host.replace(".", "").isdigit() or "xn--" in host or ":" in host:
            danger = "Alamat ini memakai angka IP atau nama domain tersandi. Pastikan kamu mengenalnya."
        return Prepared(preview=url, danger=danger, ctx={"url": url, "host": host})

    # ── run ─────────────────────────────────────────────────
    async def run(self, action_id: str, args: dict, prepared: Prepared) -> dict:
        if action_id == "project.list":
            return {"projects": [{"name": p.name, "path": p.path} for p in self._projects.list()]}
        if action_id == "project.add":
            try:
                project = self._projects.add(prepared.ctx["path"])
            except ProjectError as exc:
                raise ActionError(str(exc)) from None
            if self._on_projects_changed is not None:
                await self._on_projects_changed()
            return {"name": project.name, "path": project.path}
        if action_id == "project.open":
            c = prepared.ctx
            await asyncio.to_thread(self._launch, [c["exe"], str(c["root"])])
            return {"project": c["name"], "app": APP_LABELS.get(c["app"], c["app"])}
        if action_id == "app.open":
            await asyncio.to_thread(self._launch, [prepared.ctx["exe"]])
            return {"name": prepared.ctx["name"]}
        if action_id == "url.open":
            ok = await asyncio.to_thread(self._open_url, prepared.ctx["url"])
            if ok is False:
                raise ActionError("Browser tidak bisa dibuka.")
            return {"host": prepared.ctx["host"]}
        if action_id == "terminal.run":
            c = prepared.ctx
            result = await asyncio.to_thread(self._run_command, c["command"], str(c["cwd"]), c["timeout"], _child_env())
            return {
                "exit_code": result.exit_code,
                "output": result.output,
                "truncated": result.truncated,
                "timed_out": result.timed_out,
                "seconds": c["timeout"],
            }
        return await asyncio.to_thread(self._run_fs, action_id, args, prepared)

    def _run_fs(self, action_id: str, a: dict, prepared: Prepared) -> dict:
        c = prepared.ctx
        if action_id == "fs.list":
            return self._do_list(c["root"], c["target"])
        if action_id == "fs.find":
            return self._do_find(c["root"], c["target"], a["pattern"])
        if action_id == "fs.read":
            return self._do_read(c["root"], c["target"])
        if action_id == "fs.write":
            return self._do_write(c["root"], c["target"], a.get("content", ""), c.get("crlf", False))
        if action_id == "fs.edit":
            return self._do_edit(c, a["find"], a.get("replace", ""), prepared)
        if action_id == "fs.delete":
            c["target"].unlink()
            return {"path": self._relname(Path(prepared.cwd or "."), c["target"])}
        raise ActionError("Aksi ini belum didukung.")

    def _do_list(self, root: Path, target: Path) -> dict:
        entries = []
        for entry in sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
            try:
                size = 0 if entry.is_dir() else entry.stat().st_size
            except OSError:
                continue
            entries.append({"name": entry.name, "dir": entry.is_dir(), "size": size})
        return {"path": self._relname(root, target), "entries": entries[:MAX_LIST], "truncated": len(entries) > MAX_LIST}

    def _do_find(self, root: Path, target: Path, pattern: str) -> dict:
        wild = any(ch in pattern for ch in "*?[")
        want = pattern.lower()
        matches: list[str] = []
        scanned = 0
        truncated = False
        for folder, dirs, files in os.walk(target):
            dirs[:] = sorted(d for d in dirs if d.lower() not in SKIP_DIRS)
            for fname in sorted(files):
                scanned += 1
                low = fname.lower()
                if (fnmatch.fnmatch(low, want) if wild else want in low):
                    matches.append(self._relname(root, Path(folder) / fname))
                    if len(matches) >= MAX_FIND:
                        return {"matches": matches, "truncated": True}
            if scanned >= MAX_SCAN:
                truncated = True
                break
        return {"matches": matches, "truncated": truncated}

    def _do_read(self, root: Path, target: Path) -> dict:
        raw = target.read_bytes()[: MAX_READ_BYTES + 1]
        if b"\x00" in raw[:8000]:
            raise ActionError("File itu bukan file teks (biner), jadi tidak bisa dibaca.")
        text = raw.decode("utf-8", errors="replace")
        truncated = len(text) > MAX_READ_CHARS
        return {"path": self._relname(root, target), "text": text[:MAX_READ_CHARS], "truncated": truncated, "chars": len(text)}

    def _do_write(self, root: Path, target: Path, content: str, crlf: bool = False) -> dict:
        # Periksa ulang saat menulis: jalur bisa berubah (mis. diganti symlink) sejak izin diminta.
        real = target.resolve(strict=False)
        if real != root and root not in real.parents:
            raise ActionError("Alamat itu mengarah ke luar folder proyek, jadi ditolak.")
        target.parent.mkdir(parents=True, exist_ok=True)
        existed = target.exists()
        tmp = target.with_name(target.name + ".xena-tmp")
        data = (content.replace("\n", "\r\n") if crlf else content).encode("utf-8")
        tmp.write_bytes(data)
        os.replace(tmp, target)
        return {"path": self._relname(root, target), "bytes": len(data), "created": not existed}

    def _do_edit(self, c: dict, find: str, replace: str, prepared: Prepared) -> dict:
        target: Path = c["target"]
        if target.read_bytes() != c["raw"]:
            raise ActionError("File berubah sejak izin diminta. Ulangi perintahnya.")
        updated = c["text"].replace(find, replace, 1)
        if c["crlf"]:
            updated = updated.replace("\n", "\r\n")
        tmp = target.with_name(target.name + ".xena-tmp")
        tmp.write_bytes(updated.encode("utf-8"))
        os.replace(tmp, target)
        return {"path": self._relname(Path(prepared.cwd or "."), target)}
