#!/usr/bin/env python3
"""拾取 LinkPick launcher."""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
for p in (ROOT, ROOT / "vendor"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from app.server import main  # noqa: E402

if __name__ == "__main__":
    if "--check" in sys.argv[1:]:
        import json

        from app import config

        engines = config.get_engines(refresh=True)
        print(json.dumps({
            "ready": bool(engines.get("ready")),
            "engines": {k: {"available": v.get("available"), "version": v.get("version")} for k, v in engines.items() if isinstance(v, dict)},
        }, ensure_ascii=False, indent=2))
        raise SystemExit(0 if engines.get("ready") else 1)
    raise SystemExit(main())
