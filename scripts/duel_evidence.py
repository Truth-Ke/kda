"""Validates a formal in-process incumbent-duel evidence document.

The duel is the cross-binary promotion artifact: incumbent and candidate are
timed in one process and one binary under the same frozen contract, with
per-workload paired deltas, pre-registered guard weights, λ regression pricing
and a broken-fraction cap. This module only checks the declared document; the
package-owned driver produces it.
"""
from __future__ import annotations

import re
from statistics import median
from typing import Any

HASH_RE = re.compile(r"^(?:sha256:)?[0-9a-f]{64}$")
VISIBILITY_RE = re.compile(r"^CUDA_VISIBLE_DEVICES=(\d+)$")
WINNERS = {"candidate", "incumbent", "tie"}
AA_METHOD = "arm-median-half-split"
DELTA_TOLERANCE = 0.05
PER_SHAPE_FLOOR_RULE = "per_shape_floor/1"


def _text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _number(value: Any, *, positive: bool = False,
            signed: bool = False) -> bool:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    if positive:
        return value > 0
    return True if signed else value >= 0


def _hash(value: Any) -> bool:
    return _text(value) and bool(HASH_RE.match(value))


def _policy(document: dict, contract: dict) -> tuple[dict, list[str]]:
    problems: list[str] = []
    policy = document.get("policy")
    expected = contract.get("promotion")
    if not isinstance(policy, dict):
        return {}, ["policy: expected an object copied from task.yaml"]
    if not isinstance(expected, dict):
        problems.append("policy: task package has no promotion policy")
        return policy, problems
    for key in ("lambda", "tie_pct", "broken_fraction_max",
                "min_official_workloads", "guard_weights"):
        if policy.get(key) != expected.get(key):
            problems.append(f"policy.{key}: does not match the frozen package")
    return policy, problems


def _check_per_shape_floor(document: dict, contract: dict) -> list[str]:
    problems: list[str] = []
    workloads = document.get("workloads")
    if not isinstance(workloads, list) or not workloads:
        return ["workloads: expected a non-empty list"]
    promotion = contract["promotion"]
    floor = float(promotion["regression_floor_pct"])
    win_floor = float(promotion["win_floor_pct"])
    aa_limit = float(promotion["aa_validity_pct"])
    expected_names = set(contract.get("expected_workloads") or [])
    names = set()
    wins = regressions = 0
    regressed: list[tuple[str, float]] = []
    for index, workload in enumerate(workloads):
        if not isinstance(workload, dict):
            problems.append(f"workloads[{index}]: expected an object")
            continue
        name = workload.get("name")
        if not _text(name):
            problems.append(f"workloads[{index}]: name is required")
            continue
        names.add(name)
        label = f"workload[{name}]"
        incumbent = workload.get("incumbent_median_ms")
        candidate = workload.get("candidate_median_ms")
        if not _number(incumbent, positive=True):
            problems.append(f"{label}.incumbent_median_ms: positive required")
            continue
        if not _number(candidate, positive=True):
            problems.append(f"{label}.candidate_median_ms: positive required")
            continue
        expected_delta = (incumbent - candidate) / incumbent * 100.0
        delta = workload.get("delta_pct")
        if not _number(delta, signed=True):
            problems.append(f"{label}.delta_pct: number required")
        elif abs(float(delta) - expected_delta) > DELTA_TOLERANCE:
            problems.append(
                f"{label}.delta_pct: {delta} does not match medians "
                f"{expected_delta:.4f}")
        groups = workload.get("group_delta_pct")
        groups_ok = isinstance(groups, list) and bool(groups) and all(
            _number(value, signed=True) for value in groups)
        if not groups_ok:
            problems.append(
                f"{label}.group_delta_pct: non-empty number list required")
            paired_delta = expected_delta
        else:
            abba_groups = (contract.get("ab_frozen") or {}).get("abba_groups")
            if (isinstance(abba_groups, int)
                    and not isinstance(abba_groups, bool)
                    and len(groups) != abba_groups):
                problems.append(
                    f"{label}.group_delta_pct: {len(groups)} groups != "
                    f"frozen {abba_groups}")
            paired_delta = float(median(groups))
        paired = workload.get("paired_delta_pct")
        if not _number(paired, signed=True):
            problems.append(f"{label}.paired_delta_pct: number required")
            gate_delta = paired_delta
        else:
            gate_delta = float(paired)
            if groups_ok and abs(gate_delta - paired_delta) > DELTA_TOLERANCE:
                problems.append(
                    f"{label}.paired_delta_pct: {paired} does not match the "
                    f"group median {paired_delta:.4f}")
        aa = workload.get("aa_measured_pct")
        if workload.get("aa_method") != AA_METHOD:
            problems.append(
                f"{label}.aa_method: expected {AA_METHOD!r}")
        if not _number(aa):
            problems.append(f"{label}.aa_measured_pct: non-negative required")
            aa_value = 0.0
        else:
            aa_value = float(aa)
            if aa_value > aa_limit:
                problems.append(
                    f"{label}.aa_measured_pct: {aa_value} exceeds the "
                    f"{aa_limit:g} A/A validity limit")
        if gate_delta < floor:
            regressions += 1
            regressed.append((name, gate_delta))
        elif gate_delta > max(win_floor, aa_value):
            wins += 1
    if expected_names and names != expected_names:
        missing = sorted(expected_names - names)
        extra = sorted(names - expected_names)
        if missing:
            problems.append("workloads: missing " + ", ".join(missing))
        if extra:
            problems.append("workloads: unexpected " + ", ".join(extra))
    summary = document.get("summary")
    if not isinstance(summary, dict):
        problems.append("summary: expected an object")
        summary = {}
    if summary.get("decision") == "candidate":
        for name, delta in regressed:
            problems.append(
                f"workload[{name}].paired_delta_pct: {delta} is below the "
                f"{floor:g} regression floor")
    expected_decision = ("candidate" if wins > 0 and regressions == 0
                         else "incumbent")
    actual = summary.get("decision")
    if actual != expected_decision:
        problems.append(
            f"summary.decision: {actual!r} != {expected_decision!r}")
    return problems


