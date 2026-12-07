"""Harness-owned campaign manifest, split enforcement and append-only ledgers.

A campaign is a frozen description of the measurement context: the KDA/Wiki
commits, evaluator package hashes, workload/split hashes, budget, MDE and the
probe/validation/test roles. This module is operator-neutral: it reads names
and hashes, never a kernel, shape family or tolerance rule.

The module also owns the append-only issue/decision/experience records. KDA
core calls it from `kda.py`; the existing Markdown documents remain views.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any, Iterable

import yaml

from . import _core  # noqa: F401  (adds scripts/ to sys.path)
from duel_evidence import PER_SHAPE_FLOOR_RULE

ROLES = {"probe", "validation", "test"}
PACKAGE_ROLES = {"measured", "test"}
IMPACTS = {"low", "medium", "high"}
ISSUE_STATUS = {"open", "triaged", "fixed", "rejected"}
DECISION_PHASES = {"selection", "test"}
TRANSFER_EVIDENCE_KINDS = {"wiki_page", "wiki_technique", "raw_benchmark"}
TRANSFER_NEXT_FIELDS = ("candidate_cause", "change", "distinguishing_result")
EXPERIENCE_KEYS = (
    "campaign_id", "run_id", "stage", "wiki_query", "pages_hit", "used",
    "miss", "wrong", "target_kernel_executed", "wall_s", "tokens",
    "manual_patch", "retries", "evidence_gaps",
)


class CampaignError(ValueError):
    """The campaign manifest or ledger record is missing or malformed."""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _number(value: Any, *, positive: bool = False) -> bool:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    return value > 0 if positive else True


def _require(payload: dict, key: str, label: str) -> Any:
    value = payload.get(key)
    if value is None:
        raise CampaignError(f"{label}: {key} is required")
    return value


def _canonical_workloads(workloads: list[dict]) -> list[dict]:
    keys = ("name", "package_id", "workload", "operator_family", "library",
            "chip", "sdk", "dtype", "shape", "role")
    return [{key: workload[key] for key in keys}
            for workload in sorted(workloads, key=lambda item: item["name"])]


def split_sha256(workloads: list[dict]) -> str:
    """Returns the canonical split hash the manifest must declare."""
    payload = json.dumps(_canonical_workloads(workloads), sort_keys=True,
                         separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _verify_package(entry: dict, base: Path, label: str) -> dict:
    package_path = Path(entry["path"])
    if not package_path.is_absolute():
        package_path = (base / package_path).resolve()
    if not package_path.is_dir():
        raise CampaignError(f"{label}: package path is not a directory")
    manifest_path = package_path / "package.json"
    try:
        package = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CampaignError(f"{label}: package.json unreadable: {exc}") from exc
    if package.get("package_id") != entry["package_id"]:
        raise CampaignError(f"{label}: package_id does not match package.json")
    if entry.get("manifest_sha256") != _sha256(manifest_path):
        raise CampaignError(f"{label}: manifest_sha256 does not match")
    task_name = package.get("task_yaml")
    if not isinstance(task_name, str) or not task_name:
        raise CampaignError(f"{label}: package.json has no task_yaml")
    task_path = (package_path / task_name).resolve()
    if not task_path.is_relative_to(package_path):
        raise CampaignError(f"{label}: task_yaml escapes the package")
    if entry.get("task_yaml_sha256") != _sha256(task_path):
        raise CampaignError(f"{label}: task_yaml_sha256 does not match")
    if entry.get("task_yaml_sha256") != package.get("task_yaml_sha256"):
        raise CampaignError(f"{label}: task_yaml hash differs from package.json")
    evaluator_hashes = entry.get("evaluator_hashes")
    if not isinstance(evaluator_hashes, dict) or not evaluator_hashes:
        raise CampaignError(f"{label}: evaluator_hashes must be an object")
    if evaluator_hashes != package.get("evaluator_files"):
        raise CampaignError(f"{label}: evaluator_hashes differ from package.json")
    for relative, expected in evaluator_hashes.items():
        file_path = (package_path / relative).resolve()
        if not file_path.is_relative_to(package_path):
            raise CampaignError(f"{label}: evaluator file escapes package")
        if not file_path.is_file() or _sha256(file_path) != expected:
            raise CampaignError(f"{label}: evaluator hash mismatch: {relative}")
    held_out = package.get("held_out")
    if held_out is not None:
        if entry.get("held_out_sha256") != package.get("held_out_sha256"):
            raise CampaignError(f"{label}: held_out_sha256 differs from package.json")
        held_path = (package_path / held_out).resolve()
        if not held_path.is_relative_to(package_path):
            raise CampaignError(f"{label}: held_out escapes package")
        if _sha256(held_path) != entry.get("held_out_sha256"):
            raise CampaignError(f"{label}: held_out hash mismatch")
    try:
        task = yaml.safe_load(task_path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise CampaignError(f"{label}: task.yaml unreadable: {exc}") from exc
    names = set()
    for workload in (task.get("kernel") or {}).get("workloads") or []:
        name = workload.get("name") if isinstance(workload, dict) else None
        if not _text(name):
            raise CampaignError(f"{label}: task.yaml workload has no name")
        names.add(name)
    if held_out is not None:
        try:
            held = json.loads((package_path / held_out).read_text(
                encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise CampaignError(f"{label}: held_out unreadable: {exc}") from exc
        for workload in held.get("workloads") or []:
            name = workload.get("name") if isinstance(workload, dict) else None
            if _text(name):
                names.add(name)
    extras = entry.get("validation_extras", [])
    if not isinstance(extras, list) or not all(_text(name) for name in extras):
        raise CampaignError(f"{label}: validation_extras must be a string list")
    commands = task.get("commands")
    has_duel_command = (isinstance(commands, dict)
                        and _text(commands.get("duel")))
    return {
        "package_id": entry["package_id"],
        "path": str(package_path),
        "operator_family": entry["operator_family"],
        "role": entry["role"],
        "workloads": names,
        "validation_extras": list(extras),
        "manifest_sha256": entry["manifest_sha256"],
        "task_yaml_sha256": entry["task_yaml_sha256"],
        "evaluator_hashes": dict(evaluator_hashes),
        "held_out_sha256": entry.get("held_out_sha256"),
        "has_duel_command": has_duel_command,
    }


AA_ESTIMATORS = {"legacy-window-pair", "arm-median-half-split"}
DUEL_PAIR_FIELDS = ("package_id", "operator_family", "incumbent_run",
                    "incumbent_id", "candidate_run", "candidate_id",
                    "duel_run", "duel_build_run")
LINEAGE_FIELDS = ("package_id", "operator_family", "candidate_id",
                  "lineage_id", "incumbent_id", "run_id",
                  "source_sha256", "binary_sha256")
LINEAGE_PAIR_FIELDS = ("incumbent_lineage_id", "candidate_lineage_id")
PINNED_BASELINE = "pinned_baseline"
HEX64 = re.compile(r"^[0-9a-f]{64}$")
_HEX64 = HEX64
_COMMIT40 = re.compile(r"^[0-9a-f]{40}$")


def _verify_candidate_lineage(raw: Any, packages: dict[str, dict]) -> list[dict]:
    """Validates the optional package/family candidate identity record.

    One record binds a package-local arm id to its family-lineage id, the arm
    it is compared with, the formal run that measured it and the run's build
    hashes. It is operator-neutral: it names identities, never a kernel or a
    shape. When present it must cover every measured package; the selection,
    duel pair and test decision then use these declared ids.
    """
    if raw is None:
        return []
    if not isinstance(raw, list) or not raw:
        raise CampaignError(
            "candidate_lineage must be a non-empty list when present")
    records: list[dict] = []
    seen_candidates: set[tuple[str, str]] = set()
    seen_lineage: set[tuple[str, str]] = set()
    seen_runs: set[tuple[str, str]] = set()
    for index, entry in enumerate(raw):
        label = f"candidate_lineage[{index}]"
        if not isinstance(entry, dict):
            raise CampaignError(f"{label}: expected an object")
        for key in LINEAGE_FIELDS:
            _require(entry, key, label)
        if not all(_text(entry[key]) for key in LINEAGE_FIELDS):
            raise CampaignError(f"{label}: fields must be non-empty strings")
        package = packages.get(entry["package_id"])
        if package is None:
            raise CampaignError(f"{label}: unknown package_id")
        if package["role"] != "measured":
            raise CampaignError(
                f"{label}: lineage records require a measured package")
        if entry["operator_family"] != package["operator_family"]:
            raise CampaignError(f"{label}: family differs from its package")
        for key in ("source_sha256", "binary_sha256"):
            if not _HEX64.match(entry[key]):
                raise CampaignError(
                    f"{label}: {key} must be 64 lowercase hex")
        candidate_key = (entry["package_id"], entry["candidate_id"])
        if candidate_key in seen_candidates:
            raise CampaignError(f"{label}: duplicate candidate_id")
        seen_candidates.add(candidate_key)
        lineage_key = (entry["operator_family"], entry["lineage_id"])
        if lineage_key in seen_lineage:
            raise CampaignError(f"{label}: duplicate lineage_id")
        seen_lineage.add(lineage_key)
        run_key = (entry["package_id"], entry["run_id"])
        if run_key in seen_runs:
            raise CampaignError(f"{label}: duplicate run_id")
        seen_runs.add(run_key)
        records.append({key: entry[key] for key in LINEAGE_FIELDS})
    declared: dict[str, set[str]] = {}
    for record in records:
        declared.setdefault(record["package_id"], set()).add(
            record["candidate_id"])
    for record in records:
        incumbent = record["incumbent_id"]
        if incumbent != PINNED_BASELINE and incumbent not in declared[
                record["package_id"]]:
            raise CampaignError(
                f"candidate_lineage: {record['package_id']} incumbent "
                f"{incumbent!r} is not a declared candidate id")
    missing = sorted(
        package_id for package_id, package in packages.items()
        if package["role"] == "measured" and package_id not in declared)
    if missing:
        raise CampaignError(
            "candidate_lineage misses measured packages: " + ", ".join(missing))
    return records


def _lineage_sha256(records: list[dict]) -> str:
    payload = json.dumps(sorted(records, key=lambda item: (
        item["package_id"], item["candidate_id"])), sort_keys=True,
        separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _lineage_record(records: list[dict], package_id: str,
                    candidate_id: str) -> dict | None:
    for record in records:
        if (record["package_id"] == package_id
                and record["candidate_id"] == candidate_id):
            return record
    return None


def _verify_duel_pairs(raw_pairs: Any, packages: dict[str, dict],
                       measured_families: set[str],
                       lineage: list[dict] | None = None) -> list[dict]:
    """Validates one pre-registered duel pair per measured family.

    The pair is an identity record, not a kernel description: package, family
    and run/candidate ids only. The package-owned driver produces the document;
    KDA checks that the document joins this frozen record. When the campaign
    declares candidate lineage, the pair must also name the two family-lineage
    ids and agree with the declared run ids.
    """
    if raw_pairs is None:
        return []
    if not isinstance(raw_pairs, list) or not raw_pairs:
        raise CampaignError("duel_pairs must be a non-empty list when present")
    lineage = lineage or []
    pairs: list[dict] = []
    seen_families: set[str] = set()
    seen_duel_runs: set[str] = set()
    for index, entry in enumerate(raw_pairs):
        label = f"duel_pairs[{index}]"
        if not isinstance(entry, dict):
            raise CampaignError(f"{label}: expected an object")
        for key in DUEL_PAIR_FIELDS:
            _require(entry, key, label)
        if not all(_text(entry[key]) for key in DUEL_PAIR_FIELDS):
            raise CampaignError(f"{label}: fields must be non-empty strings")
        package = packages.get(entry["package_id"])
        if package is None:
            raise CampaignError(f"{label}: unknown package_id")
        if package["role"] != "measured":
            raise CampaignError(f"{label}: a duel pair requires a measured package")
        if entry["operator_family"] != package["operator_family"]:
            raise CampaignError(f"{label}: family differs from its package")
        if entry["operator_family"] in seen_families:
            raise CampaignError(f"{label}: duplicate family duel pair")
        seen_families.add(entry["operator_family"])
        if entry["duel_run"] in seen_duel_runs:
            raise CampaignError(f"{label}: duplicate duel_run")
        seen_duel_runs.add(entry["duel_run"])
        if entry["incumbent_run"] == entry["candidate_run"]:
            raise CampaignError(f"{label}: incumbent and candidate runs match")
        if entry["incumbent_id"] == entry["candidate_id"]:
            raise CampaignError(f"{label}: incumbent and candidate ids match")
        if entry["duel_run"] in (entry["incumbent_run"],
                                 entry["candidate_run"]):
            raise CampaignError(f"{label}: duel_run must be a new run")
        if package.get("has_duel_command") is not True:
            raise CampaignError(
                f"{label}: the package task.yaml has no commands.duel")
        record = {key: entry[key] for key in DUEL_PAIR_FIELDS}
        if lineage:
            for key in LINEAGE_PAIR_FIELDS:
                _require(entry, key, label)
            if not all(_text(entry[key]) for key in LINEAGE_PAIR_FIELDS):
                raise CampaignError(
                    f"{label}: lineage ids must be non-empty strings")
            incumbent = _lineage_record(lineage, entry["package_id"],
                                        entry["incumbent_id"])
            candidate = _lineage_record(lineage, entry["package_id"],
                                        entry["candidate_id"])
            if incumbent is None or candidate is None:
                raise CampaignError(
                    f"{label}: a duel arm is not declared in candidate_lineage")
            if candidate["incumbent_id"] != entry["incumbent_id"]:
                raise CampaignError(
                    f"{label}: candidate lineage expects incumbent "
                    f"{candidate['incumbent_id']!r}")
            if incumbent["run_id"] != entry["incumbent_run"]:
                raise CampaignError(
                    f"{label}: incumbent run differs from its lineage record")
            if candidate["run_id"] != entry["candidate_run"]:
                raise CampaignError(
                    f"{label}: candidate run differs from its lineage record")
            if incumbent["lineage_id"] != entry["incumbent_lineage_id"]:
                raise CampaignError(
                    f"{label}: incumbent_lineage_id does not match the record")
            if candidate["lineage_id"] != entry["candidate_lineage_id"]:
                raise CampaignError(
                    f"{label}: candidate_lineage_id does not match the record")
            for key in LINEAGE_PAIR_FIELDS:
                record[key] = entry[key]
        pairs.append(record)
    missing = sorted(measured_families - seen_families)
    extra = sorted(seen_families - measured_families)
    if missing:
        raise CampaignError(
            "duel_pairs: missing measured families " + ", ".join(missing))
    if extra:
        raise CampaignError(
            "duel_pairs: non-measured families " + ", ".join(extra))
    return pairs


def _verify_variance_pilot(raw_pilot: Any, base: Path,
                           workspace: Path | None,
                           policy: dict) -> dict | None:
    """Validates the pre-campaign A/A estimator pilot and its binding."""
    if raw_pilot is None:
        return None
    if not isinstance(raw_pilot, dict):
        raise CampaignError("variance_pilot must be an object")
    for key in ("path", "sha256", "chosen_estimator"):
        _require(raw_pilot, key, "variance_pilot")
    if not _text(raw_pilot["path"]):
        raise CampaignError("variance_pilot.path must be a non-empty string")
    if raw_pilot["chosen_estimator"] not in AA_ESTIMATORS:
        raise CampaignError(
            "variance_pilot.chosen_estimator must be one of "
            + ", ".join(sorted(AA_ESTIMATORS)))
    if raw_pilot["chosen_estimator"] != policy.get("aa_estimator"):
        raise CampaignError(
            "variance_pilot.chosen_estimator must equal policy.aa_estimator")
    pilot_path = Path(raw_pilot["path"])
    if not pilot_path.is_absolute():
        pilot_path = (base / pilot_path).resolve()
    if workspace is not None:
        ws = workspace.resolve()
        if pilot_path == ws or pilot_path.is_relative_to(ws):
            raise CampaignError(
                "variance_pilot.path must be outside the task workspace")
    if not pilot_path.is_file():
        raise CampaignError("variance_pilot.path is not a file")
    actual = _sha256(pilot_path)
    if raw_pilot["sha256"] != actual:
        raise CampaignError("variance_pilot.sha256 does not match")
    try:
        payload = json.loads(pilot_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CampaignError(f"variance_pilot unreadable: {exc}") from exc
    if not isinstance(payload, dict):
        raise CampaignError("variance_pilot: expected an object")
    if payload.get("chosen_estimator") != raw_pilot["chosen_estimator"]:
        raise CampaignError(
            "variance_pilot file chosen_estimator does not match the manifest")
    return {
        "path": str(pilot_path),
        "sha256": actual,
        "chosen_estimator": raw_pilot["chosen_estimator"],
    }


def load(path: str | Path, workspace: str | Path | None = None) -> dict:
    """Loads and verifies a campaign manifest; returns its frozen contract."""
    manifest_path = Path(path).resolve()
    if workspace is not None:
        ws = Path(workspace).resolve()
        if manifest_path == ws or manifest_path.is_relative_to(ws):
            raise CampaignError(
                f"campaign manifest must be outside the task workspace: "
                f"{manifest_path}")
    try:
        text = manifest_path.read_text(encoding="utf-8")
        if manifest_path.suffix.lower() in (".yaml", ".yml"):
            raw = yaml.safe_load(text)
        else:
            raw = json.loads(text)
    except (OSError, UnicodeDecodeError, yaml.YAMLError,
            json.JSONDecodeError) as exc:
        raise CampaignError(f"campaign manifest unreadable: {exc}") from exc
    if not isinstance(raw, dict):
        raise CampaignError("campaign manifest: expected an object")
    campaign_id = _require(raw, "campaign_id", "campaign manifest")
    if not _text(campaign_id):
        raise CampaignError("campaign_id must be a non-empty string")
    kda_commit = _require(raw, "kda_commit", "campaign manifest")
    if not _text(kda_commit):
        raise CampaignError("kda_commit must be a non-empty string")
    wiki_commit = raw.get("wiki_commit")
    if wiki_commit is not None and not _text(wiki_commit):
        raise CampaignError("wiki_commit must be a string or null")
    packages_raw = _require(raw, "evaluator_packages", "campaign manifest")
    if not isinstance(packages_raw, list) or not packages_raw:
        raise CampaignError("evaluator_packages must be a non-empty list")
    base = manifest_path.parent
    packages: dict[str, dict] = {}
    for index, entry in enumerate(packages_raw):
        label = f"evaluator_packages[{index}]"
        if not isinstance(entry, dict):
            raise CampaignError(f"{label}: expected an object")
        for key in ("package_id", "path", "operator_family", "role",
                    "manifest_sha256", "task_yaml_sha256"):
            _require(entry, key, label)
        if not _text(entry["package_id"]) or not _text(entry["path"]):
            raise CampaignError(f"{label}: package_id/path must be strings")
        if entry["role"] not in PACKAGE_ROLES:
            raise CampaignError(f"{label}: role must be measured or test")
        if entry["package_id"] in packages:
            raise CampaignError(f"{label}: duplicate package_id")
        packages[entry["package_id"]] = _verify_package(entry, base, label)
    workloads_raw = _require(raw, "workloads", "campaign manifest")
    if not isinstance(workloads_raw, list) or not workloads_raw:
        raise CampaignError("workloads must be a non-empty list")
    workloads: list[dict] = []
    names: set[str] = set()
    for index, entry in enumerate(workloads_raw):
        label = f"workloads[{index}]"
        if not isinstance(entry, dict):
            raise CampaignError(f"{label}: expected an object")
        for key in ("name", "package_id", "workload", "operator_family",
                    "library", "chip", "sdk", "dtype", "shape", "role"):
            _require(entry, key, label)
        if not all(_text(entry[key]) for key in (
                "name", "package_id", "workload", "operator_family", "library",
                "chip", "sdk", "dtype", "shape")):
            raise CampaignError(f"{label}: text fields must be non-empty")
        if entry["role"] not in ROLES:
            raise CampaignError(f"{label}: role must be probe/validation/test")
        if entry["name"] in names:
            raise CampaignError(f"{label}: duplicate workload name")
        names.add(entry["name"])
        package = packages.get(entry["package_id"])
        if package is None:
            raise CampaignError(f"{label}: unknown package_id")
        if entry["operator_family"] != package["operator_family"]:
            raise CampaignError(f"{label}: family differs from its package")
        if package["role"] == "test" and entry["role"] != "test":
            raise CampaignError(f"{label}: test package workloads are test-only")
        if package["role"] == "measured" and entry["role"] == "test":
            raise CampaignError(f"{label}: measured package cannot host test")
        if entry["workload"] not in package["workloads"]:
            raise CampaignError(
                f"{label}: workload is not declared by its package")
        workloads.append({key: entry[key] for key in (
            "name", "package_id", "workload", "operator_family", "library",
            "chip", "sdk", "dtype", "shape", "role")})
    measured_families = {entry["operator_family"] for entry in packages.values()
                         if entry["role"] == "measured"}
    test_families = {entry["operator_family"] for entry in packages.values()
                     if entry["role"] == "test"}
    if len(measured_families) < 2:
        raise CampaignError("campaign needs at least two measured families")
    if not test_families:
        raise CampaignError("campaign needs one unseen test family")
    if measured_families & test_families:
        raise CampaignError("measured and test families must be disjoint")
    measured_names = {workload["name"] for workload in workloads
                      if workload["role"] != "test"}
    test_names = {workload["name"] for workload in workloads
                  if workload["role"] == "test"}
    if not measured_names:
        raise CampaignError("campaign needs measured workloads")
    if not test_names:
        raise CampaignError("campaign needs test workloads")
    if measured_names & test_names:
        raise CampaignError("a workload cannot be both measured and test")
    lineage = _verify_candidate_lineage(raw.get("candidate_lineage"), packages)
    duel_pairs = _verify_duel_pairs(raw.get("duel_pairs"), packages,
                                   measured_families, lineage)
    declared_split = _require(raw, "split_sha256", "campaign manifest")
    actual_split = split_sha256(workloads)
    if declared_split != actual_split:
        raise CampaignError(
            "split_sha256 does not match the canonical workload list")
    budget = _require(raw, "budget", "campaign manifest")
    if not isinstance(budget, dict):
        raise CampaignError("budget must be an object")
    for key in ("wall_min", "gpu_minutes", "attempts", "k_repeats",
                "paired_items", "mde_pct"):
        _require(budget, key, "budget")
    for key in ("wall_min", "gpu_minutes", "attempts", "mde_pct"):
        if not _number(budget[key], positive=True):
            raise CampaignError(f"budget.{key} must be positive")
    if not isinstance(budget["k_repeats"], int) or isinstance(
            budget["k_repeats"], bool) or budget["k_repeats"] < 1:
        raise CampaignError("budget.k_repeats must be a positive integer")
    if not isinstance(budget["paired_items"], int) or isinstance(
            budget["paired_items"], bool) or budget["paired_items"] < 1:
        raise CampaignError("budget.paired_items must be a positive integer")
    if budget["k_repeats"] < 3 and budget["paired_items"] < 20:
        raise CampaignError("campaign needs k_repeats >= 3 or paired_items >= 20")
    arms = budget.get("measured_arms")
    if not isinstance(arms, list) or not arms or not all(
            _text(item) for item in arms):
        raise CampaignError("budget.measured_arms must be a non-empty list")
    expected_items = len(measured_names) * len(arms) * budget["k_repeats"]
    if budget["paired_items"] != expected_items:
        raise CampaignError(
            f"budget.paired_items {budget['paired_items']} != measured "
            f"workloads x arms x repeats {expected_items}")
    if "tokens" in budget and not (
            isinstance(budget["tokens"], int)
            and not isinstance(budget["tokens"], bool)
            and budget["tokens"] >= 0) and budget["tokens"] != "not_instrumented":
        raise CampaignError("budget.tokens must be an integer or not_instrumented")
    policy = _require(raw, "policy", "campaign manifest")
    if not isinstance(policy, dict):
        raise CampaignError("policy must be an object")
    if policy.get("rule") == PER_SHAPE_FLOOR_RULE:
        _require(policy, "aa_estimator", "policy")
    else:
        for key in ("promotion", "aa_estimator", "tie_pct", "lambda",
                    "broken_fraction_max", "guard_weights"):
            _require(policy, key, "policy")
        if not isinstance(policy["guard_weights"], dict):
            raise CampaignError("policy.guard_weights must be an object")
    if policy["aa_estimator"] not in AA_ESTIMATORS:
        raise CampaignError(
            "policy.aa_estimator must be one of "
            + ", ".join(sorted(AA_ESTIMATORS)))
    build_guard_policy = policy.get("build_guard")
    if build_guard_policy is not None:
        if not isinstance(build_guard_policy, dict):
            raise CampaignError("policy.build_guard must be an object")
        if build_guard_policy.get("required") not in (None, True, False):
            raise CampaignError("policy.build_guard.required must be boolean")
        idle = build_guard_policy.get("idle_rebuild", "optional")
        if idle not in ("required", "optional"):
            raise CampaignError(
                "policy.build_guard.idle_rebuild must be required or optional")
        build_guard_policy = {
            "required": build_guard_policy.get("required", False) is True,
            "idle_rebuild": idle,
        }
    variance_pilot = _verify_variance_pilot(
        raw.get("variance_pilot"), base,
        Path(workspace).resolve() if workspace is not None else None, policy)
    selection = _require(raw, "selection", "campaign manifest")
    if not isinstance(selection, dict):
        raise CampaignError("selection must be an object")
    if not _text(selection.get("decision_ledger")):
        raise CampaignError("selection.decision_ledger is required")
    if selection.get("required_for_test") is not True:
        raise CampaignError("selection.required_for_test must be true")
    return {
        "campaign_id": campaign_id,
        "manifest_path": str(manifest_path),
        "manifest_sha256": _sha256(manifest_path),
        "split_sha256": actual_split,
        "kda_commit": kda_commit,
        "wiki_commit": wiki_commit,
        "packages": packages,
        "workloads": workloads,
        "measured_families": sorted(measured_families),
        "test_families": sorted(test_families),
        "duel_pairs": duel_pairs,
        "candidate_lineage": lineage,
        "candidate_lineage_sha256": (_lineage_sha256(lineage)
                                     if lineage else None),
        "variance_pilot": variance_pilot,
        "budget": budget,
        "policy": policy,
        "build_guard": build_guard_policy,
        "selection": selection,
    }


def check_stage(contract: dict, role: str, workload_names: Iterable[str],
                selection: dict | None = None,
                package_id: str | None = None,
                strict: bool = True,
                require_selection: bool = True) -> list[str]:
    """Returns split/selection violations for one stage.

    `workload_names` are the package workload names from the declared JSON.
    `package_id` disambiguates packages that share a workload name (for
    example both measured fixtures having `main`). `strict` applies to the
    test role: a benchmark/selection stage requires the exact test workload
    set; a correctness matrix may contain package extras (same test family)
    as long as every test workload is present. `require_selection` exists for
    the pre-freeze check, which runs before a selection decision can exist;
    the formal test stage always passes a selection.
    """
    problems: list[str] = []
    if role not in ROLES:
        return [f"role: expected probe/validation/test, got {role!r}"]
    names = [name for name in workload_names if _text(name)]
    if not names:
        return ["workloads: the declared stage has no workload names"]
    entries = [workload for workload in contract["workloads"]
               if package_id is None or workload["package_id"] == package_id]
    if package_id is not None and not entries:
        return [f"package {package_id} has no campaign workloads"]
    extras: set[str] = set()
    if package_id is not None:
        extras = set(contract["packages"][package_id].get(
            "validation_extras", []))
    mapped: dict[str, dict] = {}
    for name in names:
        matches = [entry for entry in entries
                   if entry["workload"] == name]
        if not matches:
            if role in ("probe", "validation") and name in extras:
                continue
            if role == "test" and not strict:
                continue
            problems.append(f"workload {name!r} is not in the campaign")
            continue
        if len(matches) > 1:
            problems.append(
                f"workload {name!r} is ambiguous; pass package_id")
            continue
        mapped[name] = matches[0]
    if role == "test":
        test_entries = [entry for entry in entries if entry["role"] == "test"]
        test_workloads = {entry["workload"] for entry in test_entries}
        missing = sorted(test_workloads - set(mapped))
        extra = sorted(set(names) - test_workloads)
        if missing:
            problems.append("test workloads missing: " + ", ".join(missing))
        if strict and extra:
            problems.append("non-test workloads in the test stage: "
                            + ", ".join(extra))
        if not strict:
            # Correctness matrices may include same-family edge shapes; they
            # are not benchmark/selection workloads. All test workloads must
            # still be present.
            pass
        if selection is None:
            if require_selection:
                problems.append("test stage requires a selection decision")
        else:
            if selection.get("campaign_id") != contract["campaign_id"]:
                problems.append("selection campaign_id does not match")
            if selection.get("phase") != "selection":
                problems.append("selection phase must be 'selection'")
            selected = selection.get("selected")
            if not isinstance(selected, list) or not selected:
                problems.append("selection.selected must be a non-empty list")
            else:
                for index, item in enumerate(selected):
                    if not isinstance(item, dict) or not _text(
                            item.get("candidate_id")):
                        problems.append(
                            f"selection.selected[{index}] needs candidate_id")
                problems.extend(check_selection_lineage(contract, selection))
        return problems
    allowed_roles = {"probe"} if role == "probe" else {"probe", "validation"}
    for name, entry in mapped.items():
        if entry["role"] == "test":
            problems.append(
                f"test workload {name!r} in a {role} stage")
        elif entry["role"] not in allowed_roles:
            problems.append(f"workload {name!r} is not allowed for {role}")
    return problems


def check_duel_pair(contract: dict, package_id: str,
                    document: dict) -> list[str]:
    """Returns violations of the frozen campaign duel pair.

    The pair is pre-registered in the manifest. The document must name the
    same package/family/run/candidate ids, and its workloads must belong to
    the measured package, never to the test family.
    """
    problems: list[str] = []
    pairs = contract.get("duel_pairs") or []
    pair = next((item for item in pairs
                 if item.get("package_id") == package_id), None)
    if pair is None:
        return [f"no frozen duel pair for package {package_id!r}"]
    if not isinstance(document, dict):
        return ["duel: expected a JSON object"]
    package = contract["packages"].get(package_id)
    if package is None or package.get("role") != "measured":
        problems.append(f"package {package_id!r} is not a measured package")
        package = package or {}
    expected = {
        "run_id": pair["duel_run"],
        "incumbent_id": pair["incumbent_id"],
        "candidate_id": pair["candidate_id"],
        "incumbent_run": pair["incumbent_run"],
        "candidate_run": pair["candidate_run"],
        "duel_build_run": pair["duel_build_run"],
    }
    for key, value in expected.items():
        if document.get(key) != value:
            problems.append(
                f"{key}: {document.get(key)!r} does not match frozen {value!r}")
    lineage = contract.get("candidate_lineage") or []
    if lineage:
        arms = document.get("arms")
        if not isinstance(arms, dict):
            problems.append("arms: expected an object for the lineage check")
        else:
            for side, candidate_id in (
                    ("incumbent", pair["incumbent_id"]),
                    ("candidate", pair["candidate_id"])):
                record = _lineage_record(lineage, package_id, candidate_id)
                if record is None:
                    problems.append(
                        f"arms.{side}: no candidate_lineage record")
                    continue
                arm = arms.get(side)
                if not isinstance(arm, dict):
                    problems.append(f"arms.{side}: expected an object")
                    continue
                for key in ("source_sha256", "binary_sha256"):
                    if arm.get(key) != record[key]:
                        problems.append(
                            f"arms.{side}.{key}: does not match the declared "
                            "candidate_lineage hash")
    task_package = document.get("task_package")
    if not isinstance(task_package, dict):
        problems.append("task_package: expected an object")
    else:
        if task_package.get("package_id") != package_id:
            problems.append("task_package.package_id: does not match the pair")
        if task_package.get("task_yaml_sha256") != package.get(
                "task_yaml_sha256"):
            problems.append(
                "task_package.task_yaml_sha256: does not match the package")
    if package.get("role") == "test":
        problems.append("a test package cannot host a campaign duel")
    entries = [workload for workload in contract["workloads"]
               if workload["package_id"] == package_id]
    names = {workload["workload"] for workload in entries}
    for index, workload in enumerate(document.get("workloads") or []):
        name = workload.get("name") if isinstance(workload, dict) else None
        if not _text(name):
            problems.append(f"workloads[{index}]: name is required")
            continue
        if name not in names:
            problems.append(
                f"workload {name!r} is not declared by the measured package")
    return problems


def check_selection_lineage(contract: dict, selection: dict) -> list[str]:
    """Returns violations of the declared candidate lineage in a selection.

    The selection is the decision that feeds the unseen test. When the
    campaign declares lineage, every selected arm must name the declared
    package id, package-local candidate id, family-lineage id and run id.
    """
    problems: list[str] = []
    lineage = contract.get("candidate_lineage") or []
    if not lineage:
        return problems
    selected = selection.get("selected")
    if not isinstance(selected, list):
        return problems
    for index, item in enumerate(selected):
        label = f"selection.selected[{index}]"
        if not isinstance(item, dict):
            continue
        package_id = item.get("package_id")
        candidate_id = item.get("candidate_id")
        lineage_id = item.get("lineage_id")
        run_id = item.get("run_id")
        missing = [key for key, value in (
            ("package_id", package_id), ("candidate_id", candidate_id),
            ("lineage_id", lineage_id), ("run_id", run_id))
            if not _text(value)]
        if missing:
            problems.append(
                f"{label}: candidate_lineage requires " + ", ".join(missing))
            continue
        record = _lineage_record(lineage, package_id, candidate_id)
        if record is None:
            problems.append(
                f"{label}: ({package_id!r}, {candidate_id!r}) is not "
                "declared in candidate_lineage")
            continue
        if record["lineage_id"] != lineage_id:
            problems.append(
                f"{label}: lineage_id {lineage_id!r} does not match the "
                f"declared {record['lineage_id']!r}")
        if record["run_id"] != run_id:
            problems.append(
                f"{label}: run_id {run_id!r} does not match the declared "
                f"{record['run_id']!r}")
    return problems


def _test_workload_names(contract: dict, family: str) -> set[str]:
    """Returns the package-local workload names declared for a test family."""
    return {entry["workload"] for entry in contract.get("workloads") or []
            if entry.get("role") == "test"
            and entry.get("operator_family") == family
            and _text(entry.get("workload"))}


def transfer_diagnosis_problems(contract: dict, decision: dict) -> list[str]:
    """Returns violations of the unseen-test transfer-diagnosis record.

    A held-out test must say why the measured candidate behaved as it did,
    which technique or template was missing, and which experiment comes next.
    The per-workload deltas must be consistent with the candidate and baseline
    medians, and at least one evidence ref must be the test's own raw
    benchmark; the caller with filesystem access grounds that ref. The
    predicate reads only the contract's declared test family/workloads and the
    decision; it names no operator, library, shape or chip.
    """
    problems: list[str] = []
    if not isinstance(decision, dict):
        return ["transfer diagnosis: the test decision must be an object"]
    record = decision.get("transfer_diagnosis")
    if not isinstance(record, dict):
        return ["transfer diagnosis: required object is missing"]
    families = contract.get("test_families") or []
    family = record.get("family")
    if not _text(family):
        problems.append("transfer diagnosis.family is required")
        family = None
    elif family not in families:
        problems.append(
            f"transfer diagnosis.family {family!r} is not a declared test "
            "family")
        family = None
    for key in ("candidate", "baseline"):
        if not _text(record.get(key)):
            problems.append(f"transfer diagnosis.{key} is required")
    declared = _test_workload_names(contract, family) if family else set()
    workloads = record.get("workloads")
    if not isinstance(workloads, list) or not workloads:
        problems.append(
            "transfer diagnosis.workloads must be a non-empty list")
    else:
        seen: set[str] = set()
        for index, workload in enumerate(workloads):
            label = f"transfer diagnosis.workloads[{index}]"
            if not isinstance(workload, dict):
                problems.append(f"{label}: expected an object")
                continue
            name = workload.get("name")
            if not _text(name):
                problems.append(f"{label}: name is required")
                continue
            if name in seen:
                problems.append(f"{label}: duplicate workload {name!r}")
            seen.add(name)
            if declared and name not in declared:
                problems.append(
                    f"{label}: {name!r} is not a declared test workload")
            baseline_ms = workload.get("baseline_ms")
            candidate_ms = workload.get("candidate_ms")
            delta = workload.get("delta_pct")
            if not _number(baseline_ms, positive=True):
                problems.append(f"{label}: baseline_ms must be positive")
            if not _number(candidate_ms, positive=True):
                problems.append(f"{label}: candidate_ms must be positive")
            if not _number(delta):
                problems.append(f"{label}: delta_pct must be a number")
            elif _number(baseline_ms, positive=True) and _number(
                    candidate_ms, positive=True):
                expected = ((baseline_ms - candidate_ms) / baseline_ms
                            * 100.0)
                if abs(delta - expected) > 0.1:
                    problems.append(
                        f"{label}: delta_pct {delta:.4f} does not match "
                        "(baseline_ms - candidate_ms) / baseline_ms * 100 "
                        f"= {expected:.4f}")
        if declared and seen != declared:
            missing = sorted(declared - seen)
            problems.append(
                "transfer diagnosis.workloads must cover the declared test "
                f"workloads; missing {missing}")
    for key in ("likely_cause", "missing_technique"):
        if not _text(record.get(key)):
            problems.append(f"transfer diagnosis.{key} is required")
    refs = record.get("evidence_refs")
    if not isinstance(refs, list) or not refs:
        problems.append(
            "transfer diagnosis.evidence_refs must be a non-empty list")
    else:
        grounded = False
        for index, item in enumerate(refs):
            label = f"transfer diagnosis.evidence_refs[{index}]"
            if not isinstance(item, dict):
                problems.append(f"{label}: expected an object")
                continue
            kind = item.get("kind")
            if kind not in TRANSFER_EVIDENCE_KINDS:
                problems.append(
                    f"{label}: kind must be one of "
                    + ", ".join(sorted(TRANSFER_EVIDENCE_KINDS)))
            if not _text(item.get("ref")):
                problems.append(f"{label}: ref is required")
            if kind == "raw_benchmark" and _text(item.get("ref")):
                grounded = True
        if not grounded:
            problems.append(
                "transfer diagnosis.evidence_refs needs the test's own "
                "raw_benchmark")
    next_experiment = record.get("next_experiment")
    if not isinstance(next_experiment, dict):
        problems.append(
            "transfer diagnosis.next_experiment must be an object")
    else:
        for key in TRANSFER_NEXT_FIELDS:
            if not _text(next_experiment.get(key)):
                problems.append(
                    f"transfer diagnosis.next_experiment.{key} is required")
    return problems


def check_test_decision(contract: dict, decision: dict,
                        selection: dict | None = None) -> list[str]:
    """Returns violations of the candidate lineage in a test decision.

    A test-phase decision may name measured arms when it explains the test
    against the selection; those items must use the declared lineage ids. The
    unseen test package itself is not in the measured lineage. Every test
    decision also carries the required transfer diagnosis.
    """
    problems: list[str] = []
    if not isinstance(decision, dict):
        return ["test decision: expected an object"]
    if decision.get("phase") != "test":
        problems.append("test decision: phase must be 'test'")
    if decision.get("campaign_id") != contract["campaign_id"]:
        problems.append("test decision: campaign_id does not match")
    problems.extend(transfer_diagnosis_problems(contract, decision))
    lineage = contract.get("candidate_lineage") or []
    if not lineage:
        return problems
    selected = decision.get("selected")
    if not isinstance(selected, list) or not selected:
        return problems + ["test decision: selected must be a non-empty list"]
    selected_lineage: set[tuple[str, str]] = set()
    if isinstance(selection, dict):
        for item in selection.get("selected") or []:
            if isinstance(item, dict) and _text(item.get("lineage_id")):
                selected_lineage.add((item.get("package_id"),
                                      item.get("lineage_id")))
    for index, item in enumerate(selected):
        label = f"test decision.selected[{index}]"
        if not isinstance(item, dict):
            problems.append(f"{label}: expected an object")
            continue
        package_id = item.get("package_id")
        if not _text(package_id):
            continue
        package = contract["packages"].get(package_id)
        if package is None or package["role"] != "measured":
            continue
        candidate_id = item.get("candidate_id")
        if not _text(candidate_id):
            problems.append(f"{label}: candidate_id is required")
            continue
        record = _lineage_record(lineage, package_id, candidate_id)
        if record is None:
            problems.append(
                f"{label}: ({package_id!r}, {candidate_id!r}) is not "
                "declared in candidate_lineage")
            continue
        lineage_id = item.get("lineage_id")
        if lineage_id is not None and lineage_id != record["lineage_id"]:
            problems.append(
                f"{label}: lineage_id {lineage_id!r} does not match the "
                f"declared {record['lineage_id']!r}")
        run_id = item.get("run_id")
        if run_id is not None and run_id != record["run_id"]:
            problems.append(
                f"{label}: run_id {run_id!r} does not match the declared "
                f"{record['run_id']!r}")
        if selected_lineage and (package_id, record["lineage_id"]) not in (
                selected_lineage):
            problems.append(
                f"{label}: the measured item is not in the selection")
    return problems


def check_lineage_evidence(contract: dict, spec: dict,
                           spec_path: str | Path) -> dict:
    """Checks the declared lineage against the real formal build manifests.

    Every record names one formal run and its source/binary hashes. This gate
    reads that run's build manifest and refuses a changed source, a changed
    binary or a different candidate id. It runs after the formal builds and
    before the selection; the freeze already bound the declared ids.
    """
    lineage = contract.get("candidate_lineage") or []
    if not lineage:
        raise CampaignError("campaign declares no candidate_lineage")
    if not isinstance(spec, dict):
        raise CampaignError("lineage evidence: expected an object")
    if spec.get("campaign_id") != contract["campaign_id"]:
        raise CampaignError("lineage evidence: campaign_id does not match")
    runs_raw = spec.get("runs")
    if not isinstance(runs_raw, list) or not runs_raw:
        raise CampaignError("lineage evidence: runs must be a non-empty list")
    spec_base = Path(spec_path).resolve().parent
    provided: dict[tuple[str, str], dict] = {}
    guard_records: dict[tuple[str, str], dict] = {}
    run_records: list[dict] = []
    problems: list[str] = []
    for index, entry in enumerate(runs_raw):
        label = f"lineage evidence.runs[{index}]"
        if not isinstance(entry, dict):
            raise CampaignError(f"{label}: expected an object")
        package_id = entry.get("package_id")
        run_id = entry.get("run_id")
        manifest = entry.get("manifest")
        if not _text(package_id) or not _text(run_id):
            raise CampaignError(f"{label}: package_id/run_id are required")
        if isinstance(manifest, str):
            manifest = {"path": manifest}
        if not isinstance(manifest, dict) or not _text(manifest.get("path")):
            raise CampaignError(f"{label}: manifest.path is required")
        path = Path(manifest["path"])
        if not path.is_absolute():
            path = (spec_base / path).resolve()
        record: dict = {"package_id": package_id, "run_id": run_id,
                        "manifest": str(path)}
        guard = entry.get("build_guard")
        if isinstance(guard, str):
            guard = {"path": guard}
        if guard is not None:
            if not isinstance(guard, dict) or not _text(guard.get("path")):
                raise CampaignError(f"{label}: build_guard.path is required")
            guard_path = Path(guard["path"])
            if not guard_path.is_absolute():
                guard_path = (spec_base / guard_path).resolve()
            record["build_guard"] = str(guard_path)
            guard_records[(package_id, run_id)] = {"path": guard_path,
                                                   "declared": guard}
        run_records.append(record)
        if not path.is_file():
            record.update({"passed": False,
                           "problems": ["manifest file does not exist"]})
            problems.append(f"{package_id}/{run_id}: manifest missing")
            continue
        actual_sha = _sha256(path)
        record["sha256"] = actual_sha
        if manifest.get("sha256") is not None and manifest["sha256"] != actual_sha:
            record.update({"passed": False,
                           "problems": ["manifest sha256 does not match"]})
            problems.append(f"{package_id}/{run_id}: manifest sha256 mismatch")
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            record.update({"passed": False, "problems": [f"unreadable: {exc}"]})
            problems.append(f"{package_id}/{run_id}: manifest unreadable")
            continue
        if isinstance(payload, dict) and _text(payload.get("run_id")) and (
                payload["run_id"] != run_id):
            problems.append(
                f"{package_id}/{run_id}: manifest run_id is "
                f"{payload['run_id']!r}")
        provided[(package_id, run_id)] = {
            "payload": payload,
            "sha256": record.get("sha256"),
            "path": str(path),
        }
    for record in lineage:
        key = (record["package_id"], record["run_id"])
        provided_entry = provided.get(key)
        payload = (provided_entry.get("payload")
                   if isinstance(provided_entry, dict) else None)
        if payload is None:
            problems.append(
                f"{key[0]}/{key[1]}: no build manifest for the lineage record")
            continue
        if payload.get("candidate_id") != record["candidate_id"]:
            problems.append(
                f"{key[0]}/{key[1]}: candidate_id "
                f"{payload.get('candidate_id')!r} does not match the record")
        for hash_key in ("source_sha256", "binary_sha256"):
            if payload.get(hash_key) != record[hash_key]:
                problems.append(
                    f"{key[0]}/{key[1]}: {hash_key} does not match the record")
        policy = contract.get("build_guard") or {
            "required": False, "idle_rebuild": "optional"}
        guard = guard_records.get(key)
        if guard is None:
            if policy.get("required"):
                problems.append(
                    f"{key[0]}/{key[1]}: no build guard record")
            continue
        manifest_path = Path(provided_entry["path"])
        guard_check, guard_problems = _check_build_guard(
            guard, manifest_path, payload, provided_entry["sha256"], policy)
        problems.extend(f"{key[0]}/{key[1]}: {problem}"
                        for problem in guard_problems)
        for run_record in run_records:
            if run_record.get("package_id") == key[0] and run_record.get(
                    "run_id") == key[1]:
                run_record["build_guard_check"] = guard_check
                break
    return {
        "campaign_id": contract["campaign_id"],
        "manifest_path": contract["manifest_path"],
        "manifest_sha256": contract["manifest_sha256"],
        "lineage_sha256": contract.get("candidate_lineage_sha256"),
        "spec_path": str(Path(spec_path).resolve()),
        "spec_sha256": _sha256(Path(spec_path).resolve()),
        "runs": run_records,
        "passed": not problems,
        "problems": problems,
    }


def _valid_retry_policy(value: object) -> bool:
    if not isinstance(value, dict):
        return False
    attempts = value.get("max_attempts")
    return (isinstance(attempts, int) and not isinstance(attempts, bool)
            and attempts >= 1
            and value.get("identity_check") == "pre_post")


def _check_determinism(binding: dict, base_dir: Path) -> tuple[dict, list[str]]:
    """Checks a guard's determinism binding against the probe record.

    The guard stores the probe path/hash and a compact copy of the state; the
    campaign re-reads the probe and requires both to agree, so a guard record
    cannot claim determinism evidence that its own probe does not contain.
    """
    record: dict = {"path": None, "sha256": None, "state": None,
                    "retry_policy": None, "passed": False}
    problems: list[str] = []
    if not isinstance(binding, dict):
        return record, ["determinism binding must be an object"]
    raw = binding.get("path")
    if not _text(raw):
        return record, ["determinism binding path is required"]
    path = Path(raw)
    if not path.is_absolute():
        path = (base_dir / path).resolve()
    record["path"] = str(path)
    if not path.is_file():
        return record, ["determinism probe record missing"]
    record["sha256"] = _sha256(path)
    if binding.get("sha256") != record["sha256"]:
        problems.append("determinism probe sha256 does not match the binding")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return record, problems + [f"determinism probe unreadable: {exc}"]
    if not isinstance(payload, dict):
        return record, problems + ["determinism probe: expected an object"]
    if payload.get("schema") not in ("kda-build-determinism/1",
                                     "kda-build-determinism/2"):
        problems.append(
            "determinism probe schema is not kda-build-determinism/1 or /2")
    state = payload.get("state")
    record["state"] = state
    record["retry_policy"] = payload.get("retry_policy")
    if state not in ("deterministic", "nondeterministic", "not_tested"):
        problems.append("determinism probe state is unknown")
    if binding.get("state") != state:
        problems.append("determinism state does not match the binding")
    if binding.get("retry_policy") != payload.get("retry_policy"):
        problems.append("determinism retry policy does not match the binding")
    if payload.get("schema") == "kda-build-determinism/2":
        sampling = payload.get("sampling")
        record["sampling"] = sampling
        if binding.get("sampling") != sampling:
            problems.append(
                "determinism sampling does not match the binding")
        if not isinstance(sampling, dict):
            problems.append("determinism probe has no sampling policy")
        else:
            pair_results = payload.get("pair_results")
            if not isinstance(pair_results, list):
                problems.append(
                    "determinism probe has no per-pair results")
            elif sampling.get("pairs_completed") != len(pair_results):
                problems.append(
                    "determinism pairs_completed does not match the "
                    "per-pair results")
            elif state == "deterministic" and not all(
                    isinstance(pair, dict) and pair.get("equal") is True
                    for pair in pair_results):
                problems.append(
                    "a deterministic claim has a non-equal pair result")
        if state == "deterministic" and isinstance(sampling, dict):
            completed = sampling.get("pairs_completed")
            minimum = sampling.get("min_pairs")
            if (not isinstance(completed, int)
                    or isinstance(completed, bool)
                    or not isinstance(minimum, int)
                    or isinstance(minimum, bool)
                    or completed < minimum or minimum < 4):
                problems.append(
                    "a deterministic claim needs at least the declared "
                    "minimum of 4 equal pairs")
            if sampling.get("confidence") != "sampled":
                problems.append(
                    "a deterministic claim needs confidence 'sampled'")
            if sampling.get("escalation") != \
                    "conflict_marks_nondeterministic":
                problems.append(
                    "determinism escalation rule is not the declared one")
        elif state == "nondeterministic":
            if sampling.get("confidence") != "conflict":
                problems.append(
                    "a nondeterministic probe needs confidence 'conflict'")
    compiler = payload.get("compiler")
    if not isinstance(compiler, dict) or compiler.get("found") is not True:
        problems.append("determinism probe has no compiler identity")
    if state == "nondeterministic" and not _valid_retry_policy(
            payload.get("retry_policy")):
        problems.append(
            "nondeterministic probe lacks a retry policy with max_attempts "
            "and identity_check pre_post")
    record["passed"] = not problems
    record["problems"] = problems
    return record, problems


def _check_build_guard(entry: dict, manifest_path: Path,
                       manifest: dict, manifest_sha256: str,
                       policy: dict) -> tuple[dict, list[str]]:
    """Checks one formal build's guard record against its build manifest."""
    path = Path(entry["path"])
    record: dict = {"path": str(path), "sha256": None, "passed": False}
    problems: list[str] = []
    if not path.is_file():
        return record, ["build guard record missing"]
    record["sha256"] = _sha256(path)
    try:
        guard = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return record, [f"build guard unreadable: {exc}"]
    if not isinstance(guard, dict):
        return record, ["build guard: expected an object"]
    declared_sha = entry.get("declared", {}).get("sha256")
    if declared_sha is not None and declared_sha != record["sha256"]:
        problems.append("build guard sha256 does not match the spec")
    if guard.get("schema") != "kda-build-guard/1":
        problems.append("build guard schema is not kda-build-guard/1")
    if guard.get("passed") is not True:
        problems.append("build guard did not pass")
    phases = guard.get("phases")
    if not isinstance(phases, dict):
        return record, problems + ["build guard has no phases"]
    pre = phases.get("pre")
    if not isinstance(pre, dict) or pre.get("clear") is not True:
        problems.append("build guard pre phase is not clear")
    post = phases.get("post")
    if not isinstance(post, dict) or post.get("passed") is not True:
        problems.append("build guard post phase did not pass")
    else:
        if post.get("manifest_sha256") != manifest_sha256:
            problems.append("guard manifest sha256 does not match the build")
        if post.get("source_sha256") != manifest.get("source_sha256"):
            problems.append("guard source sha256 does not match the build")
        if post.get("binary_sha256") != manifest.get("binary_sha256"):
            problems.append("guard binary sha256 does not match the build")
        guard_manifest = post.get("manifest")
        if not _text(guard_manifest) or str(
                Path(guard_manifest).resolve()) != str(manifest_path):
            problems.append("guard names a different build manifest")
    if policy.get("idle_rebuild") == "required":
        rebuild = phases.get("rebuild")
        if not isinstance(rebuild, dict) or rebuild.get("matched") is not True:
            problems.append("build guard idle rebuild did not match")
        elif isinstance(post, dict):
            if rebuild.get("rebuilt_source_sha256") != post.get(
                    "source_sha256"):
                problems.append("rebuild source sha256 differs")
            if rebuild.get("rebuilt_binary_sha256") != post.get(
                    "binary_sha256"):
                problems.append("rebuild binary sha256 differs")
    replay = guard.get("replay")
    replay = replay if isinstance(replay, dict) else None
    determinism = guard.get("determinism")
    if determinism is not None:
        det_record, det_problems = _check_determinism(determinism, path.parent)
        record["determinism"] = det_record
        problems.extend(det_problems)
    if replay is not None and replay.get("mode") == "not_required":
        if determinism is None:
            problems.append(
                "a not_required replay has no determinism probe")
        elif not isinstance(determinism, dict) or determinism.get(
                "state") != "nondeterministic":
            problems.append(
                "a not_required replay requires a nondeterministic toolchain")
        elif not _valid_retry_policy(determinism.get("retry_policy")):
            problems.append(
                "a not_required replay requires a retry policy")
    record["passed"] = not problems
    record["problems"] = problems
    return record, problems


