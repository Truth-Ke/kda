"""Attempt-scoped stage evidence.

A stage log directory keeps the latest attempt's files at its root so that
existing consumers (predecessor-evidence checks, `artifacts.json` readers)
keep working. This module preserves the earlier attempts:

- `open_attempt` moves the previous attempt's KDA-owned files into
  `<log_dir>/attempts/attempt_NNN/` before a retry can overwrite them and
  writes a marker with the current attempt number.
- `append_ledger` appends one compact JSON record per attempt to
  `<log_dir>/attempts.jsonl` (exit code, duration, declared-evidence hashes,
  benchmark-check problems).

Only the files in `ATTEMPT_FILES` are moved; task-owned files in the same
directory (manifest, hashes, runner, clock snapshots) are untouched.
"""

from __future__ import annotations

import json
import shutil
import time
from dataclasses import dataclass
from pathlib import Path

MARKER_NAME = "kda_attempt.json"
ATTEMPT_FILES = (MARKER_NAME, "command.json", "stdout.log", "stderr.log",
                 "artifacts.json", "evidence_check.json", "duel_check.json")
ATTEMPTS_DIR = "attempts"
LEDGER_NAME = "attempts.jsonl"


@dataclass(frozen=True)
class Attempt:
    """One execution of one stage in one log directory."""

    number: int
    directory: Path
    log_dir: Path


def _attempt_dirs(log_dir: Path) -> list[Path]:
    root = log_dir / ATTEMPTS_DIR
    if not root.is_dir():
        return []
    result = []
    for path in root.iterdir():
        suffix = path.name.removeprefix("attempt_")
        if path.is_dir() and path.name.startswith("attempt_") and (
                suffix.isdigit()):
            result.append(path)
    return sorted(result)


def _ledger_numbers(log_dir: Path) -> list[int]:
    ledger = log_dir / LEDGER_NAME
    if not ledger.is_file():
        return []
    numbers: list[int] = []
    try:
        text = ledger.read_text(encoding="utf-8")
    except OSError:
        return []
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        number = entry.get("attempt") if isinstance(entry, dict) else None
        if isinstance(number, int) and not isinstance(number, bool):
            numbers.append(number)
    return numbers


def _recorded_number(log_dir: Path) -> int | None:
    """Reads the attempt number from the marker, then from command.json.

    `command.json` is written by command_runner and carries the same number,
    so a log directory produced before this module existed still has a usable
    (legacy) identity through a missing marker: the caller treats it as the
    first attempt.
    """
    for name, key in ((MARKER_NAME, "attempt"), ("command.json", "attempt")):
        path = log_dir / name
        if not path.is_file():
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            continue
        if isinstance(payload, dict):
            number = payload.get(key)
            if isinstance(number, int) and not isinstance(number, bool) \
                    and number > 0:
                return number
    return None


def _archive(log_dir: Path, number: int, files: list[Path]) -> Path:
    archive = log_dir / ATTEMPTS_DIR / f"attempt_{number:03d}"
    archive.mkdir(parents=True, exist_ok=True)
    for path in files:
        shutil.move(str(path), str(archive / path.name))
    return archive


def open_attempt(log_dir: str | Path) -> Attempt:
    """Archives the previous attempt and starts the next one.

    The attempt number is one greater than every archived attempt and every
    ledger entry. If a previous run crashed before writing its ledger entry,
    its marker or command.json supplies the number; without either, the
    leftover files are archived under the next free number. This never trades
    evidence for a tidy sequence: an orphaned attempt gets its own directory
    and the new attempt moves past it.
    """
    root = Path(log_dir)
    root.mkdir(parents=True, exist_ok=True)
    existing = [root / name for name in ATTEMPT_FILES if (root / name).exists()]
    archived = [int(path.name.removeprefix("attempt_"))
                for path in _attempt_dirs(root)]
    ledgered = _ledger_numbers(root)
    known = archived + ledgered

    previous = _recorded_number(root)
    if existing and previous is None:
        # No marker or command record: the leftovers are a crashed attempt
        # that never claimed a number. Give them the next free one.
        previous = max(known, default=0) + 1
    if existing and previous is not None:
        # The declared-evidence snapshot may already have created this
        # attempt's directory; merge the stage files into the same attempt.
        _archive(root, previous, existing)
        known.append(previous)

    number = max(known, default=0) + 1
    marker = {"attempt": number, "opened_at": round(time.time(), 3)}
    (root / MARKER_NAME).write_text(
        json.dumps(marker, indent=2) + "\n", encoding="utf-8")
    return Attempt(number=number,
                   directory=root / ATTEMPTS_DIR / f"attempt_{number:03d}",
                   log_dir=root)


def append_ledger(log_dir: str | Path, entry: dict) -> Path:
    """Appends one JSON object to the stage's attempt ledger."""
    ledger = Path(log_dir) / LEDGER_NAME
    ledger.parent.mkdir(parents=True, exist_ok=True)
    with open(ledger, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, sort_keys=True) + "\n")
    return ledger


def append_ledger_file(path: str | Path, entry: dict) -> Path:
    """Appends one JSON object to a harness-owned external ledger file.

    The external ledger is deliberately outside the task workspace; KDA opens
    it in append mode and never truncates it.
    """
    ledger = Path(path)
    ledger.parent.mkdir(parents=True, exist_ok=True)
    with open(ledger, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, sort_keys=True) + "\n")
    return ledger
