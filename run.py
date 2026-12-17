#!/usr/bin/env python3
"""Convenience launcher for Grandmaster Chess Studio."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from grandmaster_chess_studio.app import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
