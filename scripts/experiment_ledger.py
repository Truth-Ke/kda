"""Checked experiment records that bind a diagnosis to outcomes.

A diagnosis names candidate causes and distinguishing experiments; this module
records what was actually done. The checker keeps the record honest:

- every experiment names a real KDA attempt directory or run directory;
- every outcome cites existing raw evidence (a declared hash is verified);
- a `supported`/`refuted` outcome must cite a data artifact, not prose only;
- `experiment_id` is unique, and a `candidate_cause` is unique per diagnosis;
- the record has no operator, library, shape or tolerance branch. The
  operator-specific facts stay in the task workspace.

The module only validates documents. It never runs a kernel or rewrites a raw
artifact.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Iterable

OUTCOMES = ("supported", "refuted", "inconclusive")
REQUIRED = ("diagnosis_id", "experiment_id", "candidate_cause",
            "distinguishes", "outcome", "evidence_refs", "scope")
DATA_SUFFIXES = (".json", ".jsonl", ".csv", ".bin")


class ExperimentError(ValueError):
    """The experiment ledger is missing or unreadable."""


def _text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _resolve(raw: str, base: Path) -> Path | None:
    path = Path(raw)
    if not path.is_absolute():
        path = base / path
    try:
        return path.resolve()
    except OSError:
        return None


def _check_hash(entry: dict, path: Path, label: str,
                problems: list[str]) -> None:
    expected = entry.get("sha256")
    if expected is None:
        return
    if not _text(expected) or len(expected) != 64 or any(
            char not in "0123456789abcdef" for char in expected):
        problems.append(f"{label}: sha256 must be 64 lowercase hex")
        return
    try:
        actual = _sha256(path)
    except OSError as exc:
        problems.append(f"{label}: cannot hash {path}: {exc}")
        return
    if actual != expected:
        problems.append(f"{label}: sha256 does not match the artifact")


def _check_reference(entry: dict, key: str, base: Path, label: str,
                     problems: list[str]) -> bool:
    raw = entry.get(key)
    if raw is None:
        return False
    if not _text(raw):
        problems.append(f"{label}: {key} must be a non-empty path")
        return True
    path = _resolve(raw, base)
    if path is None:
        problems.append(f"{label}: cannot resolve {key}")
        return True
    if not path.is_dir():
        problems.append(f"{label}: {key} is not a directory: {path}")
        return True
    if key == "attempt_ref":
        markers = (path / "attempts.jsonl", path / "command.json")
        if not any(marker.is_file() for marker in markers):
            problems.append(
                f"{label}: attempt_ref is not a KDA attempt directory "
                "(no attempts.jsonl or command.json)")
    return True


def _check_evidence(entry: Any, base: Path, label: str,
                    outcome: str, problems: list[str]) -> None:
    if not isinstance(entry, list) or not entry:
        problems.append(f"{label}: evidence_refs must be a non-empty list")
        return
    has_data = False
    for index, item in enumerate(entry):
        item_label = f"{label}[{index}]"
        if not isinstance(item, dict):
            problems.append(f"{item_label}: expected an object")
            continue
        for key in ("path", "what"):
            if not _text(item.get(key)):
                problems.append(
                    f"{item_label}: {key} must be a non-empty string")
        raw = item.get("path")
        if not _text(raw):
            continue
        path = _resolve(raw, base)
        if path is None:
            problems.append(f"{item_label}: cannot resolve {raw}")
            continue
        if not path.is_file():
            problems.append(f"{item_label}: evidence file does not exist: {path}")
            continue
        _check_hash(item, path, item_label, problems)
        if path.suffix.lower() in DATA_SUFFIXES and path.stat().st_size > 0:
            has_data = True
    if outcome in ("supported", "refuted") and not has_data:
        problems.append(
            f"{label}: an outcome of {outcome!r} needs a non-empty data "
            "artifact (.json/.jsonl/.csv/.bin), not prose only")


def _check_record(record: Any, base: Path, label: str,
                  problems: list[str]) -> dict | None:
    if not isinstance(record, dict):
        problems.append(f"{label}: expected an object")
        return None
    for key in REQUIRED:
        if key not in record:
            problems.append(f"{label}: {key} is required")
    for key in ("diagnosis_id", "experiment_id", "candidate_cause",
                "distinguishes"):
        if key in record and not _text(record[key]):
            problems.append(f"{label}: {key} must be a non-empty string")
    outcome = record.get("outcome")
    if outcome is not None and outcome not in OUTCOMES:
        problems.append(
            f"{label}: outcome must be one of " + ", ".join(OUTCOMES))
    scope = record.get("scope")
    if scope is not None:
        if not isinstance(scope, dict) or not scope:
            problems.append(f"{label}: scope must be a non-empty object")
        elif not any(_text(value) for value in scope.values()):
            problems.append(
                f"{label}: scope must name at least one textual field")
    has_attempt = _check_reference(record, "attempt_ref", base, label, problems)
    has_run = _check_reference(record, "run_ref", base, label, problems)
    if not has_attempt and not has_run:
        problems.append(
            f"{label}: attempt_ref or run_ref is required (a real KDA "
            "attempt or run directory)")
    evidence = record.get("evidence_refs")
    _check_evidence(evidence, base, label,
                    outcome if isinstance(outcome, str) else "", problems)
    return record


def check(records: Any, base_dir: str | Path,
          diagnosis: dict | None = None) -> list[str]:
    """Returns every schema/evidence problem in an experiment ledger."""
    problems: list[str] = []
    if not isinstance(records, list) or not records:
        return ["ledger: expected a non-empty list of experiments"]
    base = Path(base_dir).resolve()
    seen_ids: dict[str, int] = {}
    seen_causes: dict[tuple[str, str], int] = {}
    diagnosis_id = None
    if diagnosis is not None:
        if not isinstance(diagnosis, dict):
            problems.append("diagnosis: expected an object")
        elif not _text(diagnosis.get("diagnosis_id")):
            problems.append("diagnosis: diagnosis_id is required to bind "
                            "experiments to this diagnosis")
        else:
            diagnosis_id = diagnosis["diagnosis_id"]
    for index, record in enumerate(records):
        label = f"experiments[{index}]"
        checked = _check_record(record, base, label, problems)
        if checked is None:
            continue
        experiment_id = checked.get("experiment_id")
        if _text(experiment_id):
            if experiment_id in seen_ids:
                problems.append(
                    f"{label}: duplicate experiment_id {experiment_id!r}")
            seen_ids[experiment_id] = index
        cause = checked.get("candidate_cause")
        record_diagnosis = checked.get("diagnosis_id")
        if _text(cause) and _text(record_diagnosis):
            key = (record_diagnosis, cause)
            if key in seen_causes:
                problems.append(
                    f"{label}: candidate_cause {cause!r} is not distinct "
                    f"within diagnosis {record_diagnosis!r}")
            seen_causes[key] = index
        if diagnosis_id is not None and record_diagnosis != diagnosis_id:
            problems.append(
                f"{label}: diagnosis_id {record_diagnosis!r} does not match "
                f"the diagnosis {diagnosis_id!r}")
    return problems


def load(path: str | Path, base_dir: str | Path | None = None,
         diagnosis: dict | None = None) -> tuple[list[dict], list[str]]:
    """Reads a JSONL ledger and returns the records with its check problems."""
    ledger = Path(path)
    base = Path(base_dir) if base_dir is not None else ledger.resolve().parent
    records: list[dict] = []
    try:
        lines = ledger.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError) as exc:
        raise ExperimentError(f"experiment ledger unreadable: {exc}") from exc
    problems: list[str] = []
    for number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError as exc:
            problems.append(f"line {number}: invalid JSON: {exc}")
    if not records and not problems:
        problems.append("ledger: no experiment records")
    problems.extend(check(records, base, diagnosis) if records else [])
    return records, problems


def outcomes(records: Iterable[dict]) -> dict:
    counts = {outcome: 0 for outcome in OUTCOMES}
    for record in records:
        outcome = record.get("outcome") if isinstance(record, dict) else None
        if outcome in counts:
            counts[outcome] += 1
    return {"total": sum(counts.values()), **counts}
