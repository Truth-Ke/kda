"""Campaign evidence collector and live-directory self-check.

A campaign directory is the measurement record: the frozen manifest, the
preflight, the freeze, the candidate lineage, the selection, the test decision,
the verification, the checked experiment ledger and the stage log all live
there. The v19 campaign dropped its live stage log (only the `docs/evidence/`
copy survived), so this module makes the live directory self-contained and
checkable instead of relying on prose.

`collect` writes `stage-log.jsonl` from the harness-owned `ledgers/*.jsonl`.
`check` verifies the live directory: every required record exists, the hashes
the freeze/preflight/lineage/verification records bind match the live files,
the stage log is exactly the live ledger concatenation, every stage record
names a real attempt, and every formal stage's provenance names the frozen
clean commit and tool content.

The module knows record names and hash fields, never an operator, library,
shape or tolerance.
"""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any

from . import campaign

STAGE_LOG = "stage-log.jsonl"
LEDGER_DIR = "ledgers"
FREEZE_CHECKS = "freeze-checks.jsonl"
FREEZE_CHECK_DIR = "freeze-checks"
REQUIRED_RECORDS = (
    "campaign-preflight.json",
    "campaign-freeze.json",
    "campaign-lineage.json",
    "selection.json",
    "test-decision.json",
    "verification.json",
    "experiments.jsonl",
    "experiments_check.json",
    "issues.jsonl",
    "decisions.jsonl",
    "experience.jsonl",
    STAGE_LOG,
)
JSONL_RECORDS = (
    "experiments.jsonl", "issues.jsonl", "decisions.jsonl",
    "experience.jsonl", STAGE_LOG,
)
# The verification record binds these live files by hash.
VERIFICATION_BINDINGS = {
    "manifest_sha256": None,
    "freeze_sha256": "campaign-freeze.json",
    "preflight_sha256": "campaign-preflight.json",
    "lineage_sha256": "campaign-lineage.json",
    "selection_sha256": "selection.json",
    "test_decision_sha256": "test-decision.json",
}


class EvidenceError(ValueError):
    """The campaign evidence spec or a required record is malformed."""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _record_lines(path: Path) -> list[dict]:
    """Parses a JSONL record file; a blank line is allowed, non-JSON is not."""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise EvidenceError(f"{path.name}: unreadable: {exc}") from exc
    records: list[dict] = []
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as exc:
            raise EvidenceError(
                f"{path.name}:{number}: invalid JSON: {exc}") from exc
        if not isinstance(record, dict):
            raise EvidenceError(f"{path.name}:{number}: expected an object")
        records.append(record)
    return records


def _ledger_files(campaign_dir: Path) -> list[Path]:
    root = campaign_dir / LEDGER_DIR
    if not root.is_dir():
        return []
    return sorted(path for path in root.glob("*.jsonl") if path.is_file())


def _empty_chain() -> str:
    return _sha256_bytes(b"")


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def freeze_check_chain(raw_lines: list[bytes]) -> list[str]:
    """Returns the rolling chain values after each ledger line.

    `chain[0]` is the empty-prefix hash; `chain[i]` hashes the previous chain
    value and the i-th raw line. A ledger entry stores `previous_sha256 =
    chain[i-1]`, so a truncated or rewritten history is detectable without a
    sidecar file.
    """
    chain = [_empty_chain()]
    for line in raw_lines:
        chain.append(_sha256_bytes(chain[-1].encode("ascii") + line))
    return chain


def freeze_check_entries(path: str | Path) -> tuple[list[bytes], list[dict]]:
    """Reads a freeze-check ledger as raw lines and parsed objects."""
    ledger = Path(path)
    if not ledger.is_file():
        return [], []
    raw: list[bytes] = []
    records: list[dict] = []
    for number, line in enumerate(
            ledger.read_bytes().splitlines(keepends=True), 1):
        if not line.strip():
            continue
        raw.append(line)
        try:
            record = json.loads(line)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise EvidenceError(
                f"{ledger.name}:{number}: invalid JSON: {exc}") from exc
        if not isinstance(record, dict):
            raise EvidenceError(f"{ledger.name}:{number}: expected an object")
        records.append(record)
    return raw, records


