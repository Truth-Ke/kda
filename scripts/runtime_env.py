"""Shared runtime plumbing for the operator CLI and stage runner.

Device visibility, clock/marker handshakes, JSON/hash helpers and the command
remainder parser. No task, campaign or RSI knowledge lives here.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Mapping

from benchmark_evidence import WINDOW_FLOOR_MS
from platforms.metax import DEVICE_ENV_KEYS

EXIT_OK = 0
EXIT_USAGE = 2
EXIT_ENV = 3
EXIT_TOOL = 4
EXIT_EVIDENCE = 5


def write_json(path: str | Path, payload: dict) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with open(target, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2)
        handle.write("\n")
    return target



def command_from_remainder(remainder: list[str]) -> list[str]:
    command = list(remainder)
    if command and command[0] == "--":
        command = command[1:]
    if not command:
        print("a target command is required after --", file=sys.stderr)
        raise SystemExit(EXIT_USAGE)
    return command



def apply_device(env: Mapping[str, str], device: int | None) -> dict[str, str]:
    """Pins both visibility variables for a child process."""
    merged = dict(env)
    if device is None:
        return merged
    for key in DEVICE_ENV_KEYS:
        merged[key] = str(device)
    return merged



@contextmanager
def device_env(device: int | None):
    """Pins the visibility variables while a backend reads os.environ."""
    if device is None:
        yield
        return
    saved = {key: os.environ.get(key) for key in DEVICE_ENV_KEYS}
    try:
        for key in DEVICE_ENV_KEYS:
            os.environ[key] = str(device)
        yield
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value



def wait_for_marker(path: str | Path, timeout: float) -> None:
    target = Path(path)
    deadline = time.monotonic() + timeout
    while not target.exists():
        if time.monotonic() >= deadline:
            raise TimeoutError(
                f"timed out after {timeout:g}s waiting for {target}")
        time.sleep(0.01)



def release_marker(path: str | Path) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.touch()



def marker_is_stale(path: str | Path, fresh_after: float | None) -> bool:
    """True when a marker exists and predates the run-scoped fresh cutoff.

    Without `--fresh-after`, any pre-existing marker is stale (the v9
    behavior). With a cutoff, a marker created after it belongs to the
    current run and is accepted: the runner may reach READY before the
    external sampler process starts, and that is not a stale marker. The
    caller records the cutoff after removing the old markers and before
    starting the runner.
    """
    target = Path(path)
    if not target.exists():
        return False
    if fresh_after is None:
        return True
    try:
        return target.stat().st_mtime < fresh_after
    except OSError:
        return True



def window_floor(value: str) -> float:
    try:
        floor = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("expected milliseconds") from exc
    if floor < WINDOW_FLOOR_MS:
        raise argparse.ArgumentTypeError(
            f"must be at least the schema floor {WINDOW_FLOOR_MS} ms")
    return floor



def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()

