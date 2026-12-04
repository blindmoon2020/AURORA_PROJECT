"""Launcher for hosts that run a Python runtime instead of Docker.

Render's Python buildpack works from the repository root, but the package lives in aurora_v2/.
This file puts that directory on the path and starts the same audited server, so both runtimes
behave identically: `python3 main.py` here, `python3 -m aurora.web.server` inside aurora_v2/.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent / "aurora_v2"
sys.path.insert(0, str(ROOT))

from aurora.web.server import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
