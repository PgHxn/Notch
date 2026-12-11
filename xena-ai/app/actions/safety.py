"""Pagar keamanan aksi file dan terminal: nama file rahasia, dan penilaian perintah terminal.

Penilaian perintah berbasis pola, jadi tidak menangkap semuanya. Karena itu perintah terminal
selalu Tier 3 (wajib izin manual dengan preview lengkap); pagar ini hanya memblokir yang ekstrem
dan memberi peringatan merah untuk yang berbahaya.
"""
from __future__ import annotations

import fnmatch
import re
from dataclasses import dataclass, field
from pathlib import PurePath

# ── File yang tidak boleh dibaca Xena (isinya bisa dikirim ke penyedia AI) ──
SENSITIVE_NAMES = (
    ".env", ".env.*", "*.env", "*.pem", "*.key", "*.pfx", "*.p12", "*.keystore", "*.jks", "*.kdbx",
    "id_rsa*", "id_ed25519*", "id_ecdsa*", "id_dsa*", "*.ppk", "credentials*", "secrets*", "secret.*",
    ".npmrc", ".pypirc", ".netrc", ".git-credentials", "*.token", "token.json", "session.json",
    "*password*", "*passwd*",
)
SENSITIVE_DIRS = {".git", ".ssh", ".aws", ".gnupg", ".azure", ".kube"}

# Folder yang dilewati saat mencari file.
SKIP_DIRS = {".git", "node_modules", "target", ".venv", "venv", "__pycache__", "dist", "build", ".next", ".idea", ".gradle"}

RISKY_EXTENSIONS = {".bat", ".cmd", ".ps1", ".vbs", ".exe", ".dll", ".msi", ".lnk", ".reg", ".scr", ".com"}
WINDOWS_RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}


def is_sensitive(rel: PurePath) -> bool:
    """True bila file/folder ini biasanya berisi rahasia (kunci, token, kata sandi)."""
    parts = [p.lower() for p in rel.parts]
    if any(p in SENSITIVE_DIRS for p in parts):
        return True
    name = parts[-1] if parts else ""
    return any(fnmatch.fnmatch(name, pattern) for pattern in SENSITIVE_NAMES)


def bad_windows_name(part: str) -> bool:
    stem = part.split(".")[0].strip().lower()
    return stem in WINDOWS_RESERVED or part != part.rstrip(" .") or any(c in part for c in '<>:"|?*')


# ── Perintah terminal ───────────────────────────────────────
@dataclass
class Assessment:
    blocked: str | None = None
    warnings: list[str] = field(default_factory=list)

    @property
    def danger(self) -> str | None:
        return " ".join(dict.fromkeys(self.warnings)) or None


_ROOTISH = (
    r"(?:[a-z]:[\\/]*\*?|[\\/]+\*?|~[\\/]*\*?"
    r"|%(?:userprofile|systemroot|windir|homepath|programfiles)%[\\/]*"
    r"|\$env:(?:userprofile|systemroot|windir|homedrive|programfiles)[\\/]*"
    r"|[a-z]:[\\/]+(?:windows|users|program files|programdata)[\\/]*)"
)
_DELETE_CMD = r"(?:remove-item|rm|del|erase|rmdir|rd|ri)"

# Diblokir total: merusak disk atau sistem.
_BLOCK = [
    (r"\bformat(?:-volume)?\b\s+(?:/\w+\s+)*[a-z]:", "memformat drive"),
    (r"\bformat-volume\b|\bclear-disk\b|\binitialize-disk\b|\bremove-partition\b|\bset-disk\b", "mengubah disk atau partisi"),
    (r"\bdiskpart\b|\bbcdedit\b|\bcipher\b[^|;&\n]*\s/w", "mengubah disk atau boot Windows"),
    (r"\bmkfs(?:\.\w+)?\b|\bdd\s+[^|;&\n]*\bof=/dev/", "menimpa disk"),
    (rf"\b{_DELETE_CMD}\b[^|;&\n]*(?:-recurse|-r\b|-rf\b|/s\b|-force)[^|;&\n]*\s['\"]?{_ROOTISH}['\"]?\s*(?:$|[|;&\n])", "menghapus seluruh drive atau folder sistem"),
    (rf"\b{_DELETE_CMD}\b\s+(?:-\w+\s+)*['\"]?{_ROOTISH}['\"]?\s+[^|;&\n]*(?:-recurse|-rf?\b|/s\b)", "menghapus seluruh drive atau folder sistem"),
]

# Boleh jalan setelah izin, tetapi kartu izin memberi peringatan merah.
_WARN = [
    (rf"\b{_DELETE_CMD}\b", "Perintah ini menghapus file. Penghapusan tidak bisa dibatalkan."),
    (r"\bgit\s+(?:reset\s+--hard|clean\s+-\w*f|push\b[^|;&\n]*(?:--force|-f\b)|checkout\s+(?:--\s+)?\.|restore\s+\.)", "Perintah git ini bisa membuang pekerjaan yang belum di-commit atau menimpa riwayat di server."),
    (r"(?:\biwr\b|\binvoke-webrequest\b|\bcurl\b|\bwget\b|\binvoke-restmethod\b|\birm\b)[^\n]*(?:\|\s*(?:iex|invoke-expression|sh|bash|powershell|pwsh)\b)|\b(?:iex|invoke-expression)\b", "Perintah ini menjalankan kode yang diunduh dari internet."),
    (r"\bpowershell(?:\.exe)?\b[^\n]*-(?:enc|encodedcommand)\b|\bfrombase64string\b", "Perintah ini memakai kode tersandi, isinya tidak terbaca."),
    (r"\breg(?:\.exe)?\s+(?:add|delete|import|load|save)\b|\bset-itemproperty\b[^\n]*hk(?:lm|cu)|\bremove-itemproperty\b|\bnew-itemproperty\b", "Perintah ini mengubah registry Windows."),
    (r"\bset-executionpolicy\b|\bnet\s+(?:user|localgroup)\b|\bschtasks\b[^\n]*/create|\bsc(?:\.exe)?\s+(?:create|delete|config)\b|\bnew-service\b|\bnetsh\b|\bset-mppreference\b|\bdisable-\w+\b|\bnew-localuser\b", "Perintah ini mengubah pengaturan sistem atau keamanan Windows."),
    (r"\b(?:shutdown|restart-computer|stop-computer|logoff)\b", "Perintah ini mematikan, memulai ulang, atau mengeluarkan akun dari komputer."),
    (r"\btaskkill\b|\bstop-process\b|\bkill\b", "Perintah ini menghentikan program yang sedang berjalan."),
    (r"\b(?:npm|pnpm|yarn|cargo|pip|twine)\s+publish\b|\bgit\s+push\b", "Perintah ini mengirim kode ke luar komputer."),
    (r"\b(?:curl|wget|invoke-webrequest|iwr|scp|ftp|sftp)\b[^\n]*(?:-d\s+@|--data\S*\s+@|-infile|-form|-t\s)", "Perintah ini bisa mengirim isi file ke internet."),
]


def assess_command(command: str) -> Assessment:
    text = command.replace("`", "")  # backtick PowerShell: jangan biarkan "r`m" mengelabui pola
    low = text.lower()
    result = Assessment()
    for pattern, reason in _BLOCK:
        if re.search(pattern, low):
            result.blocked = f"Perintah ini {reason}, jadi diblokir demi keamanan."
            return result
    for pattern, warning in _WARN:
        if re.search(pattern, low):
            result.warnings.append(warning)
    return result