def build_freeze(contract: dict, preflight_path: str | Path,
                 preflight: dict, *, kda_commit: str, wiki_commit: str | None,
                 tool_sha256: str, tool_files: dict[str, str],
                 dirty: bool | None,
                 frozen_at: str | None = None) -> dict:
    """Builds the freeze record for a final manifest and checked preflight.

    The freeze names the exact code that produced the campaign: a full
    checkout commit, its dirty flag and the combined provenance tool content
    (plus each tool file's hash). A post-freeze tool edit is therefore visible
    as a hash change, not inferred from a checkout label. The preflight binding
    is checked here so a freeze without a passing preflight cannot be written.
    """
    if not _text(kda_commit) or not _COMMIT40.match(kda_commit):
        raise CampaignError("freeze: kda_commit must be a full 40-hex commit")
    if wiki_commit is not None and not _text(wiki_commit):
        raise CampaignError("freeze: wiki_commit must be a string or null")
    if not isinstance(dirty, bool):
        raise CampaignError("freeze: dirty must be a boolean")
    if not _text(tool_sha256) or not HEX64.match(tool_sha256):
        raise CampaignError("freeze: tool_sha256 must be 64 lowercase hex")
    if not isinstance(tool_files, dict) or not tool_files or not all(
            _text(name) and isinstance(value, str) and HEX64.match(value)
            for name, value in tool_files.items()):
        raise CampaignError(
            "freeze: tool_files must map names to 64 lowercase hex")
    path = Path(preflight_path).resolve()
    if not path.is_file():
        raise CampaignError("freeze: the preflight file does not exist")
    if not isinstance(preflight, dict):
        raise CampaignError("freeze: the preflight record must be an object")
    binding = {
        "path": str(path),
        "sha256": _sha256(path),
        "campaign_id": preflight.get("campaign_id"),
        "manifest_sha256": preflight.get("manifest_sha256"),
        "passed": preflight.get("passed"),
    }
    preflight_problems = _check_freeze_preflight(contract,
                                                 {"preflight": binding})
    if preflight_problems:
        raise CampaignError(
            "freeze: the preflight is not valid: "
            + "; ".join(preflight_problems))
    packages = {}
    for package_id, package in contract["packages"].items():
        packages[package_id] = {
            "path": package["path"],
            "role": package["role"],
            "operator_family": package["operator_family"],
            "manifest_sha256": package["manifest_sha256"],
            "task_yaml_sha256": package["task_yaml_sha256"],
            "evaluator_hashes": dict(package["evaluator_hashes"]),
            "held_out_sha256": package.get("held_out_sha256"),
        }
    record = {
        "schema": "kda-campaign-freeze/2",
        "campaign_id": contract["campaign_id"],
        "manifest_path": contract["manifest_path"],
        "manifest_sha256": contract["manifest_sha256"],
        "split_sha256": contract["split_sha256"],
        "kda_commit": kda_commit,
        "wiki_commit": wiki_commit,
        "tool_sha256": tool_sha256,
        "tool_files": dict(sorted(tool_files.items())),
        "dirty": dirty,
        "variance_pilot": contract.get("variance_pilot"),
        "candidate_lineage_sha256": contract.get("candidate_lineage_sha256"),
        "preflight": binding,
        "packages": packages,
        "frozen_at": (frozen_at if frozen_at is not None else
                      _utc_now()),
    }
    problems = check_freeze(contract, record, tool_sha256=tool_sha256,
                            tool_files=tool_files)
    if problems:
        raise CampaignError(
            "freeze: the new record does not check: " + "; ".join(problems))
    return record


