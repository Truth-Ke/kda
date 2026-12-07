"""Validates benchmark evidence against the Task Contract.

The benchmark stage declares `runs/<run_id>/benchmark.json` with
`--expect-json`. This module checks the machine-readable part of the contract:
identity and hash chain, device provenance, per-workload numbers, the A/A
gate, one shared burst and the XCORE clock state. Task-specific metrics remain
extras and are not inspected.

A JSON check cannot prove the runner timed both arms with the declared burst:
the per-call samples are already the window divided by the burst. That
invariant belongs to the benchmark code, which refuses a shared burst below
either arm's calibrated minimum. The check here verifies the declared value
and its relation to the recorded minima.
"""

from __future__ import annotations

import re
from typing import Any

from platforms.metax import clock_state

SHA256_RE = re.compile(r"^(?:sha256:)?[0-9a-f]{64}$")
VISIBILITY_RE = re.compile(r"^(?:CUDA|MACA)_VISIBLE_DEVICES=\S+$")
DEVICE_VISIBILITY_RE = re.compile(r"^(?:CUDA|MACA)_VISIBLE_DEVICES=(\d+)$")
MINIMUM_KEYS = ("burst_candidate_min", "burst_baseline_min")
LAUNCH_ARM_KEYS = {"candidate", "baseline"}
WINDOW_KEYS = ("window_ms", "baseline_window_ms")
AA_SPEEDUP_TOLERANCE = 0.01
CLOCK_SPREAD_LIMIT_PCT = 10.0
WINDOW_FLOOR_MS = 0.2


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _is_positive(value: Any) -> bool:
    return _is_number(value) and value > 0


def _is_positive_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _is_text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _hash_value(value: Any) -> str | None:
    if _is_text(value) and SHA256_RE.match(value):
        return value.removeprefix("sha256:")
    return None


def _check_identity(document: dict, problems: list[str]) -> None:
    for key in ("run_id", "candidate_id", "baseline_class", "comparison"):
        if not _is_text(document.get(key)):
            problems.append(f"{key}: expected a non-empty string")
    if document.get("unit") != "ms":
        problems.append('unit: expected "ms"')


def _check_hashes(document: dict, problems: list[str]) -> None:
    source = _hash_value(document.get("source_sha256"))
    binary = _hash_value(document.get("binary_sha256"))
    correctness = _hash_value(document.get("correctness_binary_sha256"))
    for key, value in (("source_sha256", source), ("binary_sha256", binary),
                       ("correctness_binary_sha256", correctness)):
        if value is None:
            problems.append(f"{key}: expected 64 lowercase hex characters")
    if binary and correctness and binary != correctness:
        problems.append(
            "correctness_binary_sha256: does not match the benchmark binary")
    if not _is_text(document.get("correctness_run")):
        problems.append("correctness_run: expected a non-empty string")


def _check_device(document: dict, problems: list[str],
                  expected_device: int | None) -> None:
    """Checks the device block and, when given, the wrapper's --device.

    `device.visibility` must name the device the stage actually ran on. When
    the caller passes the wrapper's `--device N`, a numeric visibility value
    must equal N; a UUID or multi-device value cannot be bound and is
    reported. Without `--device` there is nothing to bind and the format
    check remains the only device requirement.
    """
    device = document.get("device")
    if not isinstance(device, dict):
        problems.append("device: expected an object")
        return
    visibility = device.get("visibility")
    if not (_is_text(visibility) and VISIBILITY_RE.match(visibility)):
        problems.append(
            "device.visibility: expected CUDA_VISIBLE_DEVICES=<n> or "
            "MACA_VISIBLE_DEVICES=<n>")
    elif expected_device is not None:
        match = DEVICE_VISIBILITY_RE.match(visibility)
        if match is None:
            problems.append(
                f"device.visibility: cannot bind {visibility!r} to "
                f"--device {expected_device}; expected "
                "CUDA_VISIBLE_DEVICES=<n> or MACA_VISIBLE_DEVICES=<n>")
        elif int(match.group(1)) != expected_device:
            problems.append(
                f"device.visibility: {visibility} does not match "
                f"--device {expected_device}")
    if not _is_text(device.get("pci_bus_id")):
        problems.append("device.pci_bus_id: expected a non-empty string")


