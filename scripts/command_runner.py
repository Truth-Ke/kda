"""Shared command execution for Task Contract stages.

The runner records what was executed, not what it means: command, working
directory, stdout, stderr, exit code and duration. Stage semantics stay in the
task contract.
"""

from __future__ import annotations

import json
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Sequence


@dataclass(frozen=True)
class CommandResult:
    stage: str
    command: tuple[str, ...]
    exit_code: int
    duration_s: float
    timed_out: bool
    log_dir: Path
    started_at: float


def run_command(command: Sequence[str],
                *,
                stage: str,
                log_dir: str | Path,
                env: Mapping[str, str] | None = None,
                timeout: float | None = None,
                cwd: str | Path | None = None,
                attempt: int = 1) -> CommandResult:
    """Runs one stage command and writes its evidence into log_dir.

    The command is executed without a shell so quoting cannot silently change
    the recorded argument list. Exit code 127 means the executable was not
    found; 124 means the timeout fired. `attempt` identifies the execution
    within a retried stage; the attempt ledger owns the history, and this
    record carries the number so an archived command.json stays attributable.
    """
    if not command:
        raise ValueError("empty command")
    log_path = Path(log_dir)
    log_path.mkdir(parents=True, exist_ok=True)

    started = time.time()
    timed_out = False
    try:
        proc = subprocess.run(list(command), cwd=cwd,
                              env=dict(env) if env is not None else None,
                              capture_output=True, text=True, timeout=timeout)
        exit_code, stdout, stderr = proc.returncode, proc.stdout, proc.stderr
    except FileNotFoundError as exc:
        exit_code, stdout, stderr = 127, "", str(exc)
    except subprocess.TimeoutExpired as exc:
        exit_code, timed_out = 124, True
        stdout, stderr = exc.stdout, exc.stderr
    duration = time.time() - started
    if isinstance(stdout, bytes):
        stdout = stdout.decode("utf-8", errors="replace")
    if isinstance(stderr, bytes):
        stderr = stderr.decode("utf-8", errors="replace")

    (log_path / "stdout.log").write_text(stdout or "", encoding="utf-8")
    (log_path / "stderr.log").write_text(stderr or "", encoding="utf-8")
    record = {
        "stage": stage,
        "attempt": attempt,
        "command": list(command),
        "cwd": str(Path(cwd).resolve()) if cwd is not None else str(Path.cwd()),
        "exit_code": exit_code,
        "duration_s": round(duration, 3),
        "timed_out": timed_out,
        "started_at": round(started, 3),
        "ended_at": round(started + duration, 3),
    }
    with open(log_path / "command.json", "w", encoding="utf-8") as handle:
        json.dump(record, handle, indent=2)
        handle.write("\n")
    return CommandResult(stage=stage, command=tuple(command), exit_code=exit_code,
                         duration_s=round(duration, 3), timed_out=timed_out,
                         log_dir=log_path, started_at=started)