def _utc_now() -> str:
    import datetime
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def check_freeze(contract: dict, freeze: Any, *,
                 tool_sha256: str | None = None,
                 tool_files: dict[str, str] | None = None) -> list[str]:
    """Returns violations of the recorded campaign freeze.

    The freeze record is written once, after the manifest and every bound
    package/task/evaluator file are final. Every formal family checks the
    campaign's current manifest hash and package hashes against it; an edit
    after the freeze is a new campaign, not a retry. When the caller supplies
    the current provenance tool content, the freeze must name the same
    content, so a post-freeze tool edit is a freeze failure.
    """
    problems: list[str] = []
    if not isinstance(freeze, dict):
        return ["freeze: expected a JSON object"]
    for key in ("campaign_id", "manifest_sha256", "kda_commit", "frozen_at",
                "packages"):
        if key not in freeze:
            problems.append(f"freeze: {key} is required")
    if problems:
        return problems
    if freeze.get("campaign_id") != contract.get("campaign_id"):
        problems.append("freeze.campaign_id does not match the campaign")
    if freeze.get("manifest_sha256") != contract.get("manifest_sha256"):
        problems.append(
            "freeze.manifest_sha256 does not match the current manifest")
    if freeze.get("kda_commit") != contract.get("kda_commit"):
        problems.append("freeze.kda_commit does not match the campaign")
    if not isinstance(freeze.get("kda_commit"), str) or not _COMMIT40.match(
            freeze["kda_commit"]):
        problems.append("freeze.kda_commit is not a full 40-hex commit")
    if "dirty" in freeze and not isinstance(freeze.get("dirty"), bool):
        problems.append("freeze.dirty must be a boolean")
    if freeze.get("wiki_commit") != contract.get("wiki_commit"):
        problems.append("freeze.wiki_commit does not match the campaign")
    declared_tool = freeze.get("tool_sha256")
    if declared_tool is not None or tool_sha256 is not None:
        if not isinstance(declared_tool, str) or not HEX64.match(
                declared_tool):
            problems.append(
                "freeze.tool_sha256 must be 64 lowercase hex when declared")
        elif tool_sha256 is not None and declared_tool != tool_sha256:
            problems.append(
                "freeze.tool_sha256 differs from the current tool content")
        declared_files = freeze.get("tool_files")
        if not isinstance(declared_files, dict) or not declared_files:
            problems.append("freeze.tool_files must be a non-empty object")
        else:
            if not all(_text(name) and isinstance(value, str)
                       and HEX64.match(value)
                       for name, value in declared_files.items()):
                problems.append(
                    "freeze.tool_files must map names to 64 lowercase hex")
            if tool_files is not None:
                for name in sorted(set(declared_files) | set(tool_files)):
                    if declared_files.get(name) != tool_files.get(name):
                        problems.append(
                            f"freeze.tool_files[{name}] differs from the "
                            "current tool content")
    packages = freeze.get("packages")
    if not isinstance(packages, dict):
        problems.append("freeze.packages must be an object")
        return problems
    for package_id, package in contract["packages"].items():
        recorded = packages.get(package_id)
        if not isinstance(recorded, dict):
            problems.append(f"freeze.packages: missing {package_id}")
            continue
        for key in ("manifest_sha256", "task_yaml_sha256",
                    "evaluator_hashes"):
            if recorded.get(key) != package.get(key):
                problems.append(
                    f"freeze.packages[{package_id}].{key} does not match")
    extra = sorted(set(packages) - set(contract["packages"]))
    if extra:
        problems.append("freeze.packages has unknown packages: "
                        + ", ".join(extra))
    lineage_sha = contract.get("candidate_lineage_sha256")
    if lineage_sha is not None:
        if freeze.get("candidate_lineage_sha256") != lineage_sha:
            problems.append(
                "freeze.candidate_lineage_sha256 does not match the manifest")
    elif freeze.get("candidate_lineage_sha256") is not None:
        problems.append(
            "freeze.candidate_lineage_sha256 is set but the manifest declares "
            "no candidate_lineage")
    problems.extend(_check_freeze_preflight(contract, freeze))
    return problems