def _check_metrics(workload: dict, label: str, problems: list[str]) -> None:
    keys = ("median_ms", "min_ms", "max_ms",
            "baseline_median_ms", "baseline_min_ms", "baseline_max_ms")
    for key in keys:
        if not _is_positive(workload.get(key)):
            problems.append(f"{label}.{key}: expected a positive number")
    if all(_is_positive(workload.get(key)) for key in keys):
        median = workload["median_ms"]
        if not (workload["min_ms"] <= median <= workload["max_ms"]):
            problems.append(f"{label}: min_ms <= median_ms <= max_ms is violated")
        baseline = workload["baseline_median_ms"]
        if not (workload["baseline_min_ms"] <= baseline
                <= workload["baseline_max_ms"]):
            problems.append(
                f"{label}: baseline min <= median <= max is violated")
        speedup = workload.get("speedup")
        if not _is_positive(speedup):
            problems.append(f"{label}.speedup: expected a positive number")
        elif abs(speedup - baseline / median) > AA_SPEEDUP_TOLERANCE * (
                baseline / median):
            problems.append(
                f"{label}.speedup: {speedup} does not match baseline/median")
    for key in ("samples", "baseline_samples"):
        samples = workload.get(key)
        if not isinstance(samples, list) or not samples or not all(
                _is_positive(value) for value in samples):
            problems.append(
                f"{label}.{key}: expected a non-empty list of positive numbers")


AA_FIELDS = {
    "legacy-window-pair": "aa_measured_pct",
    "arm-median-half-split": "aa_arm_median_pct",
}


def _check_aa(workload: dict, label: str, problems: list[str],
              aa_estimator: str | None = None) -> None:
    field = AA_FIELDS.get(aa_estimator or "legacy-window-pair")
    if field is None:
        problems.append(
            f"{label}: unknown A/A estimator {aa_estimator!r}")
        field = "aa_measured_pct"
    measured = workload.get(field)
    threshold = workload.get("aa_threshold_pct")
    if not (_is_number(measured) and measured >= 0):
        problems.append(f"{label}.{field}: expected a number >= 0")
        return
    if not _is_positive(threshold):
        problems.append(f"{label}.aa_threshold_pct: expected a positive number")
    elif measured > threshold:
        shown = ("measured A/A" if field == "aa_measured_pct"
                 else f"measured A/A ({field})")
        problems.append(
            f"{label}: {shown} {measured:.3f}% exceeds the declared "
            f"{threshold:.3f}%; re-time, do not widen the gate")


def _check_burst(workload: dict, label: str, problems: list[str]) -> None:
    """Checks the shared burst and the two required calibration minima.

    The contract makes `burst_candidate_min` and `burst_baseline_min`
    required: they are the evidence that the shared burst reached the window
    floor for both arms. A document that omits one cannot prove the shared
    burst was calibrated, so the omission is a problem, not a skip.
    """
    burst = workload.get("burst")
    if not _is_positive_int(burst):
        problems.append(
            f"{label}.burst: expected a positive integer (one shared timed "
            "burst for both arms)")
        return
    minima = []
    for key in MINIMUM_KEYS:
        if key not in workload:
            problems.append(
                f"{label}.{key}: required positive integer (per-arm "
                "calibration minimum)")
            continue
        value = workload[key]
        if _is_positive_int(value):
            minima.append(value)
        else:
            problems.append(f"{label}.{key}: expected a positive integer")
    if len(minima) == len(MINIMUM_KEYS) and burst < max(minima):
        problems.append(
            f"{label}.burst: {burst} is below max(per-arm minima) "
            f"{max(minima)}")


