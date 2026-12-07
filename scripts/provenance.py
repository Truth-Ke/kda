"""Run-scoped provenance for the attempt ledger.

An attempt record answers "which agent, prompt, tool and evaluator produced
this measurement?". The commit names the KDA checkout; the content hashes pin
the actual files, so a dirty worktree is still attributable. The probe
environment snapshot is bound by path and hash, with the compact fields the
A/B comparison needs (chip, device, SDK, compiler, driver, torch).

Provenance is observation, not a gate: a missing file or a failed git command
becomes an `errors` entry and a `missing` marker in the combined hash, never a
stage failure. The KDA-side evaluator is the benchmark checker plus the
clock/window gate; a task may add its reference or timer files with the
wrapper's `--evaluator-file` option, and those contents join the same hash.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from typing import Sequence

PROMPT_FILES = ("prompts/task-workspace.md", "prompts/basic-flow.md")
def _tool_files(root: Path) -> tuple[str, ...]:
    """Every tracked operator, platform and RSI module.

    The set is discovered, not hand-written: a fixed list is how v21 lost
    `campaign_evidence.py` from the freeze tool hash. Git-tracked files only,
    so an untracked scratch file cannot enter the freeze tool hash while
    `checkout_state` still reports the checkout clean.
    """
    try:
        listed = subprocess.check_output(
            ["git", "-C", str(root), "ls-files", "--",
             "scripts", "platforms", "rsi"],
            text=True, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.CalledProcessError):
        listed = ""
    files = [line for line in listed.splitlines()
             if line.endswith(".py") and line.count("/") == 1
             and line.split("/")[0] in {"scripts", "platforms", "rsi"}]
    if not files:
        for pattern in ("scripts/*.py", "platforms/*.py", "rsi/*.py"):
            files.extend(str(path.relative_to(root))
                         for path in sorted(root.glob(pattern)))
    return tuple(sorted(set(files)))


TOOL_FILES = _tool_files(Path(__file__).resolve().parents[1])
EVALUATOR_FILES = ("scripts/benchmark_evidence.py", "scripts/build_guard.py",
                   "rsi/campaign.py", "scripts/duel_evidence.py",
                   "scripts/kda.py", "rsi/paired_stats.py",
                   "scripts/runtime_env.py", "scripts/stage_runner.py",
                   "scripts/task_package.py")
GIT_TIMEOUT_S = 10.0


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _combined_hash(root: Path, relative_files: Sequence[str],
                   extra_files: Sequence[str] = (),
                   base_dir: Path | None = None) -> tuple[str, list[str]]:
    """Hashes the content of a named file set; missing files stay visible.

    The digest covers `relative:content_sha256` lines sorted by name, so the
    order of the declarations does not change the hash and a missing file
    changes it to `relative:missing` while adding a precise error.
    """
    entries: list[str] = []
    errors: list[str] = []
    for name in relative_files:
        path = root / name
        if path.is_file():
            entries.append(f"{name}:{_sha256(path)}")
        else:
            entries.append(f"{name}:missing")
            errors.append(f"missing provenance file: {name}")
    for raw in extra_files:
        path = Path(raw)
        if not path.is_absolute() and base_dir is not None:
            path = base_dir / path
        display = str(raw)
        if path.is_file():
            entries.append(f"{display}:{_sha256(path)}")
        else:
            entries.append(f"{display}:missing")
            errors.append(f"missing evaluator file: {raw}")
    digest = hashlib.sha256(
        "\n".join(sorted(entries)).encode("utf-8")).hexdigest()
    return digest, errors


def _git_state(root: Path) -> tuple[str | None, bool | None, list[str]]:
    """Returns (commit, dirty, errors) for the KDA checkout.

    `dirty` ignores untracked files: an untracked scratch file does not change
    the recorded tool or prompt content, while a modified tracked file does.
    """
    try:
        commit = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "HEAD"],
            capture_output=True, text=True, timeout=GIT_TIMEOUT_S)
    except (OSError, subprocess.SubprocessError) as exc:
        return None, None, [f"git rev-parse failed: {type(exc).__name__}: {exc}"]
    if commit.returncode != 0:
        detail = commit.stderr.strip() or f"exit {commit.returncode}"
        return None, None, [f"git rev-parse failed: {detail}"]
    value = commit.stdout.strip()
    if len(value) != 40 or any(ch not in "0123456789abcdef" for ch in value):
        return None, None, [f"git rev-parse returned an invalid commit: {value!r}"]
    try:
        status = subprocess.run(
            ["git", "-C", str(root), "status", "--porcelain",
             "--untracked-files=no"],
            capture_output=True, text=True, timeout=GIT_TIMEOUT_S)
    except (OSError, subprocess.SubprocessError) as exc:
        return value, None, [f"git status failed: {type(exc).__name__}: {exc}"]
    if status.returncode != 0:
        detail = status.stderr.strip() or f"exit {status.returncode}"
        return value, None, [f"git status failed: {detail}"]
    return value, bool(status.stdout.strip()), []


def _environment(log_dir: str | Path | None
                 ) -> tuple[str | None, dict | None, list[str]]:
    """Finds and hashes the probe snapshot next to the run directory.

    The template keeps `runs/<run_id>/environment.json` or the shared
    `runs/run_000/environment.json`. The stage log directory is
    `runs/<run_id>/<stage>`, so its parent is the run directory and its
    grandparent holds `run_000`. A missing or malformed snapshot is recorded,
    not fatal.
    """
    if log_dir is None:
        return None, None, []
    run_root = Path(log_dir).resolve().parent
    for path in (run_root / "environment.json",
                 run_root.parent / "run_000" / "environment.json"):
        if not path.is_file():
            continue
        digest = _sha256(path)
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            return digest, None, [
                f"malformed environment snapshot {path}: "
                f"{type(exc).__name__}: {exc}"
            ]
        if not isinstance(payload, dict):
            return digest, None, [
                f"malformed environment snapshot {path}: expected an object"]
        versions = payload.get("versions") or {}
        selected = payload.get("selected_device") or {}
        environment = {
            "snapshot": str(path),
            "chip": payload.get("chip"),
            "device_count": payload.get("device_count"),
            "sdk_version": payload.get("sdk_version"),
            "compiler_version": payload.get("compiler_version"),
            "driver": versions.get("kmd"),
            "torch": versions.get("torch"),
            "selected_device": {
                key: selected.get(key)
                for key in ("index", "pci_bus_id", "visibility", "uuid")
            },
        }
        return digest, environment, []
    return None, None, []


def tool_hashes(root: str | Path) -> dict:
    """Returns the combined tool hash and each tool file's content hash.

    This is the same digest `collect` records as `tool_sha256`; the per-file
    map lets a caller report exactly which tool changed. A missing file is
    `None` in the map and named in `errors`.
    """
    root_path = Path(root).resolve()
    files: dict[str, str] = {}
    errors: list[str] = []
    for name in TOOL_FILES:
        path = root_path / name
        if path.is_file():
            files[name] = _sha256(path)
        else:
            errors.append(f"missing provenance file: {name}")
    digest, _ = _combined_hash(root_path, TOOL_FILES)
    return {"sha256": digest, "files": files, "errors": errors}


def checkout_state(root: str | Path) -> dict:
    """Returns the checkout commit, tracked-dirty flag and errors."""
    commit, dirty, errors = _git_state(Path(root).resolve())
    return {"commit": commit, "dirty": dirty, "errors": errors}


def collect(root: str | Path, *,
            log_dir: str | Path | None = None,
            evaluator_files: Sequence[str] = (),
            base_dir: str | Path | None = None) -> dict:
    """Collects the provenance of one attempt.

    `root` is the KDA checkout. `evaluator_files` are task-side reference or
    timer paths, resolved against `base_dir` when relative and included in
    `evaluator_sha256` with their display spelling. The result is a JSON-safe
    dictionary; it never raises for a missing file.
    """
    root_path = Path(root).resolve()
    base = Path(base_dir).resolve() if base_dir is not None else None
    prompt_sha, prompt_errors = _combined_hash(root_path, PROMPT_FILES)
    tool_sha, tool_errors = _combined_hash(root_path, TOOL_FILES)
    evaluator_sha, evaluator_errors = _combined_hash(
        root_path, EVALUATOR_FILES, evaluator_files, base)
    commit, dirty, git_errors = _git_state(root_path)
    environment_sha, environment, env_errors = _environment(log_dir)
    return {
        "agent_commit": commit,
        "agent_dirty": dirty,
        "prompt_sha256": prompt_sha,
        "tool_sha256": tool_sha,
        "evaluator_sha256": evaluator_sha,
        "prompt_files": list(PROMPT_FILES),
        "tool_files": list(TOOL_FILES),
        "evaluator_files": [*EVALUATOR_FILES, *evaluator_files],
        "environment_sha256": environment_sha,
        "environment": environment,
        "errors": [*prompt_errors, *tool_errors, *evaluator_errors,
                   *git_errors, *env_errors],
    }
