"""Locate the operator-core modules for the RSI harness.

The operator core lives in ``scripts/`` as flat modules (``kda.py``,
``task_package.py``, ...), not as a package. The RSI harness is the downstream
consumer, so it adds that directory to ``sys.path`` once at import time.
"""
from __future__ import annotations

import sys
from pathlib import Path


def add_core_path() -> None:
    root = Path(__file__).resolve().parents[1]
    scripts = root / "scripts"
    for path in (root, scripts):
        if str(path) not in sys.path:
            sys.path.insert(0, str(path))


add_core_path()
