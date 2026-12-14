"""Buat daftar paket terkunci (versi persis) dari venv yang sudah diuji.

Jalankan dengan python venv:  .venv\\Scripts\\python.exe packaging\\make_locks.py
"""
from __future__ import annotations

import importlib.metadata as metadata
import re
from pathlib import Path

from packaging.requirements import Requirement

HERE = Path(__file__).resolve().parent
EXTRAS = {"stt": ["faster-whisper"], "voiceprint": ["sherpa-onnx"]}


def canonical(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def closure(roots: list[str]) -> dict[str, str]:
    found: dict[str, str] = {}
    queue = [Requirement(r) for r in roots]
    while queue:
        requirement = queue.pop()
        name = canonical(requirement.name)
        if name in found:
            continue
        dist = metadata.distribution(requirement.name)
        found[name] = dist.version
        for line in dist.requires or []:
            child = Requirement(line)
            wanted = requirement.extras or {""}
            if child.marker is None or any(child.marker.evaluate({"extra": e}) for e in wanted):
                queue.append(child)
    return found


def main() -> None:
    lines = (HERE.parent / "requirements.txt").read_text(encoding="utf-8").splitlines()
    extra_roots = {canonical(n) for names in EXTRAS.values() for n in names}
    core_roots = []
    for line in lines:
        line = line.split("#")[0].strip()
        if not line:
            continue
        requirement = Requirement(line)
        if canonical(requirement.name) not in extra_roots and (requirement.marker is None or requirement.marker.evaluate()):
            core_roots.append(str(requirement))
    core_roots.append("av")  # dulu ikut lewat faster-whisper
    core = closure(core_roots)
    groups = {"core": core} | {name: closure(roots) for name, roots in EXTRAS.items()}
    for name, packages in groups.items():
        keep = packages if name == "core" else {k: v for k, v in packages.items() if k not in core}
        (HERE / f"requirements-{name}.lock").write_text("".join(f"{k}=={v}\n" for k, v in sorted(keep.items())), encoding="utf-8")
        print(name, len(keep), "paket")


if __name__ == "__main__":
    main()