def _check_freeze_preflight(contract: dict, freeze: dict) -> list[str]:
    """Verifies the freeze binds a passing preflight record.

    The preflight is the gate between development pretests and the first
    formal stage. A freeze without it is not a valid freeze.
    """
    problems: list[str] = []
    binding = freeze.get("preflight")
    if not isinstance(binding, dict):
        return ["freeze.preflight is required"]
    for key in ("path", "sha256", "campaign_id", "manifest_sha256",
                "passed"):
        if key not in binding:
            problems.append(f"freeze.preflight: {key} is required")
    if problems:
        return problems
    path = Path(binding["path"])
    if not path.is_absolute():
        problems.append("freeze.preflight.path must be absolute")
        return problems
    if not path.is_file():
        problems.append("freeze.preflight.path is not a file")
        return problems
    if binding["sha256"] != _sha256(path):
        problems.append("freeze.preflight.sha256 does not match")
        return problems
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        problems.append(f"freeze.preflight record unreadable: {exc}")
        return problems
    if not isinstance(record, dict):
        problems.append("freeze.preflight record: expected an object")
        return problems
    if binding["campaign_id"] != contract["campaign_id"] or record.get(
            "campaign_id") != contract["campaign_id"]:
        problems.append("freeze.preflight campaign_id does not match")
    if binding["manifest_sha256"] != contract["manifest_sha256"] or record.get(
            "manifest_sha256") != contract["manifest_sha256"]:
        problems.append("freeze.preflight manifest_sha256 does not match")
    if binding["passed"] is not True or record.get("passed") is not True:
        problems.append("freeze.preflight is not a passing preflight")
    if record.get("split_sha256") != contract["split_sha256"]:
        problems.append("freeze.preflight split_sha256 does not match")
    packages = record.get("packages")
    if not isinstance(packages, dict):
        problems.append("freeze.preflight record has no packages object")
    else:
        missing = sorted(set(contract["packages"]) - set(packages))
        extra = sorted(set(packages) - set(contract["packages"]))
        if missing:
            problems.append("freeze.preflight record misses packages: "
                            + ", ".join(missing))
        if extra:
            problems.append("freeze.preflight record has unknown packages: "
                            + ", ".join(extra))
    return problems


