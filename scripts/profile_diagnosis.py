"""Checked profiler-diagnosis records for MACA evidence.

A diagnosis is a small, reviewable document that separates what the profiler
measured from what the agent believes. The checker enforces that separation:
every `observed` entry must name a MACA tool and an existing raw artifact, the
`hypothesis` stays unverified, and every `next_experiments` entry must name a
distinct candidate cause and what would distinguish it.

The module is platform-neutral: it knows the accepted MetaX tool names and the
NVIDIA metric namespaces that must not masquerade as MACA measurements. It
does not parse a trace, compute a roofline or decide what the metrics mean.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

ALLOWED_TOOLS = ("mx-smi", "mctracer", "mxprof")
# NCU\'s namespaces are not MACA metric names. A record may cite an NVIDIA
# comparison only outside `observed`, and never as a measured MACA datapoint.
NVIDIA_METRIC_PREFIXES = ("sm__", "dram__", "lts__", "l1tex__", "gpu__",
                          "launch__")
DERIVED_MARKS = ("estimated", "derived", "inferred")


class DiagnosisError(ValueError):
    """The diagnosis document is missing or unreadable."""


def _text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _artifact_path(raw: str, profile_dir: Path) -> Path | None:
    """Resolves a raw artifact and refuses a path outside the profile dir.

    Observed data is bound to the profiler output; a diagnosis must not point
    at a benchmark file or a hand-written note and call it raw evidence.
    """
    path = Path(raw)
    if not path.is_absolute():
        path = profile_dir / path
    try:
        path = path.resolve()
    except OSError:
        return None
    try:
        if path != profile_dir and not path.is_relative_to(profile_dir):
            return None
    except ValueError:
        return None
    return path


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


def _check_observed(entry: Any, profile_dir: Path, label: str,
                    problems: list[str]) -> None:
    if not isinstance(entry, dict):
        problems.append(f"{label}: expected an object")
        return
    for key in ("metric", "value", "unit", "tool", "artifact"):
        if key not in entry:
            problems.append(f"{label}: {key} is required")
    metric = entry.get("metric")
    if not _text(metric):
        problems.append(f"{label}: metric must be a non-empty string")
    elif any(metric.startswith(prefix) for prefix in NVIDIA_METRIC_PREFIXES):
        problems.append(
            f"{label}: metric {metric!r} is an NVIDIA counter name, not a "
            "measured MACA metric")
    if not isinstance(entry.get("value"), (int, float, str)) or isinstance(
            entry.get("value"), bool):
        problems.append(f"{label}: value must be a number or string")
    if not _text(entry.get("unit")):
        problems.append(f"{label}: unit must be a non-empty string")
    if entry.get("tool") not in ALLOWED_TOOLS:
        problems.append(
            f"{label}: tool must be one of " + ", ".join(ALLOWED_TOOLS))
    for mark in DERIVED_MARKS:
        if entry.get(mark) not in (None, False):
            problems.append(
                f"{label}: {mark} data belongs in hypothesis/next_experiments, "
                "not observed")
    if "roofline" in entry:
        problems.append(
            f"{label}: roofline is derived data; put it under a top-level "
            "roofline with an explicit denominator")
    raw = entry.get("artifact")
    if not _text(raw):
        problems.append(f"{label}: artifact must be a non-empty path")
        return
    path = _artifact_path(raw, profile_dir)
    if path is None:
        problems.append(
            f"{label}: artifact must stay inside the profile output directory")
        return
    if not path.is_file():
        problems.append(f"{label}: artifact does not exist: {path}")
        return
    _check_hash(entry, path, label, problems)


def _check_evidence_refs(entry: Any, profile_dir: Path, label: str,
                         problems: list[str]) -> None:
    if not isinstance(entry, dict):
        problems.append(f"{label}: expected an object")
        return
    for key in ("path", "what"):
        if key not in entry:
            problems.append(f"{label}: {key} is required")
    raw = entry.get("path")
    if not _text(raw):
        problems.append(f"{label}: path must be a non-empty string")
        return
    if not _text(entry.get("what")):
        problems.append(f"{label}: what must be a non-empty string")
    path = Path(raw)
    if not path.is_absolute():
        path = profile_dir / path
    try:
        path = path.resolve()
    except OSError:
        problems.append(f"{label}: cannot resolve {raw}")
        return
    if not path.is_file():
        problems.append(f"{label}: evidence file does not exist: {path}")
        return
    _check_hash(entry, path, label, problems)


def _check_roofline(entry: Any, profile_dir: Path, label: str,
                    problems: list[str]) -> None:
    if not isinstance(entry, dict):
        problems.append(f"{label}: expected an object")
        return
    denominator = entry.get("denominator")
    if not isinstance(denominator, dict):
        problems.append(
            f"{label}: an invented roofline denominator is not allowed; "
            "name a measured denominator and its raw artifact")
        return
    if not _text(denominator.get("name")):
        problems.append(f"{label}.denominator: name is required")
    raw = denominator.get("artifact")
    if not _text(raw):
        problems.append(f"{label}.denominator: artifact is required")
        return
    path = _artifact_path(raw, profile_dir)
    if path is None:
        problems.append(
            f"{label}.denominator: artifact must stay inside the profile "
            "output directory")
    elif not path.is_file():
        problems.append(f"{label}.denominator: artifact does not exist")
    else:
        _check_hash(denominator, path, f"{label}.denominator", problems)


def check(payload: Any, profile_dir: str | Path) -> list[str]:
    """Returns every schema/evidence problem in a diagnosis record."""
    problems: list[str] = []
    if not isinstance(payload, dict):
        return ["diagnosis: expected a JSON object"]
    profile = Path(profile_dir).resolve()
    for key in ("tool", "scope", "observed", "hypothesis", "evidence_refs",
                "next_experiments"):
        if key not in payload:
            problems.append(f"diagnosis: {key} is required")
    tool = payload.get("tool")
    if tool is not None and tool not in ALLOWED_TOOLS:
        problems.append(
            "diagnosis: tool must be one of " + ", ".join(ALLOWED_TOOLS))
    scope = payload.get("scope")
    if scope is not None:
        if not isinstance(scope, dict) or not scope:
            problems.append("diagnosis: scope must be a non-empty object")
        elif not any(_text(value) for value in scope.values()):
            problems.append(
                "diagnosis: scope must name at least one textual field")
    observed = payload.get("observed")
    if observed is not None:
        if not isinstance(observed, list) or not observed:
            problems.append("diagnosis: observed must be a non-empty list")
        else:
            for index, entry in enumerate(observed):
                _check_observed(entry, profile, f"observed[{index}]", problems)
    hypothesis = payload.get("hypothesis")
    if hypothesis is not None and not _text(hypothesis):
        problems.append("diagnosis: hypothesis must be a non-empty string")
    refs = payload.get("evidence_refs")
    if refs is not None:
        if not isinstance(refs, list) or not refs:
            problems.append(
                "diagnosis: evidence_refs must be a non-empty list")
        else:
            for index, entry in enumerate(refs):
                _check_evidence_refs(entry, profile,
                                     f"evidence_refs[{index}]", problems)
    experiments = payload.get("next_experiments")
    if experiments is not None:
        if not isinstance(experiments, list) or not experiments:
            problems.append(
                "diagnosis: next_experiments must be a non-empty list")
        else:
            causes: dict[str, int] = {}
            for index, entry in enumerate(experiments):
                label = f"next_experiments[{index}]"
                if not isinstance(entry, dict):
                    problems.append(f"{label}: expected an object")
                    continue
                for key in ("experiment", "candidate_cause", "distinguishes"):
                    if not _text(entry.get(key)):
                        problems.append(
                            f"{label}: {key} must be a non-empty string")
                cause = entry.get("candidate_cause")
                if _text(cause):
                    if cause in causes:
                        problems.append(
                            f"{label}: candidate_cause {cause!r} is not "
                            "distinct from another experiment")
                    causes[cause] = index
    if "roofline" in payload:
        _check_roofline(payload["roofline"], profile, "roofline", problems)
    return problems


def load(path: str | Path, profile_dir: str | Path) -> tuple[dict, list[str]]:
    """Reads a diagnosis file and returns it with its check problems."""
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise DiagnosisError(f"diagnosis unreadable: {exc}") from exc
    return payload, check(payload, profile_dir)