def check_duel(document: Any, contract: dict,
               expected_device: int | None = None,
               require_same_binary: bool = True) -> list[str]:
    """Returns the contract violations in a duel evidence document.

    `require_same_binary=True` is the strict gate. A cross-run duel may
    truthfully measure an incumbent module and a candidate module in one
    process; the caller passes `require_same_binary=False` and joins its own
    pre-registered pair. The per-arm source/binary hashes, policy, workload
    arithmetic, clock and device checks stay mandatory.
    """
    problems: list[str] = []
    if not isinstance(document, dict):
        return ["duel: expected a JSON object"]
    for key in ("run_id", "candidate_id", "incumbent_id"):
        if not _text(document.get(key)):
            problems.append(f"{key}: expected a non-empty string")
    if document.get("unit") != "ms":
        problems.append('unit: expected "ms"')
    if document.get("valid") is False:
        problems.append("valid: the duel document marked itself invalid")
    if document.get("problems"):
        problems.append("duel document declares problems")
    if document.get("same_process") is not True:
        problems.append("same_process: must be true for a formal duel")
    same_binary = document.get("same_binary")
    if require_same_binary:
        if same_binary is not True:
            problems.append("same_binary: must be true for a formal duel")
    elif not isinstance(same_binary, bool):
        problems.append("same_binary: must be a boolean")
    package = document.get("task_package")
    if not isinstance(package, dict):
        problems.append("task_package: expected an object")
    else:
        if package.get("package_id") != contract.get("package_id"):
            problems.append("task_package.package_id: does not match package")
        if package.get("task_yaml_sha256") != contract.get("task_yaml_sha256"):
            problems.append("task_package.task_yaml_sha256: does not match")
    binary = document.get("duel_binary_sha256")
    source = document.get("duel_source_sha256")
    if not _hash(binary):
        problems.append("duel_binary_sha256: expected 64 hex")
    if not _hash(source):
        problems.append("duel_source_sha256: expected 64 hex")
    arms = document.get("arms")
    if not isinstance(arms, dict):
        problems.append("arms: expected an object")
        arms = {}
    for side, expected_id in (("candidate", document.get("candidate_id")),
                              ("incumbent", document.get("incumbent_id"))):
        arm = arms.get(side)
        if not isinstance(arm, dict):
            problems.append(f"arms.{side}: expected an object")
            continue
        if arm.get("id") != expected_id:
            problems.append(f"arms.{side}.id: does not match {side}_id")
        if not _hash(arm.get("source_sha256")):
            problems.append(f"arms.{side}.source_sha256: expected 64 hex")
        if not _hash(arm.get("binary_sha256")):
            problems.append(f"arms.{side}.binary_sha256: expected 64 hex")
    if document.get("candidate_id") == document.get("incumbent_id"):
        problems.append("candidate_id and incumbent_id must differ")
    device = document.get("device")
    if not isinstance(device, dict):
        problems.append("device: expected an object")
    else:
        visibility = device.get("visibility")
        match = VISIBILITY_RE.match(visibility) if _text(visibility) else None
        if match is None:
            problems.append(
                "device.visibility: expected CUDA_VISIBLE_DEVICES=<n>")
        elif expected_device is not None and int(match.group(1)) != expected_device:
            problems.append(
                f"device.visibility: {visibility} does not match --device "
                f"{expected_device}")
        if not _text(device.get("pci_bus_id")):
            problems.append("device.pci_bus_id: expected a non-empty string")
    for key in ("clock_before_mhz", "clock_after_mhz"):
        if not _number(document.get(key), positive=True):
            problems.append(f"{key}: expected a positive number")
    promotion = contract.get("promotion")
    if (isinstance(promotion, dict)
            and promotion.get("rule") == PER_SHAPE_FLOOR_RULE):
        problems.extend(_check_per_shape_floor(document, contract))
        return problems
    policy, policy_problems = _policy(document, contract)
    problems.extend(policy_problems)
    weights = policy.get("guard_weights")
    if not isinstance(weights, dict):
        weights = {}
    workloads = document.get("workloads")
    if not isinstance(workloads, list) or not workloads:
        problems.append("workloads: expected a non-empty list")
        return problems
    expected_names = set(contract.get("expected_workloads") or [])
    names = set()
    official = []
    wins = regressions = ties = 0
    weighted_sum = 0.0
    weight_sum = 0.0
    tie_pct = float(policy.get("tie_pct", 0.0))
    thresholds = contract.get("aa_thresholds_pct") or {}
    for index, workload in enumerate(workloads):
        if not isinstance(workload, dict):
            problems.append(f"workloads[{index}]: expected an object")
            continue
        name = workload.get("name")
        if not _text(name):
            problems.append(f"workloads[{index}]: name is required")
            continue
        names.add(name)
        label = f"workload[{name}]"
        incumbent = workload.get("incumbent_median_ms")
        candidate = workload.get("candidate_median_ms")
        if not _number(incumbent, positive=True):
            problems.append(f"{label}.incumbent_median_ms: positive required")
            continue
        if not _number(candidate, positive=True):
            problems.append(f"{label}.candidate_median_ms: positive required")
            continue
        expected_delta = (incumbent - candidate) / incumbent * 100.0
        delta = workload.get("delta_pct")
        if not _number(delta, signed=True):
            problems.append(f"{label}.delta_pct: number required")
        elif abs(float(delta) - expected_delta) > DELTA_TOLERANCE:
            problems.append(
                f"{label}.delta_pct: {delta} does not match medians "
                f"{expected_delta:.4f}")
        groups = workload.get("group_delta_pct")
        groups_ok = isinstance(groups, list) and bool(groups) and all(
            _number(value, signed=True) for value in groups)
        if not groups_ok:
            problems.append(
                f"{label}.group_delta_pct: non-empty number list required")
            paired_delta = expected_delta
        else:
            abba_groups = (contract.get("ab_frozen") or {}).get("abba_groups")
            if (isinstance(abba_groups, int) and not isinstance(abba_groups, bool)
                    and len(groups) != abba_groups):
                problems.append(
                    f"{label}.group_delta_pct: {len(groups)} groups != "
                    f"frozen {abba_groups}")
            paired_delta = float(median(groups))
        paired = workload.get("paired_delta_pct")
        if not _number(paired, signed=True):
            problems.append(f"{label}.paired_delta_pct: number required")
        elif not groups_ok:
            pass
        elif abs(float(paired) - paired_delta) > DELTA_TOLERANCE:
            problems.append(
                f"{label}.paired_delta_pct: {paired} does not match the "
                f"group median {paired_delta:.4f}")
        winner = workload.get("winner")
        expected_winner = ("candidate" if paired_delta > tie_pct
                           else "incumbent" if paired_delta < -tie_pct
                           else "tie")
        if winner not in WINNERS:
            problems.append(f"{label}.winner: candidate/incumbent/tie required")
        elif winner != expected_winner:
            problems.append(
                f"{label}.winner: {winner!r} != expected {expected_winner!r}")
        aa = workload.get("aa_measured_pct")
        threshold = thresholds.get(name)
        if workload.get("aa_method") != AA_METHOD:
            problems.append(
                f"{label}.aa_method: expected {AA_METHOD!r}")
        if not _number(aa):
            problems.append(f"{label}.aa_measured_pct: non-negative required")
        elif not isinstance(threshold, (int, float)):
            problems.append(f"{label}: no frozen A/A threshold")
        elif aa > threshold:
            problems.append(
                f"{label}.aa_measured_pct: {aa} exceeds frozen {threshold}")
        weight = workload.get("guard_weight")
        if not _number(weight):
            problems.append(f"{label}.guard_weight: non-negative required")
        elif weight != weights.get(name):
            problems.append(
                f"{label}.guard_weight: {weight!r} != frozen "
                f"{weights.get(name)!r}")
        is_official = bool(weight and weight > 0)
        if workload.get("official") is not is_official:
            problems.append(
                f"{label}.official: must be {is_official} from the policy")
        if is_official:
            official.append(name)
            if winner == "candidate":
                wins += 1
            elif winner == "incumbent":
                regressions += 1
            else:
                ties += 1
            weighted_sum += float(weight) * paired_delta
            weight_sum += float(weight)
    if expected_names and names != expected_names:
        missing = sorted(expected_names - names)
        extra = sorted(names - expected_names)
        if missing:
            problems.append("workloads: missing " + ", ".join(missing))
        if extra:
            problems.append("workloads: unexpected " + ", ".join(extra))
    minimum = policy.get("min_official_workloads")
    if not isinstance(minimum, int) or minimum <= 0:
        problems.append("policy.min_official_workloads: positive int required")
        minimum = 1
    if len(official) < minimum:
        problems.append(
            f"workloads: {len(official)} official < policy minimum {minimum}")
    broken_fraction = len([w for w in workloads
                           if isinstance(w, dict)
                           and w.get("winner") == "incumbent"
                           and (w.get("guard_weight") or 0) > 0]) / max(
                               len(official), 1)
    broken_cap = float(policy.get("broken_fraction_max", 0.0))
    lambda_value = float(policy.get("lambda", 1.0))
    weighted_delta = weighted_sum / weight_sum if weight_sum else 0.0
    score = wins - lambda_value * regressions
    expected_decision = ("incumbent"
                         if broken_fraction > broken_cap
                         or score <= 0 or weighted_delta <= 0
                         else "candidate")
    summary = document.get("summary")
    if not isinstance(summary, dict):
        problems.append("summary: expected an object")
        summary = {}
    for key, expected in (("wins", wins), ("regressions", regressions),
                          ("broken_fraction", broken_fraction),
                          ("weighted_delta_pct", weighted_delta),
                          ("decision", expected_decision)):
        actual = summary.get(key)
        if key in ("wins", "regressions"):
            if actual != expected:
                problems.append(f"summary.{key}: {actual!r} != {expected!r}")
        elif key == "decision":
            if actual != expected:
                problems.append(
                    f"summary.decision: {actual!r} != {expected!r}")
        elif not isinstance(actual, (int, float)) or isinstance(actual, bool):
            problems.append(f"summary.{key}: number required")
        elif abs(float(actual) - float(expected)) > 0.05:
            problems.append(
                f"summary.{key}: {actual} != {expected:.4f}")
    return problems