_ENV_REFERENCE = re.compile(
    r"\$(?:\{([A-Za-z_][A-Za-z0-9_]*)\}|([A-Za-z_][A-Za-z0-9_]*))")


def _command_variables(command: str) -> list[str]:
    """Returns the shell variable names a command string expands, in order."""
    names: list[str] = []
    for match in _ENV_REFERENCE.finditer(command):
        name = match.group(1) or match.group(2)
        if name not in names:
            names.append(name)
    return names


def _preflight_json(path: Path, label: str) -> dict:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CampaignError(f"{label}: unreadable: {exc}") from exc
    if not isinstance(payload, dict):
        raise CampaignError(f"{label}: expected an object")
    return payload


def _preflight_workloads(payload: dict, label: str) -> list[str]:
    entries = payload.get("workloads")
    if not isinstance(entries, list):
        raise CampaignError(f"{label}: workloads must be a list")
    names: list[str] = []
    for entry in entries:
        name = entry.get("name") if isinstance(entry, dict) else None
        if not _text(name):
            raise CampaignError(f"{label}: a workload has no name")
        names.append(name)
    if not names:
        raise CampaignError(f"{label}: no named workloads")
    return names


def _env_map(raw: Any, label: str) -> dict[str, str]:
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise CampaignError(f"{label}: expected an object")
    for key, value in raw.items():
        if not _text(key) or not _text(value):
            raise CampaignError(
                f"{label}: every name must map to a non-empty string")
    return dict(raw)