def append_freeze_check(ledger: str | Path, entry: dict) -> dict:
    """Appends one freeze-check entry to an append-only ledger.

    The sequence is the number of existing entries plus one and the entry
    chains to the bytes already on disk. The file is opened in append mode;
    this function never truncates or rewrites it.
    """
    path = Path(ledger)
    path.parent.mkdir(parents=True, exist_ok=True)
    raw, records = freeze_check_entries(path)
    chain = freeze_check_chain(raw)
    stored = dict(entry)
    stored["seq"] = len(records) + 1
    stored["previous_sha256"] = chain[-1]
    line = json.dumps(stored, sort_keys=True) + "\n"
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(line)
    return stored


def _check_freeze_checks(problems: list[str], campaign_dir: Path,
                         contract: dict, freeze: dict | None,
                         formal_stages: int) -> dict:
    """Checks the append-only freeze-check ledger and its per-attempt files."""
    ledger_path = campaign_dir / FREEZE_CHECKS
    directory = campaign_dir / FREEZE_CHECK_DIR
    record: dict = {"path": str(ledger_path), "sha256": None, "records": 0,
                    "files": 0, "passed": False}
    if not ledger_path.is_file():
        if directory.is_dir() and any(
                path.is_file() for path in directory.glob("*.json")):
            problems.append(
                f"{FREEZE_CHECKS}: per-stage freeze checks exist without the "
                "append-only ledger")
        elif formal_stages:
            problems.append(
                f"{FREEZE_CHECKS}: a formal stage has no append-only "
                "freeze-check ledger")
        else:
            record["passed"] = True
        return record
    record["sha256"] = _sha256(ledger_path)
    try:
        raw, entries = freeze_check_entries(ledger_path)
    except EvidenceError as exc:
        problems.append(str(exc))
        return record
    if not entries:
        problems.append(f"{FREEZE_CHECKS}: the ledger is empty")
        return record
    chain = freeze_check_chain(raw)
    freeze_sha = None
    if isinstance(freeze, dict):
        freeze_file = campaign_dir / "campaign-freeze.json"
        if freeze_file.is_file():
            freeze_sha = _sha256(freeze_file)
    seen_ids: set[str] = set()
    outputs: dict[str, int] = {}
    for index, entry in enumerate(entries):
        label = f"{FREEZE_CHECKS}[{index}]"
        if entry.get("seq") != index + 1:
            problems.append(
                f"{label}: seq {entry.get('seq')!r} is not the append-only "
                f"position {index + 1} (a reset or rebuilt ledger is not "
                "first-class evidence)")
        if entry.get("previous_sha256") != chain[index]:
            problems.append(
                f"{label}: previous_sha256 does not chain to the bytes "
                "before this entry")
        check_id = entry.get("check_id")
        if not isinstance(check_id, str) or not check_id:
            problems.append(f"{label}: no check_id")
        elif check_id in seen_ids:
            problems.append(f"{label}: duplicated check_id {check_id!r}")
        else:
            seen_ids.add(check_id)
        if entry.get("reconstructed_from"):
            problems.append(
                f"{label}: reconstructed_from is not first-class evidence")
        if not isinstance(entry.get("label"), str) or not entry["label"]:
            problems.append(f"{label}: no stage label")
        if entry.get("manifest_sha256") != contract.get("manifest_sha256"):
            problems.append(f"{label}: manifest_sha256 differs from the "
                            "campaign")
        if freeze_sha is not None and entry.get("freeze_sha256") != freeze_sha:
            problems.append(f"{label}: freeze_sha256 differs from the live "
                            "freeze")
        if entry.get("campaign_id") != contract.get("campaign_id"):
            problems.append(f"{label}: campaign_id differs")
        if not isinstance(entry.get("checked_at"), str) or not entry[
                "checked_at"]:
            problems.append(f"{label}: no checked_at")
        output = entry.get("output")
        if not isinstance(output, str) or not output:
            problems.append(f"{label}: no output path")
            continue
        output_path = Path(output)
        if not output_path.is_absolute():
            output_path = campaign_dir / output_path
        output_path = output_path.resolve()
        if not output_path.is_relative_to(campaign_dir.resolve()):
            problems.append(f"{label}: output escapes the campaign directory")
            continue
        key = str(output_path)
        if key in outputs:
            problems.append(
                f"{label}: output is duplicated with entry {outputs[key]}")
        else:
            outputs[key] = index + 1
        if not output_path.is_file():
            problems.append(f"{label}: the per-stage file is missing")
        elif entry.get("output_sha256") != _sha256(output_path):
            problems.append(f"{label}: output_sha256 does not match")
    if directory.is_dir():
        for path in sorted(directory.glob("*.json")):
            if str(path.resolve()) not in outputs:
                problems.append(
                    f"{FREEZE_CHECK_DIR}/{path.name}: not named by the "
                    "append-only ledger")
        record["files"] = len(list(directory.glob("*.json")))
    record["records"] = len(entries)
    record["passed"] = not any(
        problem.startswith(FREEZE_CHECKS) or
        problem.startswith(FREEZE_CHECK_DIR) for problem in problems)
    return record


