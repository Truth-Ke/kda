#!/usr/bin/env python3
"""KDA MetaX CLI: probe, run, profile.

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
  5   a declared evidence artifact is missing or not valid JSON
  *   `run` returns the executed command's exit code unchanged
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

from command_runner import run_command
from platforms import get_backend
from platforms.base import ProfileSpec

EXIT_OK = 0
EXIT_USAGE = 2
EXIT_ENV = 3
EXIT_TOOL = 4
EXIT_EVIDENCE = 5


def _write_json(path: str | Path, payload: dict) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with open(target, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2)
        handle.write("\n")
    return target


def _command_from_remainder(remainder: list[str]) -> list[str]:
    command = list(remainder)
    if command and command[0] == "--":
        command = command[1:]
    if not command:
        print("a target command is required after --", file=sys.stderr)
        raise SystemExit(EXIT_USAGE)
    return command


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _record_artifacts(log_dir: str | Path, artifacts: list[str],
                      expected_json: list[str], base_dir: str | Path) -> tuple[list[dict], bool]:
    """Records size/sha256 and validates declared JSON evidence.

    Relative paths are resolved against the command's working directory. A
    missing artifact fails the stage; a malformed --expect-json also fails.
    """
    requested: list[tuple[str, bool]] = [(path, False) for path in artifacts]
    requested.extend((path, True) for path in expected_json)

    records: dict[str, dict] = {}
    for raw, must_json in requested:
        path = Path(raw)
        if not path.is_absolute():
            path = Path(base_dir) / path
        path = path.resolve()
        record = records.get(str(path))
        if record is None:
            record = {
                "path": str(path),
                "exists": path.is_file(),
                "sha256": None,
                "size": None,
                "json_valid": None,
                "json_error": None,
            }
            if record["exists"]:
                record["size"] = path.stat().st_size
                record["sha256"] = _sha256(path)
            records[str(path)] = record
        if not must_json:
            continue
        record["json_valid"] = False
        if not record["exists"]:
            record["json_error"] = "missing"
            continue
        try:
            with open(path, "r", encoding="utf-8") as handle:
                json.load(handle)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            record["json_error"] = f"{type(exc).__name__}: {exc}"
        else:
            record["json_valid"] = True

    result = list(records.values())
    target = Path(log_dir) / "artifacts.json"
    target.write_text(json.dumps({"artifacts": result}, indent=2) + "\n",
                      encoding="utf-8")
    valid = all(record["exists"] for record in result) and all(
        record["json_valid"] is not False for record in result)
    return result, valid


def cmd_probe(args: argparse.Namespace) -> int:
    backend = get_backend(args.platform)
    try:
        snapshot = backend.probe()
    except (RuntimeError, ValueError) as exc:
        _write_json(args.output, {"platform": args.platform, "error": str(exc)})
        print(f"probe failed: {exc}", file=sys.stderr)
        return EXIT_ENV
    _write_json(args.output, snapshot.as_dict())
    print(args.output)
    if snapshot.chip is None or snapshot.device_count <= 0:
        print("no MetaX device detected by mx-smi", file=sys.stderr)
        return EXIT_ENV
    return EXIT_OK


def cmd_run(args: argparse.Namespace) -> int:
    command = _command_from_remainder(args.command)
    backend = get_backend(args.platform)
    try:
        env = backend.prepare_env(os.environ)
    except RuntimeError as exc:
        print(f"environment error: {exc}", file=sys.stderr)
        return EXIT_ENV
    result = run_command(command, stage=args.stage, log_dir=args.log_dir, env=env,
                         timeout=args.timeout, cwd=args.cwd)
    evidence_ok = True
    artifacts_path = None
    if args.artifact or args.expect_json:
        try:
            _, evidence_ok = _record_artifacts(
                result.log_dir, args.artifact, args.expect_json,
                args.cwd or os.getcwd())
            artifacts_path = str(Path(result.log_dir) / "artifacts.json")
        except OSError as exc:
            print(f"artifact record failed: {exc}", file=sys.stderr)
            evidence_ok = False
    print(json.dumps({"stage": result.stage, "exit_code": result.exit_code,
                      "duration_s": result.duration_s, "log_dir": str(result.log_dir),
                      "artifacts": artifacts_path}))
    if result.exit_code != 0:
        return result.exit_code
    return EXIT_OK if evidence_ok else EXIT_EVIDENCE


def cmd_profile(args: argparse.Namespace) -> int:
    command = _command_from_remainder(args.command) if args.command else []
    backend = get_backend(args.platform)
    output_dir = Path(args.output_dir)
    spec = ProfileSpec(tool=args.tool, command=command, output_dir=output_dir,
                       cwd=args.cwd, timeout_s=args.timeout)
    try:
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
        }
        try:
            _write_json(output_dir / "profile.json", payload)
        except OSError:
            pass
        print(f"profile failed: {exc}", file=sys.stderr)
        return EXIT_ENV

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
    }
    _write_json(output_dir / "profile.json", payload)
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
        raw_dir = output_dir / "raw"
        if raw_dir.is_dir():
            raw_files = sorted(str(path.relative_to(output_dir))
                               for path in raw_dir.rglob("*") if path.is_file())
            handle.write(f"- raw files: {len(raw_files)}\n")
            for path in raw_files:
                handle.write(f"  - `{path}`\n")
    print(output_dir / "profile.json")

    if result.status == "completed":
        return EXIT_OK
    if result.status in ("manual_required", "unavailable"):
        return EXIT_ENV
    return EXIT_TOOL


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    subparsers = parser.add_subparsers(dest="action", required=True)

    probe = subparsers.add_parser("probe", help="identify devices, SDK and tools")
    probe.add_argument("--platform", default="metax", choices=["metax"])
    probe.add_argument("--output", required=True, help="environment.json path")
    probe.set_defaults(func=cmd_probe)

    run = subparsers.add_parser("run", help="execute a Task Contract stage command")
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
    run.add_argument("command", nargs=argparse.REMAINDER)
    run.set_defaults(func=cmd_run)

    profile = subparsers.add_parser("profile", help="collect profiling evidence")
    profile.add_argument("--platform", default="metax", choices=["metax"])
    profile.add_argument("--tool", required=True, choices=["mctracer", "mcprofiler"])
    profile.add_argument("--output-dir", required=True)
    profile.add_argument("--cwd", default=None)
    profile.add_argument("--timeout", type=float, default=60.0,
                         help="profiler timeout in seconds")
    profile.add_argument("command", nargs=argparse.REMAINDER)
    profile.set_defaults(func=cmd_profile)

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
