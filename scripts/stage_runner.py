"""The operator stage runner.

One deep entry point for a Task Contract stage: validate the run inputs, prepare
the backend environment, run the command, record artifacts and checks, collect
provenance, append ledgers, and let optional integration hooks extend the
record. The CLI only parses arguments and calls `run_stage`.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import time
from pathlib import Path
from typing import Mapping

import attempt_log
import build_determinism
import build_guard
import duel_evidence
import provenance
import run_hooks
import task_package
from benchmark_evidence import WINDOW_FLOOR_MS, check_benchmark
from command_runner import run_command
from platforms import get_backend

from runtime_env import (
    EXIT_ENV,
    EXIT_EVIDENCE,
    EXIT_OK,
    EXIT_USAGE,
    apply_device,
    command_from_remainder,
    sha256,
    write_json,
)

KDA_ROOT = Path(__file__).resolve().parents[1]


def run_stage(args: argparse.Namespace, hooks=None) -> int:
    if args.check_benchmark and args.stage != "benchmark":
        print("--check-benchmark requires --stage benchmark", file=sys.stderr)
        return EXIT_USAGE
    if args.window_floor_ms is not None and not args.check_benchmark:
        print("--window-floor-ms requires --check-benchmark", file=sys.stderr)
        return EXIT_USAGE
    benchmark_json = [path for path in args.expect_json
                      if Path(path).name == "benchmark.json"]
    if args.check_benchmark and not benchmark_json:
        print("--check-benchmark requires --expect-json .../benchmark.json",
              file=sys.stderr)
        return EXIT_USAGE
    duel_json = [path for path in args.expect_json
                 if Path(path).name == "duel.json"]
    if args.check_duel and args.stage != "duel":
        print("--check-duel requires --stage duel", file=sys.stderr)
        return EXIT_USAGE
    if args.check_duel and not args.task_package:
        print("--check-duel requires --task-package", file=sys.stderr)
        return EXIT_USAGE
    if args.check_duel and not duel_json:
        print("--check-duel requires --expect-json .../duel.json",
              file=sys.stderr)
        return EXIT_USAGE
    if args.stage == "duel" and not args.task_package:
        print("--stage duel requires --task-package", file=sys.stderr)
        return EXIT_USAGE
    if args.require_correctness and args.stage != "benchmark":
        print("--require-correctness requires --stage benchmark",
              file=sys.stderr)
        return EXIT_USAGE
    if (args.build_guard or args.build_guard_idle_rebuild
            or args.build_guard_wait or args.build_guard_replay_not_required
            or args.build_guard_determinism):
        if args.stage != "build":
            print("--build-guard requires --stage build", file=sys.stderr)
            return EXIT_USAGE
        if args.build_guard_idle_rebuild and not args.build_guard:
            print("--build-guard-idle-rebuild requires --build-guard",
                  file=sys.stderr)
            return EXIT_USAGE
        if args.build_guard_wait and not args.build_guard:
            print("--build-guard-wait requires --build-guard",
                  file=sys.stderr)
            return EXIT_USAGE
        if args.build_guard_determinism and not args.build_guard:
            print("--build-guard-determinism requires --build-guard",
                  file=sys.stderr)
            return EXIT_USAGE
        if args.build_guard_replay_not_required and not args.build_guard:
            print("--build-guard-replay-not-required requires --build-guard",
                  file=sys.stderr)
            return EXIT_USAGE
        if (args.build_guard_replay_not_required
                and args.build_guard_idle_rebuild):
            print("--build-guard-idle-rebuild and "
                  "--build-guard-replay-not-required are exclusive",
                  file=sys.stderr)
            return EXIT_USAGE
        if args.build_guard_replay_not_required is not None and not (
                args.build_guard_replay_not_required.strip()):
            print("--build-guard-replay-not-required needs a reason",
                  file=sys.stderr)
            return EXIT_USAGE
        if not any(Path(path).name == "manifest.json"
                   for path in args.expect_json):
            print("--build-guard requires --expect-json .../manifest.json",
                  file=sys.stderr)
            return EXIT_USAGE
    if args.workspace_manifest and not args.task_package:
        print("--workspace-manifest requires --task-package", file=sys.stderr)
        return EXIT_USAGE
    base_dir = Path(args.cwd or os.getcwd()).resolve()
    external_ledger_path = None
    if args.ledger:
        candidate = Path(args.ledger)
        if not candidate.is_absolute():
            candidate = base_dir / candidate
        candidate = candidate.resolve()
        if candidate.is_relative_to(base_dir):
            print("--ledger must be outside the task workspace", file=sys.stderr)
            return EXIT_USAGE
        external_ledger_path = candidate
    task_contract = None
    contract_evaluator_files: list[str] = []
    if hooks is not None:
        try:
            hooks.prepare(args, base_dir)
        except run_hooks.HookError as exc:
            print(str(exc), file=sys.stderr)
            return exc.exit_code
    if args.require_correctness:
        correctness_path = Path(args.require_correctness)
        if not correctness_path.is_absolute():
            correctness_path = base_dir / correctness_path
        try:
            correctness = json.loads(
                correctness_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            print(f"correctness gate failed: {exc}", file=sys.stderr)
            return EXIT_EVIDENCE
        if not isinstance(correctness, dict) or correctness.get("pass") is not True:
            print("correctness gate failed: pass is not true", file=sys.stderr)
            return EXIT_EVIDENCE
    if args.task_package:
        try:
            task_contract = task_package.load(args.task_package, base_dir)
        except task_package.PackageError as exc:
            print(f"task package failed: {exc}", file=sys.stderr)
            return EXIT_USAGE
        contract_evaluator_files = task_contract["evaluator_files"]
        if args.workspace_manifest:
            violations = task_package.check_workspace(
                base_dir, args.workspace_manifest,
                task_contract["allowlist"])
            if violations:
                for violation in violations:
                    print(f"workspace boundary: {violation}", file=sys.stderr)
                return EXIT_EVIDENCE
        if args.check_benchmark:
            frozen_floor = task_contract["ab_frozen"].get("window_floor_ms")
            if args.window_floor_ms is None:
                args.window_floor_ms = frozen_floor
            elif args.window_floor_ms != frozen_floor:
                print(
                    f"--window-floor-ms {args.window_floor_ms:g} does not "
                    f"match task package {frozen_floor!r}", file=sys.stderr)
                return EXIT_USAGE
    if hooks is not None and task_contract is not None:
        problems = hooks.validate_task_contract(task_contract)
        for problem in problems:
            print(f"task contract: {problem}", file=sys.stderr)
        if problems:
            return EXIT_USAGE
    command = command_from_remainder(args.command)
    backend = get_backend(args.platform)
    try:
        env = backend.prepare_env(os.environ)
    except RuntimeError as exc:
        print(f"environment error: {exc}", file=sys.stderr)
        return EXIT_ENV
    env = apply_device(env, args.device)
    env = _stage_env(env, stage=args.stage, log_dir=args.log_dir,
                     platform=args.platform, device=args.device)
    if task_contract is not None:
        env["KDA_TASK_PACKAGE"] = task_contract["package_path"]
        env["KDA_TASK_PACKAGE_ID"] = task_contract["package_id"]
    env["KDA_WORKSPACE"] = str(base_dir)
    try:
        attempt = attempt_log.open_attempt(args.log_dir)
    except OSError as exc:
        print(f"attempt log failed: {exc}", file=sys.stderr)
        return EXIT_ENV
    build_guard_record = None
    build_guard_path = None
    build_guard_phases: dict[str, dict] = {}
    build_guard_started = time.time()
    build_guard_replay = None
    build_guard_determinism = None
    if args.build_guard:
        if args.build_guard_idle_rebuild:
            build_guard_replay = build_guard.replay_policy("required")
        elif args.build_guard_replay_not_required is not None:
            build_guard_replay = build_guard.replay_policy(
                "not_required", args.build_guard_replay_not_required)
        else:
            build_guard_replay = build_guard.replay_policy("optional")
    if args.build_guard_determinism:
        determinism_path = Path(args.build_guard_determinism)
        if not determinism_path.is_absolute():
            determinism_path = base_dir / determinism_path
        try:
            probe_record = build_determinism.load(determinism_path)
            build_guard_determinism = build_determinism.binding(
                determinism_path, probe_record)
        except (OSError, ValueError) as exc:
            print(f"build determinism failed: {exc}", file=sys.stderr)
            return EXIT_EVIDENCE
    manifest_json = [path for path in args.expect_json
                     if Path(path).name == "manifest.json"]
    if args.build_guard:
        pre = build_guard.wait_for_idle(
            base_dir, wait_seconds=args.build_guard_wait,
            exclude_pids=build_guard.ancestor_pids())
        pre["phase"] = "pre"
        pre["passed"] = bool(pre["clear"])
        build_guard_phases["pre"] = pre
        if not pre["clear"]:
            build_guard_record = build_guard.combine(
                build_guard_phases, workspace=base_dir, command=command,
                started_at=build_guard_started, replay=build_guard_replay,
                determinism=build_guard_determinism)
            build_guard_path = write_json(
                Path(args.log_dir) / "build_guard.json", build_guard_record)
            print("build guard: busy: " + json.dumps(
                {"toolchain": pre["toolchain"],
                 "workspace_builds": pre["workspace_builds"]}),
                file=sys.stderr)
            print(json.dumps({"stage": "build", "build_guard": {
                "path": str(build_guard_path), "passed": False,
                "phases": ["pre"]}}))
            return EXIT_ENV
    result = run_command(command, stage=args.stage, log_dir=args.log_dir, env=env,
                         timeout=args.timeout, cwd=args.cwd,
                         attempt=attempt.number)
    if args.build_guard:
        post = build_guard.verify_build(
            base_dir, manifest_json[0], args.artifact, base_dir=base_dir)
        post["phase"] = "post"
        build_guard_phases["post"] = post
        if args.build_guard_idle_rebuild:
            rebuild = build_guard.idle_rebuild(
                command, workspace=base_dir, build_dir=result.log_dir,
                manifest_path=manifest_json[0], artifacts=args.artifact,
                base_dir=base_dir, env=env, timeout=args.timeout)
            rebuild["phase"] = "rebuild"
            build_guard_phases["rebuild"] = rebuild
        build_guard_record = build_guard.combine(
            build_guard_phases, workspace=base_dir, command=command,
            started_at=build_guard_started, replay=build_guard_replay,
            determinism=build_guard_determinism)
        build_guard_path = write_json(
            Path(result.log_dir) / "build_guard.json", build_guard_record)
        for problem in build_guard_record["problems"]:
            print(f"build guard: {problem}", file=sys.stderr)
    evidence_ok = True
    artifacts_path = None
    records: list[dict] = []
    if args.artifact or args.expect_json:
        try:
            records, evidence_ok = _record_artifacts(
                result.log_dir, args.artifact, args.expect_json,
                args.cwd or os.getcwd(), since=result.started_at,
                attempt_dir=attempt.directory)
            artifacts_path = str(Path(result.log_dir) / "artifacts.json")
        except OSError as exc:
            print(f"artifact record failed: {exc}", file=sys.stderr)
            evidence_ok = False
    checks_ok = True
    checks: dict[str, dict] = {}
    if args.check_benchmark:
        try:
            checks_ok, checks = _check_benchmarks(
                benchmark_json, args.cwd or os.getcwd(), result.log_dir,
                window_floor_ms=args.window_floor_ms or WINDOW_FLOOR_MS,
                expected_device=args.device,
                task_contract=task_contract,
                aa_estimator=(hooks.aa_estimator()
                              if hooks is not None else None))
        except OSError as exc:
            print(f"benchmark check failed: {exc}", file=sys.stderr)
            checks_ok = False
        for entry in checks.values():
            for problem in entry["problems"]:
                print(f"benchmark check: {problem}", file=sys.stderr)
    duel_checks_ok = True
    duel_checks: dict | None = None
    if args.check_duel:
        try:
            duel_path = Path(duel_json[0])
            if not duel_path.is_absolute():
                duel_path = Path(args.cwd or os.getcwd()) / duel_path
            duel_path = duel_path.resolve()
            payload = json.loads(duel_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            print(f"duel check failed: {type(exc).__name__}: {exc}",
                  file=sys.stderr)
            duel_checks_ok = False
        else:
            problems = duel_evidence.check_duel(
                payload, task_contract, expected_device=args.device)
            duel_checks_ok = not problems
            for problem in problems:
                print(f"duel check: {problem}", file=sys.stderr)
            write_json(Path(result.log_dir) / "duel_check.json", {
                "duel": str(duel_path),
                "passed": duel_checks_ok,
                "problems": problems,
                "task_package": task_contract["package_id"],
                "expected_device": args.device,
                "summary": (payload.get("summary")
                            if isinstance(payload, dict) else None),
            })
            duel_checks = {
                "passed": duel_checks_ok,
                "problems": problems,
                "duel": str(duel_path),
                "summary": (payload.get("summary")
                            if isinstance(payload, dict) else None),
            }
    try:
        provenance_record = provenance.collect(
            KDA_ROOT, log_dir=result.log_dir,
            evaluator_files=[*args.evaluator_file,
                             *contract_evaluator_files],
            base_dir=base_dir)
    except (OSError, ValueError) as exc:
        provenance_record = {
            "errors": [f"provenance collection failed: "
                       f"{type(exc).__name__}: {exc}"]}
    ledger = None
    run_id = args.run_id or _infer_run_id(args.log_dir)
    ledger_entry = {
        "run_id": run_id,
        "formal": bool(args.formal),
        "attempt": attempt.number,
        "stage": result.stage,
        "command": list(result.command),
        "started_at": round(result.started_at, 3),
        "ended_at": round(result.started_at + result.duration_s, 3),
        "duration_s": result.duration_s,
        "exit_code": result.exit_code,
        "timed_out": result.timed_out,
        "artifacts_ok": evidence_ok,
        "provenance": provenance_record,
        "declared": [
            {
                "path": record["path"],
                "sha256": record["sha256"],
                "json_valid": record["json_valid"],
                "fresh": record["fresh"],
                "copy": record["declared_copy"],
                "copy_error": record["declared_copy_error"],
                "json_error": record["json_error"],
            }
            for record in records if record.get("declared")
        ],
        "attempt_dir": str(Path(attempt.directory).resolve()),
        "log_dir": str(Path(result.log_dir).resolve()),
    }
    if build_guard_record is not None:
        ledger_entry["build_guard"] = {
            "path": str(build_guard_path),
            "sha256": (hashlib.sha256(
                Path(build_guard_path).read_bytes()).hexdigest()
                if build_guard_path else None),
            "passed": build_guard_record["passed"],
            "phases": sorted(build_guard_record["phases"]),
            "replay": build_guard_record.get("replay"),
            "determinism": build_guard_record.get("determinism"),
            "problems": build_guard_record["problems"],
            "source_sha256": (build_guard_record["phases"].get(
                "post", {}).get("source_sha256")),
            "binary_sha256": (build_guard_record["phases"].get(
                "post", {}).get("binary_sha256")),
        }
    if args.device is not None:
        ledger_entry["device"] = args.device
    if task_contract is not None:
        ledger_entry["task_package"] = {
            "package_id": task_contract["package_id"],
            "path": task_contract["package_path"],
            "manifest_sha256": task_contract["manifest_sha256"],
            "task_yaml": task_contract["task_yaml"],
            "task_yaml_sha256": task_contract["task_yaml_sha256"],
            "evaluator_files": task_contract["evaluator_files"],
            "evaluator_hashes": task_contract["evaluator_hashes"],
            "held_out": task_contract["held_out"],
            "held_out_sha256": task_contract["held_out_sha256"],
        }
    if args.require_correctness:
        ledger_entry["correctness_gate"] = {
            "path": str(args.require_correctness),
            "pass": True,
        }
    if args.check_benchmark:
        ledger_entry["benchmark_check"] = {
            "passed": checks_ok,
            "window_floor_ms": args.window_floor_ms or WINDOW_FLOOR_MS,
            "expected_device": args.device,
            "aa_estimator": (hooks.aa_estimator()
                             if hooks is not None else None)
                            or "legacy-window-pair",
            "problems": [
                f"{path}: {problem}"
                for path, check in sorted(checks.items())
                for problem in check["problems"]
            ],
        }
    if duel_checks is not None:
        ledger_entry["duel_check"] = duel_checks
    hook_result = {"ok": True, "ledger": {}, "summary": {}}
    if hooks is not None:
        hook_result = hooks.inspect(result, args, task_contract, attempt,
                                    ledger_entry)
    ledger_entry.update(hook_result.get("ledger", {}))
    hook_ok = bool(hook_result.get("ok", True))
    if hooks is not None:
        hook_ok = hooks.finalize(ledger_entry) and hook_ok
    try:
        ledger = attempt_log.append_ledger(result.log_dir, ledger_entry)
    except OSError as exc:
        print(f"attempt ledger failed: {exc}", file=sys.stderr)
        evidence_ok = False
    external_ledger = None
    if external_ledger_path is not None:
        try:
            external_ledger = attempt_log.append_ledger_file(
                external_ledger_path, ledger_entry)
        except OSError as exc:
            print(f"external attempt ledger failed: {exc}", file=sys.stderr)
            evidence_ok = False
    summary = {"stage": result.stage, "attempt": attempt.number,
               "run_id": run_id, "formal": bool(args.formal),
               "exit_code": result.exit_code,
               "duration_s": result.duration_s,
               "log_dir": str(Path(result.log_dir).resolve()),
               "artifacts": artifacts_path}
    if ledger is not None:
        summary["attempts_log"] = str(ledger)
    if external_ledger is not None:
        summary["external_ledger"] = str(external_ledger)
    if task_contract is not None:
        summary["task_package"] = task_contract["package_id"]
    if args.device is not None:
        summary["device"] = args.device
    if args.check_benchmark:
        summary["benchmark_check"] = {"passed": checks_ok,
                                      "paths": sorted(checks),
                                      "window_floor_ms": (args.window_floor_ms
                                                          or WINDOW_FLOOR_MS),
                                      "expected_device": args.device}
    if duel_checks is not None:
        summary["duel_check"] = {
            "passed": duel_checks["passed"],
            "duel": duel_checks["duel"],
            "decision": (duel_checks["summary"] or {}).get("decision"),
        }
    summary.update(hook_result.get("summary", {}))
    build_guard_ok = build_guard_record is None or build_guard_record["passed"]
    if build_guard_record is not None:
        summary["build_guard"] = {
            "path": str(build_guard_path),
            "passed": build_guard_record["passed"],
            "phases": sorted(build_guard_record["phases"]),
            "determinism": build_guard_record.get("determinism"),
        }
    print(json.dumps(summary))
    if result.exit_code != 0:
        return result.exit_code
    return (EXIT_OK if evidence_ok and checks_ok and duel_checks_ok
            and hook_ok and build_guard_ok else EXIT_EVIDENCE)



def _infer_run_id(log_dir: str | Path) -> str | None:
    """Returns the `runs/<run_id>/...` component when the path has one."""
    parts = Path(log_dir).resolve().parts
    for index, part in enumerate(parts[:-1]):
        if part == "runs":
            return parts[index + 1]
    return None



def _stage_env(base: Mapping[str, str], *, stage: str, log_dir: str | Path,
               platform: str, device: int | None = None) -> dict[str, str]:
    """Adds the stage identity the task scripts use to prove KDA provenance.

    A formal run must be executed through `kda.py run`; the scripts compare
    these values with their own run id and stage directory. The variables are
    set for every stage, including development invocations, so a script can
    distinguish the two cases without guessing. `KDA_ROOT` names the checkout
    that launched the stage, so a stage script can call back into the same KDA
    (for example `"$KDA_ROOT/scripts/kda.py" clock`) without hard-coding the
    path. `KDA_DEVICE` is present only when the stage was pinned with
    `--device`.
    """
    env = dict(base)
    env["KDA_STAGE"] = stage
    env["KDA_LOG_DIR"] = str(Path(log_dir).resolve())
    env["KDA_PLATFORM"] = platform
    env["KDA_ROOT"] = str(KDA_ROOT)
    if device is not None:
        env["KDA_DEVICE"] = str(device)
    return env



def _record_artifacts(log_dir: str | Path, artifacts: list[str],
                      expected_json: list[str], base_dir: str | Path,
                      since: float | None = None,
                      attempt_dir: str | Path | None = None
                      ) -> tuple[list[dict], bool]:
    """Records size/sha256 and validates declared JSON evidence.

    Relative paths are resolved against the command's working directory. A
    missing artifact fails the stage; a malformed --expect-json also fails.
    When `since` is the stage start time, a declared JSON older than that
    fails as stale: a stage must produce the evidence it declares, not reuse
    a file from an earlier run. Staleness is recorded in `fresh`, not folded
    into `json_valid`.

    When `attempt_dir` is given, each existing declared JSON is copied into
    `<attempt_dir>/declared/NN_<name>` and the copy is recorded in
    `declared_copy`. A retry overwrites the run-root evidence; the copy keeps
    what the failed attempt actually declared. Copies are raw bytes, so even
    a malformed document remains available for diagnosis.
    """
    requested: list[tuple[str, bool]] = [(path, False) for path in artifacts]
    requested.extend((path, True) for path in expected_json)

    records: dict[str, dict] = {}
    declared_index = 0
    for raw, must_json in requested:
        path = Path(raw)
        if not path.is_absolute():
            path = Path(base_dir) / path
        path = path.resolve()
        record = records.get(str(path))
        if record is None:
            record = {
                "path": str(path),
                "declared": must_json,
                "exists": path.is_file(),
                "sha256": None,
                "size": None,
                "json_valid": None,
                "json_error": None,
                "mtime_ns": None,
                "fresh": None,
                "declared_copy": None,
                "declared_copy_error": None,
            }
            if record["exists"]:
                stat = path.stat()
                record["size"] = stat.st_size
                record["sha256"] = sha256(path)
                record["mtime_ns"] = stat.st_mtime_ns
            records[str(path)] = record
        record["declared"] = record["declared"] or must_json
        if not must_json:
            continue
        if record["exists"] and attempt_dir is not None:
            target = (Path(attempt_dir) / "declared"
                      / f"{declared_index:02d}_{path.name}")
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, target)
            except OSError as exc:
                record["declared_copy_error"] = (f"{type(exc).__name__}: "
                                                 f"{exc}")
            else:
                record["declared_copy"] = str(target)
        declared_index += 1
        record["json_valid"] = False
        if not record["exists"]:
            record["json_error"] = "missing"
            continue
        if since is not None and record["mtime_ns"] is not None:
            record["fresh"] = record["mtime_ns"] >= int((since - 2.0) * 1e9)
        try:
            with open(path, "r", encoding="utf-8") as handle:
                json.load(handle)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            record["json_error"] = f"{type(exc).__name__}: {exc}"
        else:
            record["json_valid"] = True
            if record["fresh"] is False:
                record["json_error"] = "stale: declared JSON predates the stage"

    result = list(records.values())
    target = Path(log_dir) / "artifacts.json"
    target.write_text(json.dumps({"artifacts": result}, indent=2) + "\n",
                      encoding="utf-8")
    valid = all(record["exists"] for record in result) and all(
        record["json_valid"] is not False for record in result) and all(
        record["fresh"] is not False for record in result)
    return result, valid



def _check_benchmarks(paths: list[str], base_dir: str | Path,
                      log_dir: str | Path,
                      window_floor_ms: float = WINDOW_FLOOR_MS,
                      expected_device: int | None = None,
                      task_contract: dict | None = None,
                      aa_estimator: str | None = None
                      ) -> tuple[bool, dict[str, dict]]:
    """Validates the declared benchmark JSON as evidence.

    The result is recorded in `evidence_check.json`, apart from
    `artifacts.json`. A missing or malformed JSON is skipped here because
    `_record_artifacts` already fails the stage; the check itself fails if no
    JSON could be inspected. `window_floor_ms` is the task's frozen floor;
    `expected_device` is the wrapper's `--device`, when one was given.
    """
    checks: dict[str, dict] = {}
    for raw in paths:
        path = Path(raw)
        if not path.is_absolute():
            path = Path(base_dir) / path
        path = path.resolve()
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            continue
        problems = check_benchmark(payload, window_floor_ms=window_floor_ms,
                                   expected_device=expected_device,
                                   task_contract=task_contract,
                                   aa_estimator=aa_estimator)
        checks[str(path)] = {"passed": not problems, "problems": problems}
    write_json(Path(log_dir) / "evidence_check.json",
                {"benchmark": checks, "window_floor_ms": window_floor_ms,
                 "expected_device": expected_device,
                 "aa_estimator": aa_estimator or "legacy-window-pair"})
    passed = bool(checks) and all(entry["passed"] for entry in checks.values())
    return passed, checks

