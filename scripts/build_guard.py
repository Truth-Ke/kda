"""Build-concurrency and reproducibility guard for formal build stages.

A build is a formal measurement input: if another compiler is running while it
compiles, the produced binary may differ from an idle build without any source
change (the v18 mctlass outlier). This module checks the build environment
before the build, verifies the declared source/binary identities after it, and
can re-run the same build command once in an idle window to prove that the
binary is reproducible.

The guard is operator-neutral: it knows compiler and build-driver process
names, not operators, libraries, shapes or tools. It reuses the task's own
build manifest (`source_sha256`, `binary_sha256`, `source_files`) instead of
recomputing a task-specific identity.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import time
from pathlib import Path

SCHEMA = "kda-build-guard/1"

# MetaX toolchain drivers: any live one can race a build on the same machine.
TOOLCHAIN_NAMES = frozenset({
    "cucc", "mxcc", "mccc", "mcc", "mcld", "mcobjcopy",
})
# Generic compilers and build drivers count only inside the guarded workspace.
WORKSPACE_NAMES = frozenset({
    "make", "gmake", "ninja", "cmake", "ctest", "ld", "ld.lld",
    "gcc", "g++", "cc1", "cc1plus", "clang", "clang++",
})
POLL_SECONDS = 0.5


class BuildGuardError(ValueError):
    """The guard inputs are malformed or a required artifact is missing."""


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _is_hex64(value: object) -> bool:
    return (isinstance(value, str) and len(value) == 64
            and all(ch in "0123456789abcdef" for ch in value))


def ancestor_pids() -> set[int]:
    """The current process and its ancestors never guard their own build."""
    pids: set[int] = set()
    pid = os.getpid()
    while pid > 1 and pid not in pids:
        pids.add(pid)
        try:
            stat = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8")
        except OSError:
            break
        # The comm field may contain spaces and parentheses; ppid follows the
        # last ')'. Everything after it is space-separated, ppid first.
        fields = stat[stat.rfind(")") + 2:].split()
        try:
            pid = int(fields[1])
        except (IndexError, ValueError):
            break
    return pids


def _read_process(proc: Path, pid: int, workspace: Path) -> dict | None:
    try:
        stat = (proc / "stat").read_text(encoding="utf-8")
        # state is the first field after the parenthesized comm.
        state = stat[stat.rfind(")") + 2:].split()[0]
        comm = (proc / "comm").read_text(encoding="utf-8").strip()
    except (OSError, IndexError):
        return None
    if state == "Z":
        return None
    try:
        argv = (proc / "cmdline").read_bytes().split(b"\0")
        command = " ".join(part.decode("utf-8", "replace")
                           for part in argv if part)[:1024]
    except OSError:
        command = ""
    try:
        cwd = os.readlink(proc / "cwd")
    except OSError:
        cwd = ""
    same_workspace = False
    if cwd:
        try:
            same_workspace = Path(cwd).resolve() == workspace or (
                Path(cwd).resolve().is_relative_to(workspace))
        except OSError:
            same_workspace = False
    if not same_workspace and command:
        same_workspace = str(workspace) in command
    return {"pid": pid, "comm": comm, "cmdline": command, "cwd": cwd,
            "same_workspace": same_workspace}


def scan_compilers(workspace: str | Path, *, proc_root: str | Path = "/proc",
                   exclude_pids: set[int] | frozenset[int] = ()) -> dict:
    """Lists live processes that could race a build in `workspace`.

    `toolchain` holds every live MetaX compiler driver; `workspace_builds`
    holds generic compilers/build drivers whose working directory or command
    line names the workspace. Both lists are contention; the split keeps the
    record precise about why. A process in `exclude_pids` is never listed.
    """
    root = Path(proc_root)
    ws = Path(workspace).resolve()
    if not root.is_dir():
        raise BuildGuardError(f"process root is not a directory: {root}")
    toolchain: list[dict] = []
    workspace_builds: list[dict] = []
    scanned = 0
    for entry in root.iterdir():
        if not entry.name.isdigit():
            continue
        pid = int(entry.name)
        if pid in exclude_pids:
            continue
        scanned += 1
        process = _read_process(entry, pid, ws)
        if process is None:
            continue
        comm = process["comm"]
        if comm in TOOLCHAIN_NAMES:
            toolchain.append(process)
        elif comm in WORKSPACE_NAMES and process["same_workspace"]:
            workspace_builds.append(process)
    return {
        "proc_root": str(root),
        "workspace": str(ws),
        "scanned_processes": scanned,
        "toolchain": sorted(toolchain, key=lambda item: item["pid"]),
        "workspace_builds": sorted(workspace_builds,
                                   key=lambda item: item["pid"]),
        "clear": not toolchain and not workspace_builds,
    }


def wait_for_idle(workspace: str | Path, *, wait_seconds: float,
                  poll_seconds: float = POLL_SECONDS,
                  proc_root: str | Path = "/proc",
                  exclude_pids: set[int] | frozenset[int] = ()) -> dict:
    """Returns the first clear scan, or the last scan after the deadline."""
    if wait_seconds < 0:
        raise BuildGuardError("wait_seconds must be non-negative")
    started = time.monotonic()
    while True:
        scan = scan_compilers(workspace, proc_root=proc_root,
                              exclude_pids=exclude_pids)
        scan["waited_s"] = round(time.monotonic() - started, 3)
        if scan["clear"]:
            return scan
        remaining = wait_seconds - (time.monotonic() - started)
        if remaining <= 0:
            return scan
        time.sleep(min(poll_seconds, remaining))


def _hash_observation(path: Path, expected: str, label: str) -> dict:
    record = {"label": label, "path": str(path), "expected_sha256": expected,
              "exists": path.is_file(), "actual_sha256": None,
              "matches": False}
    if path.is_file():
        record["actual_sha256"] = sha256_file(path)
        record["matches"] = record["actual_sha256"] == expected
    return record


def _read_hash_file(path: Path) -> str | None:
    try:
        text = path.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return None
    token = text.split()[0] if text else ""
    return token if _is_hex64(token) else None


def verify_build(workspace: str | Path, manifest_path: str | Path,
                 artifacts: list[str] | tuple[str, ...] = (),
                 base_dir: str | Path | None = None) -> dict:
    """Verifies a build's declared source/binary identity.

    The manifest's `source_sha256`/`binary_sha256` are the declaration. A
    declared `source.sha256`/`binary.sha256` artifact must carry the same
    value; every other declared artifact must hash to the binary value (the
    runner is the binary); every manifest `source_files` entry must match the
    workspace file. Relative artifact paths resolve against `base_dir`
    (default: the workspace).
    """
    ws = Path(workspace).resolve()
    manifest_file = Path(manifest_path)
    if not manifest_file.is_absolute():
        manifest_file = ws / manifest_file
    manifest_file = manifest_file.resolve()
    record: dict = {
        "manifest": str(manifest_file),
        "manifest_sha256": None,
        "source_sha256": None,
        "binary_sha256": None,
        "observed_source_sha256": None,
        "observed_binary_sha256": None,
        "artifacts": [],
        "source_files": [],
        "passed": False,
        "problems": [],
    }
    problems: list[str] = record["problems"]
    if not manifest_file.is_file():
        problems.append(f"build manifest missing: {manifest_file}")
        return record
    record["manifest_sha256"] = sha256_file(manifest_file)
    try:
        manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        problems.append(f"build manifest unreadable: {exc}")
        return record
    if not isinstance(manifest, dict):
        problems.append("build manifest: expected an object")
        return record
    source = manifest.get("source_sha256")
    binary = manifest.get("binary_sha256")
    record["source_sha256"] = source
    record["binary_sha256"] = binary
    for key, value in (("source_sha256", source), ("binary_sha256", binary)):
        if not _is_hex64(value):
            problems.append(f"manifest {key} is not 64 lowercase hex")
    files = manifest.get("source_files")
    if files is not None:
        if isinstance(files, list):
            entries = []
            for item in files:
                if (not isinstance(item, dict)
                        or not isinstance(item.get("path"), str)
                        or not isinstance(item.get("sha256"), str)):
                    entries = None
                    break
                entries.append((item["path"], item["sha256"]))
            if not entries:
                problems.append(
                    "manifest source_files must be a non-empty path/sha256 list")
                files = None
            else:
                files = dict(entries)
        if files is not None and not isinstance(files, dict):
            problems.append("manifest source_files must be an object or list")
        elif files is not None and not files:
            problems.append("manifest source_files must be a non-empty object")
        elif files is not None:
            for relative, expected in sorted(files.items()):
                path = (ws / relative).resolve()
                if not path.is_relative_to(ws):
                    problems.append(f"source file escapes workspace: {relative}")
                    continue
                observation = _hash_observation(path, expected, relative)
                record["source_files"].append(observation)
                if not observation["exists"]:
                    problems.append(f"source file missing: {relative}")
                elif not observation["matches"]:
                    problems.append(f"source file changed: {relative}")
    base = Path(base_dir).resolve() if base_dir is not None else ws
    for raw in artifacts:
        path = Path(raw)
        if not path.is_absolute():
            path = base / path
        path = path.resolve()
        label = path.name
        if label == "source.sha256":
            declared = _read_hash_file(path)
            observation = {"label": label, "path": str(path),
                           "declared_sha256": declared,
                           "expected_sha256": source,
                           "matches": declared is not None
                           and declared == source}
            record["observed_source_sha256"] = declared
        elif label == "binary.sha256":
            declared = _read_hash_file(path)
            observation = {"label": label, "path": str(path),
                           "declared_sha256": declared,
                           "expected_sha256": binary,
                           "matches": declared is not None
                           and declared == binary}
            record["observed_binary_sha256"] = declared
        else:
            observation = _hash_observation(path, binary or "", label)
            record["observed_binary_sha256"] = observation["actual_sha256"]
        record["artifacts"].append(observation)
        if not observation["matches"]:
            problems.append(f"artifact {label} does not match the manifest")
    record["passed"] = not problems
    return record


def _snapshot(directory: Path, snapshot_dir: Path,
              exclude: Path) -> list[str]:
    """Copies every regular file under `directory` and returns their paths."""
    saved: list[str] = []
    if not directory.is_dir():
        return saved
    for path in sorted(directory.rglob("*")):
        if not path.is_file() or path.is_relative_to(exclude):
            continue
        relative = path.relative_to(directory)
        target = snapshot_dir / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
        saved.append(str(relative))
    return saved


def _restore(directory: Path, snapshot_dir: Path, saved: list[str],
             exclude: Path) -> list[str]:
    """Restores the snapshot and removes files the rebuild created."""
    problems: list[str] = []
    for relative in saved:
        target = directory / relative
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(snapshot_dir / relative, target)
        except OSError as exc:
            problems.append(f"restore {relative} failed: {exc}")
    keep = set(saved)
    for path in sorted(directory.rglob("*")):
        if not path.is_file() or path.is_relative_to(exclude):
            continue
        relative = str(path.relative_to(directory))
        if relative in keep:
            continue
        try:
            path.unlink()
        except OSError as exc:
            problems.append(f"remove rebuilt file {relative} failed: {exc}")
    return problems


def idle_rebuild(command: list[str], *, workspace: str | Path,
                 build_dir: str | Path, manifest_path: str | Path,
                 artifacts: list[str] | tuple[str, ...],
                 base_dir: str | Path | None = None,
                 env: dict[str, str] | None = None,
                 log_path: str | Path | None = None,
                 timeout: float | None = None) -> dict:
    """Re-runs the build once and requires the same source/binary hashes.

    The build directory is snapshotted before the rebuild and restored after
    it, so a mismatching rebuild can never silently replace the formal
    artifact the declared hashes describe. The rebuild's combined output goes
    to `log_path` (default: `<build_dir>/../build_guard/rebuild.log`).
    """
    ws = Path(workspace).resolve()
    build = Path(build_dir).resolve()
    guard_dir = build / "build_guard"
    guard_dir.mkdir(parents=True, exist_ok=True)
    log_file = Path(log_path) if log_path else guard_dir / "rebuild.log"
    log_file.parent.mkdir(parents=True, exist_ok=True)
    snapshot = guard_dir / "formal"
    if snapshot.exists():
        shutil.rmtree(snapshot)
    saved = _snapshot(build, snapshot, guard_dir)
    record: dict = {
        "command": list(command),
        "exit_code": None,
        "timed_out": False,
        "duration_s": None,
        "snapshot_files": saved,
        "restored": False,
        "restore_problems": [],
        "verify": None,
        "expected_source_sha256": None,
        "expected_binary_sha256": None,
        "rebuilt_source_sha256": None,
        "rebuilt_binary_sha256": None,
        "matched": False,
        "problems": [],
    }
    before = verify_build(ws, manifest_path, artifacts, base_dir)
    record["expected_source_sha256"] = before.get("source_sha256")
    record["expected_binary_sha256"] = before.get("binary_sha256")
    if not before["passed"]:
        record["verify"] = before
        record["problems"].extend(
            f"formal build failed its own check: {problem}"
            for problem in before["problems"])
    started = time.monotonic()
    try:
        with open(log_file, "wb") as handle:
            completed = subprocess.run(
                command, cwd=str(ws), env=env, stdout=handle,
                stderr=subprocess.STDOUT, timeout=timeout)
        record["exit_code"] = completed.returncode
    except subprocess.TimeoutExpired:
        record["timed_out"] = True
        record["problems"].append("rebuild timed out")
    except OSError as exc:
        record["problems"].append(f"rebuild failed to start: {exc}")
    record["duration_s"] = round(time.monotonic() - started, 3)
    after = verify_build(ws, manifest_path, artifacts, base_dir)
    record["verify"] = after
    record["rebuilt_source_sha256"] = after.get("observed_source_sha256")
    record["rebuilt_binary_sha256"] = after.get("observed_binary_sha256")
    if record["exit_code"] not in (None, 0):
        record["problems"].append(
            f"rebuild exited {record['exit_code']}")
    if not after["passed"]:
        record["problems"].extend(after["problems"])
    if record["expected_source_sha256"] != record["rebuilt_source_sha256"]:
        record["problems"].append("rebuild source hash differs")
    if record["expected_binary_sha256"] != record["rebuilt_binary_sha256"]:
        record["problems"].append("rebuild binary hash differs")
    record["restore_problems"] = _restore(build, snapshot, saved, guard_dir)
    record["restored"] = not record["restore_problems"]
    record["problems"].extend(record["restore_problems"])
    record["matched"] = not record["problems"]
    record["passed"] = record["matched"]
    return record


REPLAY_MODES = ("required", "optional", "not_required")
DETERMINISM_STATES = ("deterministic", "nondeterministic", "not_tested")


def _valid_retry_policy(value: object) -> bool:
    if not isinstance(value, dict):
        return False
    attempts = value.get("max_attempts")
    return (isinstance(attempts, int) and not isinstance(attempts, bool)
            and attempts >= 1
            and value.get("identity_check") == "pre_post")


def check_determinism(determinism: object, replay: dict | None) -> list[str]:
    """Checks the probe binding carried by a formal build guard.

    A `not_required` replay may only stand on a nondeterministic toolchain
    record with a declared retry policy; a deterministic or untested record
    cannot excuse the replay. The binding is a compact copy of the probe, so
    this check is cheap and the full record stays addressable by path/hash.
    """
    problems: list[str] = []
    state = None
    if determinism is not None:
        if not isinstance(determinism, dict):
            problems.append("determinism binding must be an object")
        else:
            if not isinstance(determinism.get("path"), str) or not \
                    determinism.get("path"):
                problems.append("determinism binding path is required")
            sha = determinism.get("sha256")
            if not _is_hex64(sha):
                problems.append(
                    "determinism binding sha256 is not 64 lowercase hex")
            state = determinism.get("state")
            if state not in DETERMINISM_STATES:
                problems.append("determinism binding state is unknown")
            if state == "nondeterministic" and not _valid_retry_policy(
                    determinism.get("retry_policy")):
                problems.append(
                    "nondeterministic toolchain needs a retry policy with "
                    "max_attempts and identity_check pre_post")
            if state == "not_tested":
                problems.append("determinism probe is not_tested")
    mode = replay.get("mode") if isinstance(replay, dict) else None
    if mode == "not_required":
        if determinism is None:
            problems.append(
                "a not_required replay requires a determinism probe record")
        elif state != "nondeterministic":
            problems.append(
                "a not_required replay requires a nondeterministic toolchain")
    return problems


def replay_policy(mode: str, reason: str | None = None) -> dict:
    """Declares why a guarded build did or did not replay.

    A lineage arm must replay when the caller's replay policy requires it. A helper
    build that is not a lineage arm may declare `not_required` with a reason;
    the record keeps the choice visible instead of silently skipping it.
    """
    if mode not in REPLAY_MODES:
        raise BuildGuardError(
            "replay mode must be required/optional/not_required")
    if mode == "not_required":
        if not isinstance(reason, str) or not reason.strip():
            raise BuildGuardError(
                "a not_required replay needs a non-empty reason")
        return {"mode": mode, "reason": reason.strip()}
    if reason is not None:
        raise BuildGuardError("a reason applies only to not_required")
    return {"mode": mode, "reason": None}


def combine(phases: dict[str, dict], *, workspace: str | Path,
            command: list[str] | tuple[str, ...],
            started_at: float | None = None,
            replay: dict | None = None,
            determinism: dict | None = None) -> dict:
    """Builds the single guard record written next to the build evidence."""
    problems: list[str] = []
    for name, phase in phases.items():
        if not isinstance(phase, dict):
            problems.append(f"phase {name} is missing")
            continue
        for problem in phase.get("problems") or []:
            problems.append(f"{name}: {problem}")
        if phase.get("passed") is False or phase.get("clear") is False:
            if not phase.get("problems"):
                problems.append(f"{name}: failed")
    if replay is None:
        replay = {"mode": "optional", "reason": None}
    elif not isinstance(replay, dict) or replay.get("mode") not in REPLAY_MODES:
        problems.append("replay policy is malformed")
    problems.extend(check_determinism(determinism, replay))
    return {
        "schema": SCHEMA,
        "workspace": str(Path(workspace).resolve()),
        "command": list(command),
        "started_at": round(started_at, 3) if started_at else None,
        "ended_at": round(time.time(), 3),
        "replay": replay,
        "determinism": determinism,
        "phases": phases,
        "passed": not problems,
        "problems": problems,
    }