def collect(campaign_dir: str | Path,
            output: str | Path | None = None) -> dict:
    """Writes the stage log as the live ledgers' canonical concatenation.

    Every ledger line must be a JSON object naming a `stage`. The output is
    the exact ledger bytes in sorted-ledger, line order, so the check can
    compare it byte for byte instead of trusting a collector's memory.
    """
    directory = Path(campaign_dir).resolve()
    ledgers = _ledger_files(directory)
    if not ledgers:
        raise EvidenceError(
            f"no {LEDGER_DIR}/*.jsonl run ledgers in {directory}")
    chunks: list[str] = []
    ledger_records: list[dict] = []
    for path in ledgers:
        records = _record_lines(path)
        if not records:
            raise EvidenceError(f"{path.name}: the run ledger is empty")
        for index, record in enumerate(records, 1):
            if not isinstance(record.get("stage"), str) or not record["stage"]:
                raise EvidenceError(
                    f"{path.name}:{index}: a stage record needs a stage")
        ledger_records.append({
            "name": path.name,
            "sha256": _sha256(path),
            "records": len(records),
        })
        chunks.append(path.read_text(encoding="utf-8").rstrip("\n") + "\n")
    target = Path(output) if output is not None else directory / STAGE_LOG
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("".join(chunks), encoding="utf-8")
    return {
        "path": str(target.resolve()),
        "sha256": _sha256(target),
        "records": sum(item["records"] for item in ledger_records),
        "ledgers": ledger_records,
    }


def _live_record(problems: list[str], campaign_dir: Path, name: str) -> Path:
    path = campaign_dir / name
    if not path.is_file():
        problems.append(f"{name}: required live record is missing")
    elif path.stat().st_size == 0:
        problems.append(f"{name}: required live record is empty")
    return path


def _load_json(problems: list[str], path: Path, name: str) -> dict | None:
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        problems.append(f"{name}: unreadable: {exc}")
        return None
    if not isinstance(payload, dict):
        problems.append(f"{name}: expected an object")
        return None
    return payload