def _check_launches(workload: dict, label: str, problems: list[str]) -> None:
    launches = workload.get("kernel_launches_per_call")
    if launches is None:
        return
    if _is_positive_int(launches):
        return
    if (isinstance(launches, dict) and launches
            and set(launches) <= LAUNCH_ARM_KEYS
            and all(_is_positive_int(value) for value in launches.values())):
        return
    problems.append(
        f"{label}.kernel_launches_per_call: expected a positive integer or "
        "an object with candidate/baseline counts")


def _check_clock(workload: dict, label: str, problems: list[str]) -> None:
    before = workload.get("clock_before_mhz")
    after = workload.get("clock_after_mhz")
    if not (_is_positive(before) and _is_positive(after)):
        problems.append(
            f"{label}: clock_before_mhz and clock_after_mhz must be positive")
        return
    state_before = clock_state(before)
    state_after = clock_state(after)
    if state_before != state_after:
        problems.append(
            f"{label}: XCORE class changed ({state_before} {before} MHz -> "
            f"{state_after} {after} MHz)")
    if state_before != "boost" or state_after != "boost":
        problems.append(
            f"{label}: timed region did not reach the boost class "
            f"({before} -> {after} MHz)")
    spread = abs(after - before) / max(before, after) * 100.0
    if spread > CLOCK_SPREAD_LIMIT_PCT:
        problems.append(
            f"{label}: XCORE spread {spread:.2f}% exceeds "
            f"{CLOCK_SPREAD_LIMIT_PCT:.0f}%")


def _check_windows(workload: dict, label: str, problems: list[str],
                   floor_ms: float) -> None:
    """Checks the raw windows and, for a frozen floor, requires them.

    The schema floor is 0.2 ms and raw windows stay optional there. A task
    that froze a larger floor passes it with --window-floor-ms; then both
    arms must record their raw per-window durations, or the declared gate
    cannot be checked. Per-call `samples` are not a substitute: they are
    window / burst and a wrong divisor would silently move the floor.
    """
    frozen = floor_ms > WINDOW_FLOOR_MS
    for key in WINDOW_KEYS:
        if key not in workload:
            if frozen:
                problems.append(
                    f"{label}.{key}: required to check the {floor_ms:g} ms "
                    "frozen floor; record the raw per-window durations")
            continue
        windows = workload[key]
        if not isinstance(windows, list) or not windows or not all(
                _is_positive(value) for value in windows):
            problems.append(
                f"{label}.{key}: expected a non-empty list of positive numbers")
        elif min(windows) < floor_ms:
            problems.append(
                f"{label}.{key}: window {min(windows):.4f} ms is below the "
                f"{floor_ms} ms floor")


def _check_workload(workload: Any, index: int, problems: list[str],
                    floor_ms: float,
                    aa_estimator: str | None = None) -> str | None:
    if not isinstance(workload, dict):
        problems.append(f"workload[{index}]: expected an object")
        return None
    name = workload.get("name")
    if not _is_text(name):
        problems.append(f"workload[{index}]: name is required")
        return None
    label = f"workload[{name}]"
    if workload.get("valid") is False:
        problems.append(f"{label}: marked valid=false")
    _check_metrics(workload, label, problems)
    _check_aa(workload, label, problems, aa_estimator)
    _check_burst(workload, label, problems)
    _check_launches(workload, label, problems)
    _check_clock(workload, label, problems)
    _check_windows(workload, label, problems, floor_ms)
    return name


def _contract_number(document: dict, key: str) -> Any:
    if key in document:
        return document[key]
    for block_name in ("gates", "ab_frozen"):
        block = document.get(block_name)
        if isinstance(block, dict) and key in block:
            return block[key]
    return None


