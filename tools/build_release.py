#!/usr/bin/env python3
"""Build the portable release zip for LinkPick.

Usage:
    runtime\\python.exe tools\\build_release.py
"""
from __future__ import annotations

import hashlib
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VERSION = "1.0.1"
OUT = ROOT / "dist" / f"LinkPick-v{VERSION}-portable.zip"

INCLUDE_DIRS = ["app", "bin", "docs", "licenses", "runtime", "tests", "vendor", "web"]
INCLUDE_FILES = [
    ".gitignore", "LICENSE", "README.md", "run.py", "setup.ps1", "THIRD_PARTY_NOTICES.md",
    "启动拾取.bat", "安装依赖.bat", "停止拾取.bat", "使用说明.txt", "requirements.txt",
]
EXCL_DIRS = {"__pycache__", "_scratch", "data", "dist", ".git", ".idea", ".vscode", "tools"}
EXCL_SUFFIX = {".pyc", ".pyo", ".tmp", ".part"}


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    entries: list[tuple[Path, str]] = []
    for name in INCLUDE_DIRS:
        base = ROOT / name
        if not base.is_dir():
            raise SystemExit(f"missing directory: {base}")
        for p in sorted(base.rglob("*")):
            if not p.is_file():
                continue
            rel = p.relative_to(ROOT)
            if any(part in EXCL_DIRS for part in rel.parts):
                continue
            if p.suffix.lower() in EXCL_SUFFIX or p.name in (".DS_Store", "Thumbs.db"):
                continue
            entries.append((p, "LinkPick/" + rel.as_posix()))
    for name in INCLUDE_FILES:
        p = ROOT / name
        if not p.is_file():
            raise SystemExit(f"missing file: {p}")
        entries.append((p, "LinkPick/" + name))

    t0 = time.time()
    raw = 0
    with zipfile.ZipFile(OUT, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9, allowZip64=True) as z:
        for p, arc in entries:
            z.write(p, arc)
            raw += p.stat().st_size
    sha = hashlib.sha256(OUT.read_bytes()).hexdigest()
    with zipfile.ZipFile(OUT) as z:
        bad = z.testzip()
        if bad:
            raise SystemExit(f"corrupt member in archive: {bad}")
        members = len(z.namelist())
    (OUT.parent / "SHA256SUMS.txt").write_text(f"{sha}  {OUT.name}\n", encoding="utf-8")
    print(f"created {OUT}")
    print(f"files={len(entries)} members={members} raw={raw/1048576:.1f} MB zip={OUT.stat().st_size/1048576:.1f} MB in {time.time()-t0:.1f}s")
    print(f"sha256={sha}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