def _check_stage_log(problems: list[str], campaign_dir: Path,
                     freeze: dict | None,
                     lineage: dict | None) -> dict:
    """Checks the live stage log against the ledgers and the frozen run."""
    path = campaign_dir / STAGE_LOG
    record: dict = {"path": str(path), "sha256": None, "records": 0,
                    "ledgers": [], "formal_stages": 0, "passed": False}
    if not path.is_file():
        return record
    record["sha256"] = _sha256(path)
    ledgers = _ledger_files(campaign_dir)
    if not ledgers:
        problems.append(f"{LEDGER_DIR}: no live run ledger")
        return record
    expected_chunks: list[str] = []
    for ledger in ledgers:
        expected_chunks.append(
            ledger.read_text(encoding="utf-8").rstrip("\n") + "\n")
    expected = "".join(expected_chunks)
    actual = path.read_text(encoding="utf-8")
    if actual != expected:
        problems.append(
            f"{STAGE_LOG}: does not equal the live ledger concatenation")
    try:
        records = _record_lines(path)
    except EvidenceError as exc:
        problems.append(str(exc))
        return record
    if not records:
        problems.append(f"{STAGE_LOG}: no stage records")
        return record
    record["records"] = len(records)
    record["ledgers"] = [
        {"name": ledger.name, "sha256": _sha256(ledger)}
        for ledger in ledgers
    ]
    declared_runs = _lineage_runs(lineage)
    seen_builds: set[tuple[str, str]] = set()
    for index, entry in enumerate(records):
        label = f"{STAGE_LOG}[{index}]"
        stage = entry.get("stage")
        log_dir = entry.get("log_dir")
        if not isinstance(stage, str) or not stage:
            problems.append(f"{label}: no stage")
            continue
        if not isinstance(log_dir, str) or not log_dir:
            problems.append(f"{label}: no log_dir")
            continue
        attempt = entry.get("attempt")
        exit_code = entry.get("exit_code")
        if not isinstance(attempt, int) or isinstance(attempt, bool):
            problems.append(f"{label}: attempt is not an integer")
            continue
        attempt_dir = Path(log_dir) / "attempts.jsonl"
        if not Path(log_dir).is_dir():
            problems.append(f"{label}: log_dir does not exist")
            continue
        if not attempt_dir.is_file():
            problems.append(f"{label}: the stage has no attempts.jsonl")
            continue
        try:
            attempts = _record_lines(attempt_dir)
        except EvidenceError as exc:
            problems.append(f"{label}: {exc}")
            continue
        match = next((item for item in attempts
                      if item.get("attempt") == attempt), None)
        if match is None:
            problems.append(
                f"{label}: no live stage attempt matches attempt {attempt}")
        elif isinstance(exit_code, int) and match.get("exit_code") != exit_code:
            problems.append(
                f"{label}: exit_code differs from the live stage attempt")
        task_package = entry.get("task_package")
        package_id = (task_package.get("package_id")
                      if isinstance(task_package, dict) else None)
        run_id = entry.get("run_id")
        if entry.get("formal") is True:
            record["formal_stages"] += 1
            provenance = entry.get("provenance")
            if not isinstance(provenance, dict):
                problems.append(f"{label}: a formal stage has no provenance")
            elif freeze is not None:
                if provenance.get("agent_commit") != freeze.get("kda_commit"):
                    problems.append(
                        f"{label}: agent_commit differs from the freeze")
                if provenance.get("agent_dirty") is not False:
                    problems.append(
                        f"{label}: a formal stage came from a dirty checkout")
                if provenance.get("tool_sha256") != freeze.get(
                        "tool_sha256"):
                    problems.append(
                        f"{label}: tool_sha256 differs from the freeze")
            if stage == "build" and isinstance(package_id, str) and isinstance(
                    run_id, str):
                seen_builds.add((package_id, run_id))
    for entry in declared_runs:
        if entry not in seen_builds:
            problems.append(
                f"{STAGE_LOG}: no formal build for lineage run "
                f"{entry[0]}/{entry[1]}")
    record["passed"] = not problems
    return record


def _lineage_runs(lineage: dict | None) -> list[tuple[str, str]]:
    """Returns the declared (package_id, run_id) lineage pairs, if bound."""
    if not isinstance(lineage, dict) or lineage.get("passed") is not True:
        return []
    runs = lineage.get("runs")
    result: list[tuple[str, str]] = []
    for entry in runs or []:
        if not isinstance(entry, dict):
            continue
        package_id = entry.get("package_id")
        run_id = entry.get("run_id")
        if isinstance(package_id, str) and isinstance(run_id, str):
            result.append((package_id, run_id))
    return result


