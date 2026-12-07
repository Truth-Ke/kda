"""Toolchain determinism probe for a declared source + build command.

A build is a measurement input: the same source hash and the same exact build
command must produce the same binary, or the caller must declare that it
cannot and how it handles the difference. This module performs up to N build
pairs of one declared command, observes the build manifest and artifacts after
each run, records hashes, sizes, wall times and the compiler identity, and
classifies the toolchain as `deterministic`, `nondeterministic` or
`not_tested`.

The sampling policy is explicit and recorded. A `deterministic` claim requires
at least `MIN_PAIRS` equal pairs (default 4); a conflicting pair escalates
immediately to `nondeterministic`, because one pair that disagrees proves the
toolchain is not deterministic regardless of the other pairs. Fewer than the
minimum equal pairs is `not_tested`, never a silent deterministic claim. The
build guard's idle replay and pre/post identity check remain the backstop: the
probe never weakens them.

The probe is operator-neutral and does not know family, library or shape names.
It reuses the task's own build manifest (`source_sha256`, `binary_sha256`,
`source_files`) through `build_guard.verify_build`, and it snapshots and
restores the build directory so an experiment can never silently replace a
formal artifact. A nondeterministic toolchain must declare a retry policy with
the pre/post identity check; the record keeps the declaration visible.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import shutil
import subprocess
import time
from pathlib import Path

import build_guard

SCHEMA = "kda-build-determinism/2"
SCHEMAS = ("kda-build-determinism/1", SCHEMA)
MODES = ("clean", "idle")
STATES = ("deterministic", "nondeterministic", "not_tested")
VERSION_TIMEOUT_S = 15.0
DEFAULT_PAIRS = 4
MIN_PAIRS = 4
ESCALATION = "conflict_marks_nondeterministic"


class DeterminismError(ValueError):
    """The probe inputs or the retry declaration are malformed."""


def _sha256(path: Path) -> str:
    return build_guard.sha256_file(path)


def retry_policy(max_attempts: int,
                 identity_check: str = "pre_post") -> dict:
    """Declares how a nondeterministic toolchain still yields one artifact.

    The identity check is always the pre/post manifest verification the guard
    already performs; a retry repeats the same source and command, so this is
    not hash selection.
    """
    if not isinstance(max_attempts, int) or isinstance(max_attempts, bool) \
            or max_attempts < 1:
        raise DeterminismError("retry max_attempts must be an integer >= 1")
    if identity_check != "pre_post":
        raise DeterminismError('retry identity_check must be "pre_post"')
    return {"max_attempts": max_attempts, "identity_check": identity_check}


def _valid_retry(value: object) -> bool:
    if not isinstance(value, dict):
        return False
    attempts = value.get("max_attempts")
    return (isinstance(attempts, int) and not isinstance(attempts, bool)
            and attempts >= 1
            and value.get("identity_check") == "pre_post")


def compiler_identity(name: str, *, env: dict[str, str] | None = None,
                      workspace: str | Path | None = None) -> dict:
    """Resolves the declared compiler and records its path, hash and version.

    `PATH` is the primary lookup; `<NAME>_PATH/bin/<name>` and
    `MACA_PATH/tools/cu-bridge/bin/<name>` cover the MetaX environment when
    the caller did not merge the environment first. A missing compiler is a
    recorded fact, never an exception.
    """
    if not isinstance(name, str) or not name.strip():
        raise DeterminismError("compiler name must be a non-empty string")
    env = dict(os.environ if env is None else env)
    candidates: list[Path] = []
    found = shutil.which(name, path=env.get("PATH"))
    if found:
        candidates.append(Path(found))
    for key in (f"{name.upper()}_PATH", "MACA_PATH"):
        root = env.get(key)
        if not root:
            continue
        for suffix in ("bin", "tools/cu-bridge/bin"):
            candidate = Path(root) / suffix / name
            if candidate.is_file():
                candidates.append(candidate)
    record = {"name": name, "found": False, "path": None, "sha256": None,
              "version": None, "version_output": None, "problems": []}
    if not candidates:
        record["problems"].append(f"compiler not found: {name}")
        return record
    path = candidates[0].resolve()
    record.update({"found": True, "path": str(path), "sha256": _sha256(path)})
    for flag in ("--version", "-v"):
        try:
            completed = subprocess.run(
                [str(path), flag], capture_output=True, text=True,
                timeout=VERSION_TIMEOUT_S, env=env,
                cwd=str(workspace) if workspace is not None else None)
        except (OSError, subprocess.SubprocessError):
            continue
        output = ((completed.stdout or "") + (completed.stderr or "")).strip()
        if output:
            record["version_output"] = output[:4096]
            record["version"] = output.splitlines()[0][:512]
            break
    if record["version"] is None:
        record["problems"].append(
            f"compiler version probe produced no output: {path}")
    return record


def _snapshot(directory: Path) -> list[str]:
    saved: list[str] = []
    if not directory.is_dir():
        return saved
    for path in sorted(directory.rglob("*")):
        if path.is_file():
            saved.append(str(path.relative_to(directory)))
    return saved


def _save(directory: Path, snapshot_dir: Path, relative: str) -> None:
    target = snapshot_dir / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(directory / relative, target)


def _restore(directory: Path, snapshot_dir: Path, saved: list[str]) -> list[str]:
    problems: list[str] = []
    if not directory.is_dir():
        return problems
    keep = set(saved)
    for relative in saved:
        try:
            target = directory / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(snapshot_dir / relative, target)
        except OSError as exc:
            problems.append(f"restore {relative} failed: {exc}")
    for path in sorted(directory.rglob("*")):
        if not path.is_file():
            continue
        relative = str(path.relative_to(directory))
        if relative in keep:
            continue
        try:
            path.unlink()
        except OSError as exc:
            problems.append(f"remove probe file {relative} failed: {exc}")
    return problems


def _resolve(path: str | Path, base: Path) -> Path:
    candidate = Path(path)
    if not candidate.is_absolute():
        candidate = base / candidate
    return candidate.resolve()


def _artifact_observation(path: str, base: Path, expected: str | None) -> dict:
    resolved = _resolve(path, base)
    observation = {"path": str(resolved), "exists": resolved.is_file(),
                   "size": None, "sha256": None, "matches": False,
                   "expected_sha256": expected}
    if resolved.is_file():
        observation["size"] = resolved.stat().st_size
        observation["sha256"] = _sha256(resolved)
        observation["matches"] = expected is not None and (
            observation["sha256"] == expected)
    return observation


def _run_once(label: str, command: list[str], *, workspace: Path,
              manifest: Path, artifacts: tuple[str, ...], env: dict[str, str],
              timeout: float | None, log_path: Path) -> dict:
    record: dict = {"label": label, "command": list(command),
                    "exit_code": None, "timed_out": False,
                    "duration_s": None, "log": str(log_path),
                    "manifest_sha256": None, "source_sha256": None,
                    "binary_sha256": None, "binary_size": None,
                    "artifacts": [], "verify_passed": False,
                    "problems": []}
    started = time.monotonic()
    try:
        with open(log_path, "wb") as handle:
            completed = subprocess.run(
                command, cwd=str(workspace), env=env, stdout=handle,
                stderr=subprocess.STDOUT, timeout=timeout)
        record["exit_code"] = completed.returncode
    except subprocess.TimeoutExpired:
        record["timed_out"] = True
        record["problems"].append("build timed out")
    except OSError as exc:
        record["problems"].append(f"build failed to start: {exc}")
    record["duration_s"] = round(time.monotonic() - started, 3)
    if record["exit_code"] not in (None, 0):
        record["problems"].append(f"build exited {record['exit_code']}")
    if not manifest.is_file():
        record["problems"].append(f"build manifest missing: {manifest}")
        return record
    record["manifest_sha256"] = _sha256(manifest)
    verify = build_guard.verify_build(
        workspace, manifest, artifacts, base_dir=workspace)
    record["verify"] = verify
    record["verify_passed"] = bool(verify.get("passed"))
    record["source_sha256"] = verify.get("observed_source_sha256") \
        if verify.get("observed_source_sha256") is not None \
        else verify.get("source_sha256")
    record["binary_sha256"] = verify.get("observed_binary_sha256") \
        if verify.get("observed_binary_sha256") is not None \
        else verify.get("binary_sha256")
    for artifact in artifacts:
        expected = None
        label_name = Path(artifact).name
        if label_name == "source.sha256":
            expected = verify.get("source_sha256")
        elif label_name == "binary.sha256":
            expected = verify.get("binary_sha256")
        else:
            expected = verify.get("binary_sha256")
        observation = _artifact_observation(artifact, workspace, expected)
        record["artifacts"].append(observation)
        if not observation["exists"]:
            record["problems"].append(f"artifact missing: {artifact}")
        elif not observation["matches"]:
            record["problems"].append(f"artifact does not match: {artifact}")
        if label_name not in ("source.sha256", "binary.sha256") \
                and observation["exists"]:
            record["binary_size"] = observation["size"]
    record["problems"].extend(verify.get("problems") or [])
    return record


def _positive_int(value: object, label: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 1:
        raise DeterminismError(f"{label} must be an integer >= 1")
    return value


def probe(command: list[str] | tuple[str, ...], *, workspace: str | Path,
          manifest: str | Path, build_dir: str | Path,
          artifacts: list[str] | tuple[str, ...] = (),
          mode: str = "clean", log_dir: str | Path | None = None,
          env: dict[str, str] | None = None,
          timeout: float | None = None,
          compiler: str = "cucc",
          retry: dict | None = None,
          pairs: int = DEFAULT_PAIRS,
          min_pairs: int = MIN_PAIRS) -> dict:
    """Runs up to `pairs` build pairs and classifies the toolchain.

    `clean` removes the build directory before each run; `idle` reruns over
    the existing directory (the cheap-family replay). The directory is
    snapshotted first and restored last, so the probe leaves the caller's
    build untouched. `retry` is a `retry_policy(...)` declaration; it is
    required when the result is nondeterministic. A conflicting pair stops
    the sample early: one disagreement already proves the toolchain is not
    deterministic. `confidence` is `sampled` only for a `deterministic`
    result with at least `min_pairs` equal pairs.
    """
    if not command:
        raise DeterminismError("a build command is required")
    if mode not in MODES:
        raise DeterminismError("mode must be clean or idle")
    if retry is not None and not _valid_retry(retry):
        raise DeterminismError(
            "retry must be {max_attempts >= 1, identity_check: pre_post}")
    pairs = _positive_int(pairs, "pairs")
    min_pairs = _positive_int(min_pairs, "min_pairs")
    ws = Path(workspace).resolve()
    if not ws.is_dir():
        raise DeterminismError(f"workspace is not a directory: {ws}")
    manifest_path = _resolve(manifest, ws)
    build = _resolve(build_dir, ws)
    records_dir = (Path(log_dir).resolve() if log_dir is not None
                   else build.parent / f"{build.name}_determinism")
    records_dir.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ if env is None else env)
    command = [str(part) for part in command]
    record: dict = {
        "schema": SCHEMA,
        "created_at": datetime.datetime.now(
            datetime.timezone.utc).isoformat(),
        "workspace": str(ws),
        "manifest": str(manifest_path),
        "build_dir": str(build),
        "command": command,
        "mode": mode,
        "artifacts": [str(part) for part in artifacts],
        "compiler": compiler_identity(compiler, env=env, workspace=ws),
        "retry_policy": retry,
        "sampling": {
            "pairs_requested": pairs,
            "pairs_completed": 0,
            "min_pairs": min_pairs,
            "confidence": "insufficient",
            "escalation": ESCALATION,
        },
        "builds": [],
        "pair_results": [],
        "comparison": {"source_equal": None, "binary_equal": None,
                       "size_equal": None},
        "state": None,
        "passed": False,
        "problems": [],
        "log_dir": str(records_dir),
        "snapshot_restored": False,
        "restore_problems": [],
    }
    problems: list[str] = record["problems"]
    if not record["compiler"]["found"]:
        record["state"] = "not_tested"
        problems.append("toolchain not tested: the compiler was not found")
        return record
    saved = _snapshot(build)
    snapshot_dir = records_dir / "snapshot"
    if snapshot_dir.exists():
        shutil.rmtree(snapshot_dir)
    for relative in saved:
        _save(build, snapshot_dir, relative)
    verified = True
    try:
        for index in range(1, pairs + 1):
            runs: list[dict] = []
            for half in ("first", "second"):
                if mode == "clean" and build.is_dir():
                    shutil.rmtree(build)
                label = f"pair_{index:02d}_{half}"
                run = _run_once(
                    label, command, workspace=ws, manifest=manifest_path,
                    artifacts=tuple(str(part) for part in artifacts), env=env,
                    timeout=timeout,
                    log_path=records_dir / f"{label}.log")
                record["builds"].append(run)
                runs.append(run)
                if not run["verify_passed"]:
                    problems.extend(f"{label}: {problem}"
                                    for problem in run.get("problems")
                                    or ["build verification failed"])
                    verified = False
                    break
            if not verified:
                break
            first, second = runs
            comparison = {
                "source_equal": (
                    first["source_sha256"] is not None
                    and first["source_sha256"] == second["source_sha256"]),
                "binary_equal": (
                    first["binary_sha256"] is not None
                    and first["binary_sha256"] == second["binary_sha256"]),
                "size_equal": (
                    first["binary_size"] is not None
                    and first["binary_size"] == second["binary_size"]),
            }
            equal = (comparison["source_equal"]
                     and comparison["binary_equal"]
                     and comparison["size_equal"])
            record["pair_results"].append({
                "pair": index,
                "builds": [first["label"], second["label"]],
                "source_sha256": [first["source_sha256"],
                                  second["source_sha256"]],
                "binary_sha256": [first["binary_sha256"],
                                  second["binary_sha256"]],
                "binary_size": [first["binary_size"],
                                second["binary_size"]],
                "comparison": comparison,
                "equal": equal,
            })
            record["sampling"]["pairs_completed"] = len(
                record["pair_results"])
            aggregate = record["comparison"]
            for key, value in comparison.items():
                aggregate[key] = (value if aggregate[key] is None
                                  else aggregate[key] and value)
            if not equal:
                break
    finally:
        record["restore_problems"] = _restore(build, snapshot_dir, saved)
        record["snapshot_restored"] = not record["restore_problems"]
        problems.extend(record["restore_problems"])
    completed = record["sampling"]["pairs_completed"]
    if not verified:
        record["state"] = "not_tested"
        if not problems:
            problems.append("toolchain not tested: a build did not verify")
    elif any(not pair["equal"] for pair in record["pair_results"]):
        record["state"] = "nondeterministic"
        record["sampling"]["confidence"] = "conflict"
        if retry is None:
            problems.append(
                "nondeterministic toolchain needs a declared retry policy")
    elif completed >= min_pairs:
        record["state"] = "deterministic"
        record["sampling"]["confidence"] = "sampled"
    else:
        record["state"] = "not_tested"
        problems.append(
            f"toolchain under-sampled: {completed} of at least {min_pairs} "
            f"equal pairs (requested {pairs}); a deterministic claim needs "
            f"the declared minimum")
    record["passed"] = record["state"] in ("deterministic", "nondeterministic") \
        and not problems
    return record


def write(path: str | Path, record: dict) -> Path:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n",
                      encoding="utf-8")
    return output


def load(path: str | Path) -> dict:
    """Loads a probe record and checks the small schema surface."""
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise DeterminismError("determinism record: expected an object")
    if payload.get("schema") not in SCHEMAS:
        raise DeterminismError(
            f"determinism record schema is not one of {', '.join(SCHEMAS)}")
    if payload.get("state") not in STATES:
        raise DeterminismError("determinism record has an unknown state")
    return payload


def binding(path: str | Path, record: dict) -> dict:
    """The compact record stored next to a formal build guard."""
    resolved = Path(path).resolve()
    if not resolved.is_file():
        raise DeterminismError(f"determinism record missing: {resolved}")
    return {
        "path": str(resolved),
        "sha256": _sha256(resolved),
        "schema": record.get("schema"),
        "state": record.get("state"),
        "retry_policy": record.get("retry_policy"),
        "sampling": record.get("sampling"),
        "compiler": record.get("compiler"),
    }