def _check_task_contract(document: dict, contract: dict,
                         window_floor_ms: float,
                         names: set[str], problems: list[str]) -> None:
    """Checks the benchmark document against a harness-owned task package.

    The package's task.yaml is the single source of the frozen benchmark
    shape. The document must declare the same ABBA group count, burst target,
    window floor, workload set and per-workload A/A thresholds. The agent
    cannot change these by editing the task workspace because the package is
    outside it.
    """
    expected_workloads = contract.get("expected_workloads")
    if isinstance(expected_workloads, list):
        expected = set(expected_workloads)
        missing = sorted(expected - names)
        extra = sorted(names - expected)
        if missing:
            problems.append(
                "workloads: missing frozen workloads " + ", ".join(missing))
        if extra:
            problems.append(
                "workloads: unexpected workloads " + ", ".join(extra))
    thresholds = contract.get("aa_thresholds_pct")
    if not isinstance(thresholds, dict) or not thresholds:
        problems.append("task package: aa_thresholds_pct missing")
    else:
        for workload in document.get("workloads", []):
            name = workload.get("name")
            if name not in thresholds:
                problems.append(
                    f"workload[{name}]: no frozen A/A threshold in task package")
                continue
            value = workload.get("aa_threshold_pct")
            if value != thresholds[name]:
                problems.append(
                    f"workload[{name}].aa_threshold_pct: {value!r} != frozen "
                    f"{thresholds[name]!r}")
    frozen = contract.get("ab_frozen")
    if not isinstance(frozen, dict):
        problems.append("task package: ab_frozen missing")
        return
    groups = _contract_number(document, "abba_groups")
    if groups != frozen.get("abba_groups"):
        problems.append(
            f"abba_groups: {groups!r} != frozen {frozen.get('abba_groups')!r}")
    burst_target = _contract_number(document, "burst_target_ms")
    if burst_target != frozen.get("burst_target_ms"):
        problems.append(
            f"burst_target_ms: {burst_target!r} != frozen "
            f"{frozen.get('burst_target_ms')!r}")
    floor = _contract_number(document, "window_floor_ms")
    if floor != frozen.get("window_floor_ms"):
        problems.append(
            f"window_floor_ms: {floor!r} != frozen "
            f"{frozen.get('window_floor_ms')!r}")
    if frozen.get("window_floor_ms") != window_floor_ms:
        problems.append(
            f"window_floor_ms: --window-floor-ms {window_floor_ms:g} != "
            f"frozen {frozen.get('window_floor_ms')!r}")


def check_benchmark(document: Any,
                    window_floor_ms: float = WINDOW_FLOOR_MS,
                    expected_device: int | None = None,
                    task_contract: dict | None = None,
                    aa_estimator: str | None = None) -> list[str]:
    """Returns the contract violations in a benchmark document.

    An empty list means the document is valid benchmark evidence under the
    contract. The checks assume the caller already parsed the JSON.
    `window_floor_ms` must be at least the schema floor (0.2 ms); a task with a
    frozen larger floor passes it here so the wrapper checks the real gate.
    `expected_device` is the wrapper's `--device`; when set, the document's
    device visibility must name the same device. `task_contract` is the
    harness-owned package contract; when set, the document must also match
    its frozen workload set, A/A thresholds, ABBA groups, burst target and
    window floor. `aa_estimator` selects the pre-registered A/A field; the
    default is the legacy window-pair field, so a caller that does not
    pre-register an estimator keeps the original gate.
    """
    problems: list[str] = []
    if not isinstance(document, dict):
        return ["benchmark: expected a JSON object"]
    _check_identity(document, problems)
    _check_hashes(document, problems)
    _check_device(document, problems, expected_device)
    if aa_estimator is not None and document.get("aa_estimator") not in (
            None, aa_estimator):
        problems.append(
            f"aa_estimator: {document.get('aa_estimator')!r} != requested "
            f"{aa_estimator!r}")
    if document.get("valid") is False:
        problems.append("benchmark: marked valid=false")
    workloads = document.get("workloads")
    if not isinstance(workloads, list) or not workloads:
        problems.append("workloads: expected a non-empty list")
        return problems
    names = set()
    for index, workload in enumerate(workloads):
        name = _check_workload(workload, index, problems, window_floor_ms,
                               aa_estimator)
        if name is None:
            continue
        if name in names:
            problems.append(f"workload[{name}]: duplicate name")
        names.add(name)
    if task_contract is not None:
        _check_task_contract(document, task_contract, window_floor_ms,
                             names, problems)
    return problems