def _check_experience(problems: list[str], campaign_dir: Path) -> dict:
    """Checks the live experience ledger's retrieval evidence.

    A stage that made a Wiki query must name a returned page, a miss or a
    wrong hit, and may only use pages it returned. The append paths enforce
    this at write time; the live check makes the rule hold after the fact for
    ledgers written before it existed.
    """
    path = campaign_dir / "experience.jsonl"
    record: dict = {"path": str(path), "records": 0, "passed": False}
    if not path.is_file():
        return record
    try:
        entries = _record_lines(path)
    except EvidenceError as exc:
        problems.append(str(exc))
        return record
    record["records"] = len(entries)
    for index, entry in enumerate(entries):
        for problem in campaign.experience_retrieval_problems(entry):
            problems.append(f"experience.jsonl[{index}]: {problem}")
    record["passed"] = not problems
    return record


def _number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _check_benchmark_diagnosis(problems: list[str], index: int,
                               benchmark: dict, diagnosis: dict) -> None:
    """Checks that the diagnosis deltas reproduce the benchmark medians."""
    workloads = diagnosis.get("workloads")
    if not isinstance(workloads, list):
        return
    by_name = {}
    for item in benchmark.get("workloads") or []:
        if isinstance(item, dict) and isinstance(item.get("name"), str):
            by_name[item["name"]] = item
    for workload in workloads:
        if not isinstance(workload, dict):
            continue
        name = workload.get("name")
        if not isinstance(name, str):
            continue
        measured = by_name.get(name)
        label = f"evidence_refs[{index}]: {name!r}"
        if measured is None:
            problems.append(
                f"{label} is not a workload of the cited benchmark")
            continue
        baseline = measured.get("baseline_median_ms")
        candidate = measured.get("median_ms")
        if not _number(baseline) or not _number(candidate):
            problems.append(
                f"{label}: the cited benchmark has no baseline/candidate "
                "median")
            continue
        for key, expected in (("baseline_ms", baseline),
                              ("candidate_ms", candidate)):
            value = workload.get(key)
            if not _number(value) or not math.isclose(
                    float(value), float(expected), rel_tol=1e-9,
                    abs_tol=1e-12):
                problems.append(
                    f"{label}: {key} {value!r} does not match the cited "
                    f"benchmark {expected!r}")
        delta = workload.get("delta_pct")
        if _number(delta) and float(baseline) > 0:
            expected_delta = ((float(baseline) - float(candidate))
                              / float(baseline) * 100.0)
            if abs(float(delta) - expected_delta) > 0.1:
                problems.append(
                    f"{label}: delta_pct {delta!r} does not reproduce the "
                    f"cited benchmark's {expected_delta:.4f}")


