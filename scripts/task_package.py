"""Harness-owned task package and workspace boundary for evaluator isolation.

A package lives outside the task workspace and owns the read-only task
contract and evaluator: `task.yaml`, the reference, validate/benchmark
scripts, tolerances/negatives and an optional held-out workload file. The task
agent writes only its kernel/build sources and run records. KDA verifies the
package hashes, exposes the package path to the stage, and can reject a
workspace file change outside a mechanical allowlist.

The module is intentionally free of task-specific knowledge: it validates the
package manifest, reads the frozen contract and hashes files.
"""
from __future__ import annotations

import fnmatch
import hashlib
import json
from pathlib import Path
from typing import Any, Iterable

import yaml

from duel_evidence import PER_SHAPE_FLOOR_RULE

DEFAULT_ALLOWLIST = (
    "src/",
    "scripts/build.sh",
    "runs/",
    "docs/",
    "candidates.jsonl",
    "benchmark.csv",
    "STATUS.md",
    "KDA_ISSUES.md",
)


class PackageError(ValueError):
    """The task package is missing, malformed, or outside its boundary."""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _require_text(payload: dict, key: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value.strip():
        raise PackageError(f"package.json: {key} must be a non-empty string")
    return value


def _check_hash(path: Path, expected: Any, label: str) -> None:
    if not isinstance(expected, str) or len(expected) != 64:
        raise PackageError(f"package.json: {label} must be a 64-char sha256")
    if not path.is_file():
        raise PackageError(f"package file missing: {label} ({path})")
    actual = _sha256(path)
    if actual != expected:
        raise PackageError(
            f"package file changed: {label}: {actual} != {expected}")


def _allowed(relative: str, allowlist: Iterable[str]) -> bool:
    relative = relative.replace("\\", "/").lstrip("./")
    for pattern in allowlist:
        pattern = str(pattern).replace("\\", "/").lstrip("./")
        if pattern.endswith("/"):
            if relative == pattern[:-1] or relative.startswith(pattern):
                return True
        elif fnmatch.fnmatch(relative, pattern):
            return True
    return False


def load(path: str | Path, workspace: str | Path) -> dict:
    """Loads and verifies a package; returns its frozen contract.

    Raises PackageError for a missing/invalid manifest, a hash mismatch, a
    package inside the workspace, or missing task/held-out files.
    """
    package = Path(path).resolve()
    ws = Path(workspace).resolve()
    if not package.is_dir():
        raise PackageError(f"task package is not a directory: {package}")
    if package == ws or package.is_relative_to(ws):
        raise PackageError(
            f"task package must be outside the task workspace: {package}")
    manifest_path = package / "package.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise PackageError(f"package.json unreadable: {exc}") from exc
    if not isinstance(manifest, dict):
        raise PackageError("package.json: expected an object")
    manifest_sha256 = _sha256(manifest_path)
    package_id = _require_text(manifest, "package_id")
    task_name = _require_text(manifest, "task_yaml")
    task_path = (package / task_name).resolve()
    if not task_path.is_relative_to(package):
        raise PackageError("package.json: task_yaml escapes the package")
    _check_hash(task_path, manifest.get("task_yaml_sha256"), task_name)
    try:
        task = yaml.safe_load(task_path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise PackageError(f"task.yaml unreadable: {exc}") from exc
    if not isinstance(task, dict):
        raise PackageError("task.yaml: expected an object")
    frozen = (task.get("benchmark") or {}).get("ab_frozen")
    if not isinstance(frozen, dict):
        raise PackageError("task.yaml: benchmark.ab_frozen missing")
    for key in ("abba_groups", "burst_target_ms", "window_floor_ms"):
        value = frozen.get(key)
        if not isinstance(value, (int, float)) or isinstance(value, bool) or value <= 0:
            raise PackageError(
                f"task.yaml: benchmark.ab_frozen.{key} must be positive")
    workloads = (task.get("kernel") or {}).get("workloads")
    if not isinstance(workloads, list) or not workloads:
        raise PackageError("task.yaml: kernel.workloads missing")
    names = []
    thresholds = {}
    for workload in workloads:
        name = workload.get("name") if isinstance(workload, dict) else None
        if not isinstance(name, str) or not name:
            raise PackageError("task.yaml: every workload needs a name")
        names.append(name)
        threshold = (frozen.get("aa_thresholds_pct") or {}).get(name)
        if not isinstance(threshold, (int, float)) or isinstance(threshold, bool):
            raise PackageError(
                f"task.yaml: no numeric A/A threshold for workload {name}")
        thresholds[name] = threshold
    evaluator_raw = manifest.get("evaluator_files")
    if not isinstance(evaluator_raw, dict) or not evaluator_raw:
        raise PackageError("package.json: evaluator_files must be an object")
    evaluator_files = []
    for relative, expected in evaluator_raw.items():
        if not isinstance(relative, str) or not relative:
            raise PackageError("package.json: evaluator_files keys must be paths")
        file_path = (package / relative).resolve()
        if not file_path.is_relative_to(package):
            raise PackageError(
                f"package.json: evaluator file escapes package: {relative}")
        _check_hash(file_path, expected, relative)
        evaluator_files.append(str(file_path))
    held_out = manifest.get("held_out")
    held_out_path = None
    if held_out is not None:
        if not isinstance(held_out, str) or not held_out:
            raise PackageError("package.json: held_out must be a path")
        held_out_path = (package / held_out).resolve()
        if not held_out_path.is_relative_to(package):
            raise PackageError("package.json: held_out escapes the package")
        _check_hash(held_out_path, manifest.get("held_out_sha256"), held_out)
        try:
            held = json.loads(held_out_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise PackageError(f"held_out unreadable: {exc}") from exc
        entries = held.get("workloads") if isinstance(held, dict) else None
        if not isinstance(entries, list) or not entries:
            raise PackageError("held_out: workloads must be a non-empty list")
        for entry in entries:
            name = entry.get("name") if isinstance(entry, dict) else None
            threshold = (entry.get("aa_threshold_pct")
                         if isinstance(entry, dict) else None)
            if not isinstance(name, str) or not name:
                raise PackageError("held_out: every workload needs a name")
            if not isinstance(threshold, (int, float)) or isinstance(
                    threshold, bool):
                raise PackageError(
                    f"held_out: no numeric A/A threshold for {name}")
            names.append(name)
            thresholds[name] = threshold
    allowlist = manifest.get("allowlist", list(DEFAULT_ALLOWLIST))
    if not isinstance(allowlist, list) or not all(
            isinstance(item, str) for item in allowlist):
        raise PackageError("package.json: allowlist must be a string list")
    promotion = task.get("promotion")
    if promotion is not None:
        if not isinstance(promotion, dict):
            raise PackageError("task.yaml: promotion must be an object")
        rule = promotion.get("rule")
        if rule == PER_SHAPE_FLOOR_RULE:
            regression_floor = promotion.get("regression_floor_pct")
            if (not isinstance(regression_floor, (int, float))
                    or isinstance(regression_floor, bool)
                    or not -0.5 <= regression_floor <= 0):
                raise PackageError(
                    "task.yaml: promotion.regression_floor_pct must be in "
                    "[-0.5, 0]")
            win_floor = promotion.get("win_floor_pct")
            if (not isinstance(win_floor, (int, float))
                    or isinstance(win_floor, bool)
                    or not 0 <= win_floor <= 0.5):
                raise PackageError(
                    "task.yaml: promotion.win_floor_pct must be in [0, 0.5]")
            aa_validity = promotion.get("aa_validity_pct")
            if (not isinstance(aa_validity, (int, float))
                    or isinstance(aa_validity, bool)
                    or not 0 <= aa_validity <= 1.0):
                raise PackageError(
                    "task.yaml: promotion.aa_validity_pct must be in [0, 1.0]")
        elif rule is not None:
            raise PackageError(
                f"task.yaml: unknown promotion.rule {rule!r}")
        else:
            lambda_value = promotion.get("lambda")
            if not isinstance(lambda_value, (int, float)) or isinstance(
                    lambda_value, bool) or lambda_value < 1:
                raise PackageError("task.yaml: promotion.lambda must be >= 1")
            tie = promotion.get("tie_pct")
            if not isinstance(tie, (int, float)) or isinstance(tie, bool) or tie < 0:
                raise PackageError("task.yaml: promotion.tie_pct must be >= 0")
            broken = promotion.get("broken_fraction_max")
            if not isinstance(broken, (int, float)) or isinstance(
                    broken, bool) or not 0 <= broken <= 1:
                raise PackageError(
                    "task.yaml: promotion.broken_fraction_max must be in [0,1]")
            minimum = promotion.get("min_official_workloads")
            if not isinstance(minimum, int) or isinstance(minimum, bool) or minimum <= 0:
                raise PackageError(
                    "task.yaml: promotion.min_official_workloads must be positive")
            weights = promotion.get("guard_weights")
            if not isinstance(weights, dict) or not weights:
                raise PackageError(
                    "task.yaml: promotion.guard_weights must be a non-empty object")
            for name, weight in weights.items():
                if name not in names:
                    raise PackageError(
                        f"task.yaml: promotion weight names unknown workload {name}")
                if not isinstance(weight, (int, float)) or isinstance(
                        weight, bool) or weight < 0:
                    raise PackageError(
                        f"task.yaml: promotion weight for {name} must be >= 0")
            official = [name for name, weight in weights.items() if weight > 0]
            if len(official) < minimum:
                raise PackageError(
                    "task.yaml: promotion.min_official_workloads exceeds the "
                    "positive-weight workload count")
    return {
        "package_id": package_id,
        "package_path": str(package),
        "manifest_sha256": manifest_sha256,
        "task_yaml": str(task_path),
        "task_yaml_sha256": manifest.get("task_yaml_sha256"),
        "task_name": task_name,
        "evaluator_files": evaluator_files,
        "evaluator_hashes": dict(evaluator_raw),
        "held_out": str(held_out_path) if held_out_path else None,
        "held_out_sha256": (manifest.get("held_out_sha256")
                            if held_out_path else None),
        "expected_workloads": names,
        "aa_thresholds_pct": thresholds,
        "ab_frozen": frozen,
        "allowlist": allowlist,
        "promotion": promotion,
    }


def check_workspace(workspace: str | Path, baseline_manifest: str | Path,
                    allowlist: Iterable[str]) -> list[str]:
    """Returns workspace changes outside the mechanical allowlist.

    The baseline manifest is `{"files": {"relative/path": "sha256"}}` created
    by the harness before the task starts. Allowed paths are skipped; every
    other baseline file must keep its hash, and every new non-allowed file is
    a violation. Deleted non-allowed baseline files are violations too.
    """
    ws = Path(workspace).resolve()
    try:
        payload = json.loads(Path(baseline_manifest).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return [f"workspace manifest unreadable: {exc}"]
    files = payload.get("files") if isinstance(payload, dict) else None
    if not isinstance(files, dict) or not files:
        return ["workspace manifest: files must be a non-empty object"]
    problems = []
    for relative, expected in files.items():
        if not isinstance(relative, str) or not isinstance(expected, str):
            problems.append("workspace manifest: invalid file record")
            continue
        if _allowed(relative, allowlist):
            continue
        path = ws / relative
        if not path.is_file():
            problems.append(f"workspace file removed: {relative}")
            continue
        actual = _sha256(path)
        if actual != expected:
            problems.append(f"workspace file changed outside allowlist: {relative}")
    for path in ws.rglob("*"):
        if not path.is_file():
            continue
        relative = str(path.relative_to(ws)).replace("\\", "/")
        if relative in files or _allowed(relative, allowlist):
            continue
        problems.append(f"workspace file added outside allowlist: {relative}")
    return problems