def preflight(contract: dict, spec: dict,
              spec_path: str | Path) -> dict:
    """Checks the development pretest artifacts before a campaign freeze.

    The preflight reuses the stage and duel-pair checks on development
    artifacts: every bound package's correctness and benchmark workload sets
    are checked with `check_stage` semantics (measured correctness includes
    the declared validation extras; a test correctness may include same-family
    edge shapes; a benchmark must be exact), every measured package's
    development duel is checked against the frozen pair, and every shell
    variable a package command expands must be declared non-empty in the
    environment record the campaign driver exports. The returned record binds
    the input paths and hashes; `check_freeze` refuses a freeze that does not
    contain a passing record.
    """
    if not isinstance(spec, dict):
        raise CampaignError("preflight spec: expected an object")
    if spec.get("campaign_id") != contract["campaign_id"]:
        raise CampaignError("preflight spec: campaign_id does not match")
    base_env = _env_map(spec.get("env"), "preflight spec.env")
    packages_raw = spec.get("packages")
    if not isinstance(packages_raw, list) or not packages_raw:
        raise CampaignError("preflight spec: packages must be a non-empty list")
    spec_base = Path(spec_path).resolve().parent
    seen: set[str] = set()
    package_records: dict[str, dict] = {}
    all_problems: list[str] = []
    for index, entry in enumerate(packages_raw):
        label = f"preflight.packages[{index}]"
        if not isinstance(entry, dict):
            raise CampaignError(f"{label}: expected an object")
        package_id = entry.get("package_id")
        if not _text(package_id):
            raise CampaignError(f"{label}: package_id is required")
        if package_id not in contract["packages"]:
            raise CampaignError(f"{label}: unknown package_id {package_id!r}")
        if package_id in seen:
            raise CampaignError(f"{label}: duplicate package_id")
        seen.add(package_id)
        package = contract["packages"][package_id]
        role = "validation" if package["role"] == "measured" else "test"
        env = dict(base_env)
        env.update(_env_map(entry.get("env"), f"{label}.env"))
        deferred = entry.get("deferred_env", [])
        if not isinstance(deferred, list) or not all(
                _text(name) for name in deferred):
            raise CampaignError(f"{label}: deferred_env must be a string list")
        if deferred and package["role"] != "test":
            raise CampaignError(
                f"{label}: only a test package may defer environment names")
        declared = {name: "deferred" for name in deferred}
        for name in env:
            if name in declared:
                raise CampaignError(
                    f"{label}: {name} is both declared and deferred")
        problems_by_artifact: dict[str, dict] = {}
        package_problems: list[str] = []

        task_path = Path(package["path"]) / "task.yaml"
        try:
            task = yaml.safe_load(task_path.read_text(encoding="utf-8"))
        except (OSError, yaml.YAMLError) as exc:
            raise CampaignError(f"{label}: task.yaml unreadable: {exc}") from exc
        commands = task.get("commands") if isinstance(task, dict) else None
        if not isinstance(commands, dict) or not commands:
            package_problems.append("task.yaml has no commands")
            commands = {}
        for stage, command in commands.items():
            if not _text(command):
                package_problems.append(f"command {stage} is empty")
                continue
            for name in _command_variables(command):
                if name not in env and name not in declared:
                    package_problems.append(
                        f"command {stage} expands undeclared ${name}")

        campaign_names = {workload["workload"]
                          for workload in contract["workloads"]
                          if workload["package_id"] == package_id}
        allowed_extras = set(package.get("validation_extras", []))
        for kind in ("correctness", "benchmark"):
            artifact = entry.get(kind)
            artifact_problems: list[str] = []
            record: dict = {"passed": False, "problems": artifact_problems}
            problems_by_artifact[kind] = record
            if not isinstance(artifact, dict) or not _text(artifact.get("path")):
                artifact_problems.append(f"{kind}: path is required")
                continue
            artifact_role = artifact.get("role") or role
            record["role"] = artifact_role
            if artifact_role != role:
                artifact_problems.append(
                    f"{kind}: role {artifact_role!r} does not match "
                    f"the package role ({role})")
            path = Path(artifact["path"])
            if not path.is_absolute():
                path = (spec_base / path).resolve()
            record["path"] = str(path)
            if not path.is_file():
                artifact_problems.append(f"{kind}: file does not exist")
                continue
            record["sha256"] = _sha256(path)
            try:
                payload = _preflight_json(path, kind)
                names = _preflight_workloads(payload, kind)
            except CampaignError as exc:
                artifact_problems.append(str(exc))
                continue
            record["workloads"] = names
            if artifact_role == "test":
                artifact_problems.extend(check_stage(
                    contract, "test", names, None, package_id=package_id,
                    strict=(kind == "benchmark"), require_selection=False))
                if kind == "benchmark":
                    missing = sorted(campaign_names - set(names))
                    if missing:
                        artifact_problems.append(
                            "test workloads missing: " + ", ".join(missing))
            else:
                artifact_problems.extend(check_stage(
                    contract, "validation", names, None,
                    package_id=package_id, require_selection=False))
                if kind == "benchmark":
                    if set(names) != campaign_names:
                        missing = sorted(campaign_names - set(names))
                        extra = sorted(set(names) - campaign_names)
                        if missing:
                            artifact_problems.append(
                                "benchmark misses campaign workloads: "
                                + ", ".join(missing))
                        if extra:
                            artifact_problems.append(
                                "benchmark has non-campaign workloads: "
                                + ", ".join(extra))
                else:
                    missing = sorted(campaign_names - set(names))
                    if missing:
                        artifact_problems.append(
                            "correctness misses campaign workloads: "
                            + ", ".join(missing))
                    undeclared = sorted(
                        set(names) - campaign_names - allowed_extras)
                    if undeclared:
                        artifact_problems.append(
                            "correctness has undeclared extras: "
                            + ", ".join(undeclared))
            record["passed"] = not artifact_problems

        duel = entry.get("duel")
        if package["role"] == "measured":
            duel_problems: list[str] = []
            duel_record: dict = {"passed": False, "problems": duel_problems}
            problems_by_artifact["duel"] = duel_record
            if not isinstance(duel, dict) or not _text(duel.get("path")):
                duel_problems.append("duel: path is required")
            else:
                path = Path(duel["path"])
                if not path.is_absolute():
                    path = (spec_base / path).resolve()
                duel_record["path"] = str(path)
                if not path.is_file():
                    duel_problems.append("duel: file does not exist")
                else:
                    duel_record["sha256"] = _sha256(path)
                    try:
                        document = _preflight_json(path, "duel")
                        names = _preflight_workloads(document, "duel")
                    except CampaignError as exc:
                        duel_problems.append(str(exc))
                        document, names = None, []
                    if document is not None:
                        duel_record["run_id"] = document.get("run_id")
                        # The development duel runs under development run ids.
                        # Normalize only the run fields to the frozen pair so
                        # the identity, task-package and workload checks still
                        # run; the dev ids are bound to the declared env below.
                        pair = next(
                            (item for item in contract.get("duel_pairs") or []
                             if item.get("package_id") == package_id), None)
                        if pair is None:
                            duel_problems.append(
                                "duel: no frozen pair for the package")
                        else:
                            normalized = dict(document)
                            normalized["run_id"] = pair["duel_run"]
                            normalized["incumbent_run"] = pair[
                                "incumbent_run"]
                            normalized["candidate_run"] = pair[
                                "candidate_run"]
                            normalized["duel_build_run"] = pair[
                                "duel_build_run"]
                            duel_problems.extend(check_duel_pair(
                                contract, package_id, normalized))
                        if set(names) != campaign_names:
                            missing = sorted(campaign_names - set(names))
                            extra = sorted(set(names) - campaign_names)
                            if missing:
                                duel_problems.append(
                                    "duel misses campaign workloads: "
                                    + ", ".join(missing))
                            if extra:
                                duel_problems.append(
                                    "duel has non-campaign workloads: "
                                    + ", ".join(extra))
                        if document.get("valid") is not True:
                            duel_problems.append("duel.valid is not true")
                        for field, env_name in (
                                ("run_id", "DUEL_RUN"),
                                ("incumbent_run", "INCUMBENT_RUN"),
                                ("candidate_run", "CANDIDATE_RUN"),
                                ("duel_build_run", "DUEL_BUILD_RUN")):
                            expected = env.get(env_name)
                            if not _text(expected):
                                duel_problems.append(
                                    f"duel: {env_name} is not declared "
                                    "non-empty")
                            elif document.get(field) != expected:
                                duel_problems.append(
                                    f"duel.{field}: "
                                    f"{document.get(field)!r} does not match "
                                    f"declared {env_name} {expected!r}")
                duel_record["passed"] = not duel_problems
        elif duel is not None:
            package_problems.append("duel: a test package cannot have a duel")

        for key, record in problems_by_artifact.items():
            if not record["passed"]:
                package_problems.extend(
                    f"{key}: {problem}" for problem in record["problems"])
        package_records[package_id] = {
            "role": package["role"],
            "env": env,
            "deferred_env": list(deferred),
            "correctness": problems_by_artifact.get("correctness"),
            "benchmark": problems_by_artifact.get("benchmark"),
            "duel": problems_by_artifact.get("duel"),
            "passed": not package_problems,
            "problems": package_problems,
        }
        all_problems.extend(f"{package_id}: {problem}"
                            for problem in package_problems)
    missing = sorted(set(contract["packages"]) - seen)
    if missing:
        all_problems.append("preflight spec misses packages: "
                            + ", ".join(missing))
    return {
        "campaign_id": contract["campaign_id"],
        "manifest_path": contract["manifest_path"],
        "manifest_sha256": contract["manifest_sha256"],
        "split_sha256": contract["split_sha256"],
        "spec_path": str(Path(spec_path).resolve()),
        "spec_sha256": _sha256(Path(spec_path).resolve()),
        "packages": package_records,
        "passed": not all_problems,
        "problems": all_problems,
    }