def _check_transfer_diagnosis(campaign_dir: Path, contract: dict,
                              test_decision: dict) -> dict:
    """Checks the unseen-test transfer diagnosis, including live grounding.

    The shared predicate owns the record shape. This check adds what needs the
    live directory: a raw_benchmark ref must exist, be a valid KDA benchmark
    for the test run and reproduce every per-workload delta; a Wiki ref must
    be a page the campaign actually returned. A diagnosis with no raw
    benchmark cannot ground its deltas and fails.
    """
    record: dict = {"passed": False, "problems": [],
                    "evidence_refs": 0, "raw_benchmarks": [],
                    "wiki_refs": []}
    local = campaign.transfer_diagnosis_problems(contract, test_decision)
    record["problems"].extend(local)
    diagnosis = (test_decision.get("transfer_diagnosis")
                 if isinstance(test_decision, dict) else None)
    if not isinstance(diagnosis, dict):
        return record
    refs = diagnosis.get("evidence_refs")
    if not isinstance(refs, list):
        return record
    record["evidence_refs"] = len(refs)
    test_family = diagnosis.get("family")
    test_packages = [package for package in contract["packages"].values()
                     if package.get("role") == "test"
                     and package.get("operator_family") == test_family]
    run_id = None
    test_package = test_decision.get("test_package")
    if isinstance(test_package, dict) and isinstance(
            test_package.get("run_id"), str):
        run_id = test_package["run_id"]
    if run_id is None:
        for entry in test_decision.get("selected") or []:
            if isinstance(entry, dict) and any(
                    entry.get("package_id") == package["package_id"]
                    for package in test_packages):
                if isinstance(entry.get("run_id"), str):
                    run_id = entry["run_id"]
    wiki_refs: list[tuple[int, str]] = []
    for index, item in enumerate(refs):
        if not isinstance(item, dict):
            continue
        kind = item.get("kind")
        ref = item.get("ref")
        if not isinstance(ref, str) or not ref.strip():
            continue
        if kind == "raw_benchmark":
            path = Path(ref)
            record["raw_benchmarks"].append(ref)
            if not path.is_absolute():
                local.append(
                    f"evidence_refs[{index}]: raw_benchmark ref must be an "
                    "absolute path")
                continue
            if not path.is_file():
                local.append(
                    f"evidence_refs[{index}]: raw_benchmark file does not "
                    f"exist: {ref}")
                continue
            try:
                benchmark = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError,
                    json.JSONDecodeError) as exc:
                local.append(
                    f"evidence_refs[{index}]: raw_benchmark unreadable: "
                    f"{exc}")
                continue
            if not isinstance(benchmark, dict):
                local.append(
                    f"evidence_refs[{index}]: raw_benchmark is not a KDA "
                    "benchmark document")
                continue
            if benchmark.get("valid") is not True:
                local.append(
                    f"evidence_refs[{index}]: raw_benchmark valid is not true")
            if run_id is not None and benchmark.get("run_id") != run_id:
                local.append(
                    f"evidence_refs[{index}]: raw_benchmark run_id "
                    f"{benchmark.get('run_id')!r} does not match the test "
                    f"run {run_id!r}")
            _check_benchmark_diagnosis(local, index, benchmark, diagnosis)
        elif kind in ("wiki_page", "wiki_technique"):
            wiki_refs.append((index, ref))
            record["wiki_refs"].append(ref)
    if wiki_refs:
        returned: set[str] = set()
        path = campaign_dir / "experience.jsonl"
        try:
            entries = _record_lines(path) if path.is_file() else []
        except EvidenceError as exc:
            local.append(str(exc))
            entries = []
        for entry in entries:
            for key in ("pages_hit", "used"):
                for value in entry.get(key) or []:
                    if isinstance(value, str):
                        returned.add(value)
        for index, ref in wiki_refs:
            if ref not in returned:
                local.append(
                    f"evidence_refs[{index}]: wiki ref {ref!r} was not "
                    "returned by a live Wiki query (experience.jsonl)")
    record["problems"] = list(local)
    record["passed"] = not local
    return record


