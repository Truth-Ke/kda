#!/usr/bin/env python3
"""KDA MetaX CLI: probe, clock, run, profile.

This is a thin entry over two deep modules:
  platforms.MetaXBackend  device/SDK/tool identification and profiling
  command_runner          command execution and evidence logging

It does not orchestrate tasks, parse benchmark metrics or decide candidates;
those belong to the workflow and the Task Contract.

Exit codes:
  0   success
  2   usage error
  3   environment problem, or profiling evidence unavailable/manual
  4   profiling tool failed
  5   a declared evidence artifact is missing, stale, not valid JSON, or
      fails the benchmark evidence contract
  *   `run` returns the executed command's exit code unchanged
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

import duel_evidence
import profile_diagnosis
import stage_runner
import task_package
from benchmark_evidence import AA_FIELDS, WINDOW_FLOOR_MS, check_benchmark
from platforms import get_backend
from platforms.base import ProfileSpec
from runtime_env import (
    command_from_remainder,
    device_env,
    marker_is_stale,
    release_marker,
    wait_for_marker,
    window_floor,
    write_json,
)

KDA_ROOT = _REPO_ROOT
from runtime_env import (  # noqa: E402
    EXIT_ENV,
    EXIT_EVIDENCE,
    EXIT_OK,
    EXIT_TOOL,
    EXIT_USAGE,
)




























def cmd_probe(args: argparse.Namespace) -> int:
    backend = get_backend(args.platform)
    try:
        with device_env(args.device):
            snapshot = backend.probe()
    except (RuntimeError, ValueError) as exc:
        write_json(args.output, {"platform": args.platform, "error": str(exc)})
        print(f"probe failed: {exc}", file=sys.stderr)
        return EXIT_ENV
    write_json(args.output, snapshot.as_dict())
    print(args.output)
    if snapshot.chip is None or snapshot.device_count <= 0:
        print("no MetaX device detected by mx-smi", file=sys.stderr)
        return EXIT_ENV
    if args.device is not None and snapshot.selected_device is None:
        print(f"probe could not resolve device {args.device}", file=sys.stderr)
        return EXIT_ENV
    return EXIT_OK


def cmd_clock(args: argparse.Namespace) -> int:
    try:
        hint = ("" if args.fresh_after is not None
                else "; pass --fresh-after recorded after the removal")
        if args.wait_for and marker_is_stale(args.wait_for,
                                              args.fresh_after):
            raise RuntimeError(
                f"wait marker already exists (stale ready state): "
                f"{args.wait_for}; remove it before starting the runner{hint}")
        if args.release and marker_is_stale(args.release, args.fresh_after):
            raise RuntimeError(
                f"release marker already exists (stale go state): "
                f"{args.release}; remove it before starting the runner{hint}")
        if args.wait_for:
            wait_for_marker(args.wait_for, args.timeout)
        backend = get_backend(args.platform)
        with device_env(args.device):
            snapshot = backend.clock()
        if args.device is not None and snapshot.selected_device is None:
            raise RuntimeError(
                f"clock could not resolve device {args.device}")
        payload = snapshot.as_dict()
        if args.output:
            write_json(args.output, payload)
            print(args.output)
        else:
            print(json.dumps(payload, indent=2))
    except (RuntimeError, ValueError, TimeoutError, OSError) as exc:
        print(f"clock probe failed: {exc}", file=sys.stderr)
        return EXIT_ENV
    if args.release:
        try:
            release_marker(args.release)
        except OSError as exc:
            print(f"clock release failed: {exc}", file=sys.stderr)
            return EXIT_ENV
    return EXIT_OK






def cmd_check_benchmark(args: argparse.Namespace) -> int:
    try:
        payload = json.loads(Path(args.benchmark).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        print(f"benchmark check failed: {type(exc).__name__}: {exc}",
              file=sys.stderr)
        return EXIT_EVIDENCE
    task_contract = None
    floor = args.window_floor_ms or WINDOW_FLOOR_MS
    aa_estimator = args.aa_estimator
    if args.task_package:
        try:
            task_contract = task_package.load(
                args.task_package, Path(args.benchmark).resolve().parent)
        except task_package.PackageError as exc:
            print(f"task package failed: {exc}", file=sys.stderr)
            return EXIT_USAGE
        frozen_floor = task_contract["ab_frozen"].get("window_floor_ms")
        if args.window_floor_ms is None:
            floor = frozen_floor
        elif args.window_floor_ms != frozen_floor:
            print(
                f"--window-floor-ms {args.window_floor_ms:g} does not match "
                f"task package {frozen_floor!r}", file=sys.stderr)
            return EXIT_USAGE
    problems = check_benchmark(payload, window_floor_ms=floor,
                               expected_device=args.device,
                               task_contract=task_contract,
                               aa_estimator=aa_estimator)
    print(json.dumps({"benchmark": args.benchmark, "passed": not problems,
                      "window_floor_ms": floor,
                      "expected_device": args.device,
                      "task_package": (
                          task_contract["package_id"] if task_contract else None),
                      "aa_estimator": (aa_estimator or "legacy-window-pair"),
                      "problems": problems}, indent=2))
    return EXIT_OK if not problems else EXIT_EVIDENCE


def cmd_check_duel(args: argparse.Namespace) -> int:
    try:
        payload = json.loads(Path(args.duel).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        print(f"duel check failed: {type(exc).__name__}: {exc}",
              file=sys.stderr)
        return EXIT_EVIDENCE
    try:
        workspace = (args.workspace if args.workspace
                     else Path(args.duel).resolve().parent)
        task_contract = task_package.load(args.task_package, workspace)
    except task_package.PackageError as exc:
        print(f"task package failed: {exc}", file=sys.stderr)
        return EXIT_USAGE
    problems = duel_evidence.check_duel(
        payload, task_contract, expected_device=args.device)
    result = {"duel": args.duel, "passed": not problems,
              "task_package": task_contract["package_id"],
              "expected_device": args.device,
              "summary": (payload.get("summary")
                          if isinstance(payload, dict) else None),
              "problems": problems}
    if args.output:
        write_json(args.output, result)
    print(json.dumps(result, indent=2))
    return EXIT_OK if not problems else EXIT_EVIDENCE




def cmd_check_workspace(args: argparse.Namespace) -> int:
    try:
        task_contract = task_package.load(args.task_package, args.workspace)
    except task_package.PackageError as exc:
        print(f"task package failed: {exc}", file=sys.stderr)
        return EXIT_USAGE
    violations = task_package.check_workspace(
        args.workspace, args.workspace_manifest, task_contract["allowlist"])
    result = {"workspace": str(Path(args.workspace).resolve()),
              "task_package": task_contract["package_id"],
              "passed": not violations,
              "violations": violations}
    if args.output:
        write_json(args.output, result)
    print(json.dumps(result, indent=2))
    return EXIT_OK if not violations else EXIT_EVIDENCE


















def _check_profile_diagnosis(args: argparse.Namespace, output_dir: Path,
                             profile_status: str) -> tuple[dict, bool]:
    """Checks the optional diagnosis record and writes its check document.

    The check is evidence, not a second profiler: it never rewrites a raw
    artifact. A missing or malformed diagnosis fails the command with exit 5,
    independently of the profiler status.
    """
    diagnosis_path = Path(args.diagnosis)
    if not diagnosis_path.is_absolute():
        diagnosis_path = Path(args.cwd or os.getcwd()) / diagnosis_path
    diagnosis_path = diagnosis_path.resolve()
    check_path = output_dir / "diagnosis_check.json"
    try:
        payload, problems = profile_diagnosis.load(diagnosis_path, output_dir)
    except profile_diagnosis.DiagnosisError as exc:
        payload, problems = None, [str(exc)]
    record = {
        "schema": "kda.profile_diagnosis_check/1",
        "diagnosis": str(diagnosis_path),
        "profile_dir": str(output_dir.resolve()),
        "tool": payload.get("tool") if isinstance(payload, dict) else None,
        "profile_status": profile_status,
        "check": str(check_path.resolve()),
        "passed": not problems,
        "problems": problems,
    }
    write_json(check_path, record)
    for problem in problems:
        print(f"diagnosis check: {problem}", file=sys.stderr)
    return record, not problems


def _profile_exit(status: str, diagnosis_ok: bool) -> int:
    if not diagnosis_ok:
        return EXIT_EVIDENCE
    if status == "completed":
        return EXIT_OK
    if status in ("manual_required", "unavailable"):
        return EXIT_ENV
    return EXIT_TOOL


def cmd_profile(args: argparse.Namespace) -> int:
    command = command_from_remainder(args.command) if args.command else []
    backend = get_backend(args.platform)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    spec = ProfileSpec(tool=args.tool, command=command, output_dir=output_dir,
                       cwd=args.cwd, timeout_s=args.timeout)
    try:
        with device_env(args.device):
            result = backend.profile(spec)
    except (RuntimeError, OSError) as exc:
        payload = {
            "tool": args.tool,
            "status": "unavailable",
            "returncode": None,
            "message": str(exc),
            "tool_version": None,
            "timeout_s": args.timeout,
            "output_dir": str(output_dir),
            "command": command,
            "cwd": args.cwd,
            "device": args.device,
        }
        diagnosis = None
        diagnosis_ok = True
        if args.diagnosis:
            diagnosis, diagnosis_ok = _check_profile_diagnosis(
                args, output_dir, "unavailable")
            payload["diagnosis"] = diagnosis
        try:
            write_json(output_dir / "profile.json", payload)
        except OSError:
            pass
        print(f"profile failed: {exc}", file=sys.stderr)
        return _profile_exit("unavailable", diagnosis_ok)

    payload = {
        "tool": args.tool,
        "status": result.status,
        "returncode": result.returncode,
        "message": result.message,
        "tool_version": result.tool_version,
        "timeout_s": result.timeout_s,
        "output_dir": str(result.output_dir),
        "command": command,
        "cwd": args.cwd,
        "device": args.device,
    }
    diagnosis = None
    diagnosis_ok = True
    if args.diagnosis:
        diagnosis, diagnosis_ok = _check_profile_diagnosis(
            args, output_dir, result.status)
        payload["diagnosis"] = diagnosis
    write_json(output_dir / "profile.json", payload)
    with open(output_dir / "summary.md", "w", encoding="utf-8") as handle:
        handle.write(f"# Profile: {args.tool}\n\n")
        handle.write(f"- status: {result.status}\n")
        handle.write(f"- returncode: {result.returncode}\n")
        handle.write(f"- tool version: {result.tool_version}\n")
        handle.write(f"- timeout: {result.timeout_s} s\n")
        handle.write(f"- cwd: `{args.cwd or os.getcwd()}`\n")
        handle.write(f"- command: `{' '.join(command)}`\n")
        if result.message:
            handle.write(f"- message: {result.message}\n")
        if diagnosis is not None:
            handle.write(f"- diagnosis check: {'passed' if diagnosis_ok else 'failed'}\n")
            handle.write(f"- diagnosis check path: `{diagnosis['check']}`\n")
        raw_dir = output_dir / "raw"
        if raw_dir.is_dir():
            raw_files = sorted(str(path.relative_to(output_dir))
                               for path in raw_dir.rglob("*") if path.is_file())
            handle.write(f"- raw files: {len(raw_files)}\n")
            for path in raw_files:
                handle.write(f"  - `{path}`\n")
    print(output_dir / "profile.json")

    return _profile_exit(result.status, diagnosis_ok)


def cmd_check_diagnosis(args: argparse.Namespace) -> int:
    profile_dir = Path(args.profile_dir)
    try:
        payload, problems = profile_diagnosis.load(args.diagnosis, profile_dir)
    except profile_diagnosis.DiagnosisError as exc:
        print(f"diagnosis check failed: {exc}", file=sys.stderr)
        return EXIT_EVIDENCE
    result = {
        "schema": "kda.profile_diagnosis_check/1",
        "diagnosis": str(Path(args.diagnosis).resolve()),
        "profile_dir": str(profile_dir.resolve()),
        "tool": payload.get("tool") if isinstance(payload, dict) else None,
        "check": (str(Path(args.output).resolve()) if args.output else None),
        "passed": not problems,
        "problems": problems,
    }
    if args.output:
        write_json(args.output, result)
    print(json.dumps(result, indent=2))
    return EXIT_OK if not problems else EXIT_EVIDENCE




def add_run_arguments(run: argparse.ArgumentParser) -> None:
    run.add_argument("--platform", default="metax", choices=["metax"])
    run.add_argument("--stage", required=True,
                     help="stage label for evidence: build/validate/benchmark/diagnose")
    run.add_argument("--log-dir", required=True)
    run.add_argument("--cwd", default=None)
    run.add_argument("--timeout", type=float, default=None)
    run.add_argument("--artifact", action="append", default=[], metavar="PATH",
                     help="record size/sha256 of a produced artifact (repeatable)")
    run.add_argument("--expect-json", action="append", default=[], metavar="PATH",
                     help="record and require a parseable JSON artifact (repeatable)")
    run.add_argument("--check-benchmark", action="store_true",
                     help="validate the declared benchmark.json as evidence")
    run.add_argument("--check-duel", action="store_true",
                     help="validate the declared duel.json as formal "
                          "same-binary incumbent-duel evidence (requires "
                          "--stage duel)")
    run.add_argument("--run-id", default=None,
                     help="run id recorded in the attempt ledger "
                          "(default: inferred from runs/<id>/...)")
    run.add_argument("--formal", action="store_true",
                     help="mark this stage as formal in the attempt ledger")
    run.add_argument("--window-floor-ms", type=window_floor, default=None,
                     help="frozen task window floor checked with --check-benchmark")
    run.add_argument("--device", type=int, default=None,
                     help="pin both visibility variables for the stage")
    run.add_argument("--evaluator-file", action="append", default=[],
                     metavar="PATH",
                     help="include a task reference/timer file in the "
                          "evaluator provenance hash (repeatable)")
    run.add_argument("--task-package", default=None, metavar="DIR",
                     help="harness-owned read-only task package outside the "
                          "workspace; verifies its hashes and contract")
    run.add_argument("--workspace-manifest", default=None, metavar="JSON",
                     help="baseline workspace file hashes for the "
                          "mechanical allowlist check")
    run.add_argument("--ledger", default=None, metavar="PATH",
                     help="append the attempt record to this external "
                          "harness-owned ledger file")
    run.add_argument("--require-correctness", default=None, metavar="JSON",
                     help="benchmark stage requires this correctness.json "
                          "with pass=true")
    run.add_argument("--build-guard", action="store_true",
                     help="build stage: refuse a contended compiler window, "
                          "then verify the declared source/binary identity")
    run.add_argument("--build-guard-idle-rebuild", action="store_true",
                     help="with --build-guard: re-run the same build command "
                          "once and require identical source/binary hashes")
    run.add_argument("--build-guard-wait", type=float, default=0.0,
                     metavar="SECONDS",
                     help="with --build-guard: wait this long for an idle "
                          "compiler window before failing")
    run.add_argument("--build-guard-replay-not-required", default=None,
                     metavar="REASON",
                     help="with --build-guard: declare that this build is not "
                          "a lineage arm and does not replay, with a reason")
    run.add_argument("--build-guard-determinism", default=None, metavar="JSON",
                     help="with --build-guard: bind a build-determinism probe "
                          "record; a not_required replay needs a "
                          "nondeterministic record and a retry policy")
    run.add_argument("command", nargs=argparse.REMAINDER)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    subparsers = parser.add_subparsers(dest="action", required=True)

    probe = subparsers.add_parser("probe", help="identify devices, SDK and tools")
    probe.add_argument("--platform", default="metax", choices=["metax"])
    probe.add_argument("--device", type=int, default=None,
                       help="pin both visibility variables to this device")
    probe.add_argument("--output", required=True, help="environment.json path")
    probe.set_defaults(func=cmd_probe)

    clock = subparsers.add_parser("clock", help="read the current XCORE/MC clocks")
    clock.add_argument("--platform", default="metax", choices=["metax"])
    clock.add_argument("--device", type=int, default=None,
                       help="pin both visibility variables to this device")
    clock.add_argument("--wait-for", default=None, metavar="PATH",
                       help="wait for this marker before sampling (warm handshake)")
    clock.add_argument("--release", default=None, metavar="PATH",
                       help="touch this marker after a successful sample")
    clock.add_argument("--timeout", type=float, default=30.0,
                       help="seconds to wait for --wait-for")
    clock.add_argument("--fresh-after", type=float, default=None,
                       metavar="EPOCH",
                       help="only a wait/release marker older than this "
                            "epoch is stale; record it after removing the "
                            "markers and before starting the runner")
    clock.add_argument("--output", default=None,
                       help="write the clock snapshot here instead of stdout")
    clock.set_defaults(func=cmd_clock)


    run = subparsers.add_parser("run", help="execute a Task Contract stage command")
    add_run_arguments(run)
    run.set_defaults(func=stage_runner.run_stage)

    check = subparsers.add_parser(
        "check-benchmark", help="validate a benchmark evidence JSON")
    check.add_argument("--benchmark", required=True)
    check.add_argument("--window-floor-ms", type=window_floor, default=None,
                       help="frozen task window floor (default: schema 0.2 ms)")
    check.add_argument("--device", type=int, default=None,
                       help="require device.visibility to name this device; "
                            "does not execute anything")
    check.add_argument("--task-package", default=None, metavar="DIR",
                       help="harness-owned task package whose frozen "
                            "contract the document must match")
    check.add_argument("--aa-estimator", default=None,
                       choices=sorted(AA_FIELDS),
                       help="A/A estimator the document must declare")
    check.set_defaults(func=cmd_check_benchmark)

    check_duel = subparsers.add_parser(
        "check-duel", help="validate formal incumbent-duel evidence JSON")
    check_duel.add_argument("--duel", required=True)
    check_duel.add_argument("--task-package", required=True, metavar="DIR")
    check_duel.add_argument("--workspace", default=None, metavar="DIR",
                            help="task workspace; defaults to the duel's "
                                 "parent directory")
    check_duel.add_argument("--device", type=int, default=None,
                            help="require device.visibility to name this "
                                 "device; does not execute anything")
    check_duel.add_argument("--output", default=None)
    check_duel.set_defaults(func=cmd_check_duel)


    check_workspace = subparsers.add_parser(
        "check-workspace", help="check the workspace allowlist without a stage")
    check_workspace.add_argument("--task-package", required=True, metavar="DIR")
    check_workspace.add_argument("--workspace", required=True, metavar="DIR")
    check_workspace.add_argument("--workspace-manifest", required=True,
                                 metavar="JSON")
    check_workspace.add_argument("--output", default=None)
    check_workspace.set_defaults(func=cmd_check_workspace)









    profile = subparsers.add_parser("profile", help="collect profiling evidence")
    profile.add_argument("--platform", default="metax", choices=["metax"])
    profile.add_argument("--tool", required=True, choices=["mctracer", "mcprofiler"])
    profile.add_argument("--output-dir", required=True)
    profile.add_argument("--cwd", default=None)
    profile.add_argument("--device", type=int, default=None,
                         help="pin both visibility variables for the profile")
    profile.add_argument("--timeout", type=float, default=60.0,
                         help="profiler timeout in seconds")
    profile.add_argument("--diagnosis", default=None, metavar="JSON",
                         help="checked diagnosis record; its schema check is "
                              "written to <output-dir>/diagnosis_check.json")
    profile.add_argument("command", nargs=argparse.REMAINDER)
    profile.set_defaults(func=cmd_profile)

    check_diagnosis = subparsers.add_parser(
        "check-diagnosis",
        help="validate a profiler diagnosis record against its raw artifacts")
    check_diagnosis.add_argument("--diagnosis", required=True)
    check_diagnosis.add_argument("--profile-dir", required=True)
    check_diagnosis.add_argument("--output", default=None)
    check_diagnosis.set_defaults(func=cmd_check_diagnosis)


    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.action == "run" and not args.command:
        parser.print_usage(sys.stderr)
        return EXIT_USAGE
    if args.action == "profile" and args.tool == "mctracer" and not args.command:
        parser.print_usage(sys.stderr)
        return EXIT_USAGE
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