def _append(path: str | Path, record: dict) -> Path:
    ledger = Path(path)
    ledger.parent.mkdir(parents=True, exist_ok=True)
    with open(ledger, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, sort_keys=True) + "\n")
    return ledger


def _require_fields(record: dict, fields: Iterable[str], kind: str) -> None:
    for key in fields:
        if key not in record:
            raise CampaignError(f"{kind}: {key} is required")


def append_issue(path: str | Path, record: dict) -> Path:
    if not isinstance(record, dict):
        raise CampaignError("issue: expected an object")
    _require_fields(record, ("issue_id", "title", "root_cause", "first_seen",
                             "frequency", "impact", "evidence_refs",
                             "linked_task", "status", "owner", "updated_at"),
                    "issue")
    if not _text(record["issue_id"]) or not _text(record["title"]):
        raise CampaignError("issue: issue_id/title must be non-empty")
    if record["impact"] not in IMPACTS:
        raise CampaignError("issue: impact must be low/medium/high")
    if record["status"] not in ISSUE_STATUS:
        raise CampaignError("issue: invalid status")
    if not isinstance(record["frequency"], int) or isinstance(
            record["frequency"], bool) or record["frequency"] < 0:
        raise CampaignError("issue: frequency must be a non-negative integer")
    if not isinstance(record["evidence_refs"], list):
        raise CampaignError("issue: evidence_refs must be a list")
    return _append(path, record)