def check(contract: dict, campaign_dir: str | Path, *,
          tool_sha256: str | None = None,
          tool_files: dict[str, str] | None = None) -> dict:
    """Checks that the live campaign directory is self-contained and bound.

    `contract` is a loaded campaign manifest. `tool_sha256`/`tool_files` are
    the current provenance tool content; when supplied, the freeze must name
    the same content, so a post-freeze tool edit is rejected instead of being
    hidden behind a checkout label.
    """
    directory = Path(campaign_dir).resolve()
    checks: dict[str, dict] = {}
    problems: list[str] = []
    records: dict[str, str] = {}
    manifest_path = Path(contract["manifest_path"]).resolve()
    if directory != manifest_path.parent:
        problems.append(
            "campaign directory is not the directory of the checked manifest "
            f"({manifest_path.parent})")
    for name in REQUIRED_RECORDS:
        path = _live_record(problems, directory, name)
        if path.is_file():
            records[name] = _sha256(path)
    if not _ledger_files(directory):
        problems.append(f"{LEDGER_DIR}/*.jsonl: no live run ledger")
    for name in JSONL_RECORDS:
        path = directory / name
        if path.is_file():
            try:
                if not _record_lines(path):
                    problems.append(f"{name}: no records")
            except EvidenceError as exc:
                problems.append(str(exc))

    freeze = _load_json(problems, directory / "campaign-freeze.json",
                        "campaign-freeze.json")
    if freeze is not None:
        if freeze.get("manifest_path") != contract["manifest_path"]:
            problems.append(
                "campaign-freeze.json: manifest_path differs from the checked "
                "manifest")
        freeze_problems = campaign.check_freeze(
            contract, freeze, tool_sha256=tool_sha256,
            tool_files=tool_files)
        checks["freeze"] = {"passed": not freeze_problems,
                            "problems": freeze_problems}
        problems.extend(f"campaign-freeze.json: {item}"
                        for item in freeze_problems)
        if not isinstance(freeze.get("tool_sha256"), str) or len(
                freeze["tool_sha256"]) != 64:
            problems.append("campaign-freeze.json: no tool_sha256")
        if not isinstance(freeze.get("kda_commit"), str) or len(
                freeze["kda_commit"]) != 40:
            problems.append("campaign-freeze.json: no full kda_commit")
        if freeze.get("dirty") is not False:
            problems.append("campaign-freeze.json: the frozen tree was dirty")
        binding = freeze.get("preflight")
        if isinstance(binding, dict) and isinstance(binding.get("path"), str):
            preflight_path = Path(binding["path"]).resolve()
            if preflight_path.parent != directory:
                problems.append(
                    "campaign-freeze.json: preflight.path is not in the live "
                    "campaign directory")
            record = _load_json(problems, preflight_path,
                                "campaign-preflight.json")
            if record is not None:
                if record.get("campaign_id") != contract["campaign_id"]:
                    problems.append(
                        "campaign-preflight.json: campaign_id differs")
                if record.get("manifest_sha256") != contract.get(
                        "manifest_sha256"):
                    problems.append(
                        "campaign-preflight.json: manifest_sha256 differs")
                checks["preflight"] = {"passed": record.get("passed") is True,
                                       "problems": []}
                if record.get("passed") is not True:
                    problems.append(
                        "campaign-preflight.json: the preflight did not pass")
    else:
        checks["freeze"] = {"passed": False,
                            "problems": ["campaign-freeze.json missing"]}

    lineage = _load_json(problems, directory / "campaign-lineage.json",
                         "campaign-lineage.json")
    if lineage is not None:
        lineage_problems: list[str] = []
        if lineage.get("campaign_id") != contract["campaign_id"]:
            lineage_problems.append("campaign_id differs")
        if lineage.get("manifest_sha256") != contract.get("manifest_sha256"):
            lineage_problems.append("manifest_sha256 differs")
        if lineage.get("lineage_sha256") != contract.get(
                "candidate_lineage_sha256"):
            lineage_problems.append("lineage_sha256 differs from the manifest")
        if lineage.get("passed") is not True:
            lineage_problems.append("the lineage evidence did not pass")
        spec_path = lineage.get("spec_path")
        if isinstance(spec_path, str):
            spec = Path(spec_path).resolve()
            if spec.parent != directory:
                lineage_problems.append(
                    "spec_path is not in the live campaign directory")
            elif not spec.is_file():
                lineage_problems.append("spec_path does not exist")
            elif lineage.get("spec_sha256") != _sha256(spec):
                lineage_problems.append("spec_sha256 does not match")
        else:
            lineage_problems.append("spec_path is missing")
        checks["lineage"] = {"passed": not lineage_problems,
                             "problems": lineage_problems}
        problems.extend(f"campaign-lineage.json: {item}"
                        for item in lineage_problems)
    else:
        checks["lineage"] = {"passed": False,
                             "problems": ["campaign-lineage.json missing"]}

    selection = _load_json(problems, directory / "selection.json",
                           "selection.json")
    if selection is not None:
        selection_problems: list[str] = []
        if selection.get("campaign_id") != contract["campaign_id"]:
            selection_problems.append("campaign_id differs")
        if selection.get("phase") != "selection":
            selection_problems.append("phase is not selection")
        selected = selection.get("selected")
        if not isinstance(selected, list) or not selected:
            selection_problems.append("selected is empty")
        checks["selection"] = {"passed": not selection_problems,
                               "problems": selection_problems}
        problems.extend(f"selection.json: {item}"
                        for item in selection_problems)
    test_decision = _load_json(problems, directory / "test-decision.json",
                               "test-decision.json")
    if test_decision is not None:
        decision_problems: list[str] = []
        if test_decision.get("campaign_id") != contract["campaign_id"]:
            decision_problems.append("campaign_id differs")
        if test_decision.get("phase") != "test":
            decision_problems.append("phase is not test")
        selected = test_decision.get("selected")
        if not isinstance(selected, list) or not selected:
            decision_problems.append("selected is empty")
        diagnosis = _check_transfer_diagnosis(
            directory, contract, test_decision)
        decision_problems.extend(diagnosis["problems"])
        checks["transfer_diagnosis"] = diagnosis
        checks["test_decision"] = {"passed": not decision_problems,
                                   "problems": decision_problems}
        problems.extend(f"test-decision.json: {item}"
                        for item in decision_problems)

    verification = _load_json(problems, directory / "verification.json",
                              "verification.json")
    if verification is not None:
        verification_problems: list[str] = []
        if verification.get("passed") is not True:
            verification_problems.append("the verification did not pass")
        if verification.get("campaign_id") != contract["campaign_id"]:
            verification_problems.append("campaign_id differs")
        if verification.get("manifest_sha256") != contract.get(
                "manifest_sha256"):
            verification_problems.append("manifest_sha256 differs")
        live = {
            None: manifest_path,
            "campaign-freeze.json": directory / "campaign-freeze.json",
            "campaign-preflight.json": directory / "campaign-preflight.json",
            "campaign-lineage.json": directory / "campaign-lineage.json",
            "selection.json": directory / "selection.json",
            "test-decision.json": directory / "test-decision.json",
        }
        for key, name in VERIFICATION_BINDINGS.items():
            path = live[name]
            declared = verification.get(key)
            if not isinstance(declared, str) or len(declared) != 64:
                verification_problems.append(f"no {key}")
            elif not path.is_file():
                verification_problems.append(f"{key}: the live file is gone")
            elif declared != _sha256(path):
                verification_problems.append(
                    f"{key}: differs from the live file")
        checks["verification"] = {"passed": not verification_problems,
                                  "problems": verification_problems}
        problems.extend(f"verification.json: {item}"
                        for item in verification_problems)

    experiment_check = _load_json(problems, directory / "experiments_check.json",
                                  "experiments_check.json")
    if experiment_check is not None:
        check_problems: list[str] = []
        if experiment_check.get("passed") is not True:
            check_problems.append("the experiment check did not pass")
        expected = (directory / "experiments.jsonl").resolve()
        declared = experiment_check.get("experiments")
        if not isinstance(declared, str) or Path(
                declared).resolve() != expected:
            check_problems.append("experiments path is not the live ledger")
        checks["experiments"] = {"passed": not check_problems,
                                 "problems": check_problems}
        problems.extend(f"experiments_check.json: {item}"
                        for item in check_problems)

    experience_problems: list[str] = []
    experience = _check_experience(experience_problems, directory)
    checks["experience"] = {"passed": experience["passed"],
                            "problems": experience_problems}
    problems.extend(experience_problems)

    stage_log = _check_stage_log(problems, directory, freeze, lineage)
    checks["stage_log"] = {"passed": stage_log["passed"],
                           "problems": ([] if stage_log["passed"] else
                                        ["the stage log check failed"])}
    freeze_problems: list[str] = []
    freeze_checks = _check_freeze_checks(
        freeze_problems, directory, contract, freeze,
        stage_log.get("formal_stages", 0))
    problems.extend(freeze_problems)
    checks["freeze_checks"] = {"passed": freeze_checks["passed"],
                               "problems": freeze_problems}
    return {
        "campaign_id": contract["campaign_id"],
        "campaign_dir": str(directory),
        "manifest_path": str(manifest_path),
        "manifest_sha256": contract.get("manifest_sha256"),
        "records": records,
        "checks": checks,
        "stage_log": stage_log,
        "freeze_checks": freeze_checks,
        "passed": not problems,
        "problems": problems,
    }