def append_decision(path: str | Path, record: dict) -> Path:
    if not isinstance(record, dict):
        raise CampaignError("decision: expected an object")
    _require_fields(record, ("decision_id", "campaign_id", "phase", "selected",
                             "reason", "falsifier", "evidence_refs", "commit",
                             "created_at"), "decision")
    if not _text(record["decision_id"]) or not _text(record["campaign_id"]):
        raise CampaignError("decision: decision_id/campaign_id are required")
    if record["phase"] not in DECISION_PHASES:
        raise CampaignError("decision: phase must be selection/test")
    if not isinstance(record["selected"], (list, dict)) or not record["selected"]:
        raise CampaignError("decision: selected must be a non-empty list/object")
    if not isinstance(record["evidence_refs"], list):
        raise CampaignError("decision: evidence_refs must be a list")
    if "duel" in record and record["duel"] is not None:
        if not isinstance(record["duel"], dict) or not _text(
                record["duel"].get("path")):
            raise CampaignError("decision.duel needs a path")
    return _append(path, record)


def experience_retrieval_problems(record: dict) -> list[str]:
    """Problems with a record's retrieval evidence, empty when consistent.

    A stage that made a Wiki query must say what came back: at least one
    returned page, miss or wrong hit. A page cannot be recorded as used if it
    was not returned, so `used` is a subset of `pages_hit`. A stage with no
    query has nothing to evidence. The predicate is operator-neutral so the
    append paths and the evidence check share one rule.
    """
    if not record.get("wiki_query"):
        return []
    fields: dict[str, list] = {}
    problems: list[str] = []
    for key in ("pages_hit", "used", "miss", "wrong"):
        value = record.get(key)
        if not isinstance(value, list):
            problems.append(f"experience: {key} must be a list")
            value = []
        fields[key] = value
    if not (fields["pages_hit"] or fields["miss"] or fields["wrong"]):
        problems.append(
            "experience: wiki_query needs retrieval evidence in "
            "pages_hit, miss or wrong")
    not_returned = [page for page in fields["used"]
                    if page not in fields["pages_hit"]]
    if not_returned:
        problems.append(
            "experience: used contains pages not in pages_hit: "
            + ", ".join(str(page) for page in not_returned))
    return problems


def append_experience(path: str | Path, record: dict) -> Path:
    if not isinstance(record, dict):
        raise CampaignError("experience: expected an object")
    _require_fields(record, EXPERIENCE_KEYS, "experience")
    for key in ("campaign_id", "run_id", "stage"):
        if not _text(record[key]):
            raise CampaignError(f"experience: {key} must be non-empty")
    for key in ("wiki_query", "pages_hit", "used", "miss", "wrong",
                "evidence_gaps"):
        if not isinstance(record[key], list):
            raise CampaignError(f"experience: {key} must be a list")
    if record["target_kernel_executed"] is not None:
        target = record["target_kernel_executed"]
        if not isinstance(target, dict) or not _text(
                target.get("candidate_id")):
            raise CampaignError(
                "experience.target_kernel_executed needs candidate_id")
    if record["wall_s"] is not None and not _number(record["wall_s"]):
        raise CampaignError("experience.wall_s must be a number or null")
    if not (record["tokens"] is None or record["tokens"] == "not_instrumented"
            or (isinstance(record["tokens"], int)
                and not isinstance(record["tokens"], bool)
                and record["tokens"] >= 0)):
        raise CampaignError(
            "experience.tokens must be an integer, null or not_instrumented")
    if not isinstance(record["manual_patch"], (bool, list)):
        raise CampaignError("experience.manual_patch must be bool or list")
    if not isinstance(record["retries"], int) or isinstance(
            record["retries"], bool) or record["retries"] < 0:
        raise CampaignError("experience.retries must be a non-negative integer")
    retrieval = experience_retrieval_problems(record)
    if retrieval:
        raise CampaignError(retrieval[0])
    return _append(path, record)
