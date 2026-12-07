"""RSI harness CLI.

Campaign, freeze, selection, lineage, duel-pair, determinism, statistics and
evidence checks live here, outside the operator core. The operator CLI
(`scripts/kda.py`) keeps only single-task stages.

Usage:
    python3 -m rsi.kda_rsi <command> ...

The `run` and `check-benchmark` wrappers extend the operator commands with the
campaign context; every other command is RSI-only.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import sys
from pathlib import Path

from . import _core  # noqa: F401  (adds scripts/ to sys.path)

import build_determinism
import duel_evidence
import experiment_ledger
import kda
import provenance
import stage_runner
import task_package

from . import campaign
from . import campaign_evidence
from . import paired_stats
from kda import (
    KDA_ROOT,
    EXIT_ENV,
    EXIT_EVIDENCE,
    EXIT_OK,
    EXIT_TOOL,
    EXIT_USAGE,
)
from platforms import get_backend
from runtime_env import apply_device, command_from_remainder, window_floor, write_json

from . import run_campaign


def _nonnegative_int(value: str) -> int:
    number = int(value)
    if number < 0:
        raise argparse.ArgumentTypeError("must be non-negative")
    return number


def cmd_run_campaign(args: argparse.Namespace) -> int:
    return stage_runner.run_stage(args, hooks=run_campaign.CampaignHooks())


def cmd_check_benchmark_campaign(args: argparse.Namespace) -> int:
    try:
        contract = campaign.load(args.campaign)
    except campaign.CampaignError as exc:
        print(f"campaign failed: {exc}", file=sys.stderr)
        return EXIT_USAGE
    if args.task_package:
        try:
            task_contract = task_package.load(
                args.task_package, Path(args.benchmark).resolve().parent)
        except task_package.PackageError as exc:
            print(f"task package failed: {exc}", file=sys.stderr)
            return EXIT_USAGE
        if task_contract["package_id"] not in contract["packages"]:
            print(f"task package {task_contract['package_id']} is not in the "
                  f"campaign", file=sys.stderr)
            return EXIT_USAGE
    args.aa_estimator = contract["policy"]["aa_estimator"]
    return kda.cmd_check_benchmark(args)


def cmd_build_determinism(args: argparse.Namespace) -> int:
    command = command_from_remainder(args.command)
    if not command:
        print("build-determinism needs a build command after --",
              file=sys.stderr)
        return EXIT_USAGE
    if args.mode not in build_determinism.MODES:
        print(f"build-determinism mode must be one of "
              f"{', '.join(build_determinism.MODES)}", file=sys.stderr)
        return EXIT_USAGE
    retry = None
    if args.retry_max_attempts is not None:
        try:
            retry = build_determinism.retry_policy(args.retry_max_attempts)
        except build_determinism.DeterminismError as exc:
            print(f"build-determinism failed: {exc}", file=sys.stderr)
            return EXIT_USAGE
    backend = get_backend(args.platform)
    try:
        env = backend.prepare_env(os.environ)
    except RuntimeError as exc:
        print(f"environment error: {exc}", file=sys.stderr)
        return EXIT_ENV
    if args.device is not None:
        env = apply_device(env, args.device)
    workspace = Path(args.workspace or os.getcwd()).resolve()
    try:
        record = build_determinism.probe(
            command, workspace=workspace, manifest=args.manifest,
            build_dir=args.build_dir, artifacts=args.artifact,
            mode=args.mode, log_dir=args.log_dir, env=env,
            timeout=args.timeout, compiler=args.compiler, retry=retry,
            pairs=args.pairs, min_pairs=args.min_pairs)
    except (OSError, ValueError) as exc:
        print(f"build-determinism failed: {exc}", file=sys.stderr)
        return EXIT_USAGE
    output = build_determinism.write(args.output, record)
    print(json.dumps({
        "schema": record["schema"],
        "state": record["state"],
        "passed": record["passed"],
        "compiler": record["compiler"]["name"],
        "compiler_found": record["compiler"]["found"],
        "sampling": record["sampling"],
        "first_binary_sha256": (record["builds"][0]["binary_sha256"]
                                if record["builds"] else None),
        "second_binary_sha256": (record["builds"][1]["binary_sha256"]
                                 if len(record["builds"]) > 1 else None),
        "retry_policy": record["retry_policy"],
        "problems": record["problems"],
        "output": str(output),
    }, indent=2))
    return EXIT_OK if record["passed"] else EXIT_TOOL


def cmd_campaign_duel_check(args: argparse.Namespace) -> int:
    try:
        payload = json.loads(Path(args.duel).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        print(f"campaign duel check failed: {type(exc).__name__}: {exc}",
              file=sys.stderr)
        return EXIT_EVIDENCE
    try:
        workspace = (args.workspace if args.workspace
                     else Path(args.duel).resolve().parent)
        task_contract = task_package.load(args.task_package, workspace)
    except task_package.PackageError as exc:
        print(f"task package failed: {exc}", file=sys.stderr)
        return EXIT_USAGE
    try:
        campaign_contract = campaign.load(args.campaign, workspace)
    except campaign.CampaignError as exc:
        print(f"campaign failed: {exc}", file=sys.stderr)
        return EXIT_EVIDENCE
    problems = duel_evidence.check_duel(
        payload, task_contract, expected_device=args.device,
        require_same_binary=False)
    problems.extend(campaign.check_duel_pair(
        campaign_contract, task_contract["package_id"], payload))
    result = {"duel": args.duel, "passed": not problems,
              "task_package": task_contract["package_id"],
              "campaign_id": campaign_contract["campaign_id"],
              "expected_device": args.device,
              "same_binary_required": False,
              "summary": (payload.get("summary")
                          if isinstance(payload, dict) else None),
              "problems": problems}
    if args.output:
        write_json(args.output, result)
    print(json.dumps(result, indent=2))
    return EXIT_OK if not problems else EXIT_EVIDENCE


def cmd_campaign_check(args: argparse.Namespace) -> int:
    try:
        contract = campaign.load(args.campaign, args.workspace)
    except campaign.CampaignError as exc:
        print(f"campaign check failed: {exc}", file=sys.stderr)
        return EXIT_EVIDENCE
    problems: list[str] = []
    workload_names: list[str] = []
    selection = None
    if args.selection:
        try:
            selection = json.loads(Path(args.selection).read_text(
                encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            problems.append(f"selection unreadable: {exc}")
    if args.json:
        if not args.role:
            print("campaign-check --json requires --role", file=sys.stderr)
            return EXIT_USAGE
        try:
            payload = json.loads(Path(args.json).read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            print(f"campaign check failed: {exc}", file=sys.stderr)
            return EXIT_EVIDENCE
        entries = payload.get("workloads") if isinstance(payload, dict) else None
        if not isinstance(entries, list):
            problems.append("declared JSON has no workloads list")
        else:
            for entry in entries:
                name = entry.get("name") if isinstance(entry, dict) else None
                if isinstance(name, str) and name:
                    workload_names.append(name)
        problems.extend(campaign.check_stage(
            contract, args.role, workload_names, selection,
            package_id=args.package_id, strict=not args.allow_extras))
    elif args.role == "test" and selection is None:
        problems.append("test role requires --selection")
    result = {
        "campaign": args.campaign,
        "campaign_id": contract["campaign_id"],
        "manifest_sha256": contract["manifest_sha256"],
        "split_sha256": contract["split_sha256"],
        "role": args.role,
        "workloads": sorted(set(workload_names)),
        "passed": not problems,
        "problems": problems,
    }
    if args.output:
        write_json(args.output, result)
    print(json.dumps(result, indent=2))
    return EXIT_OK if not problems else EXIT_EVIDENCE


def cmd_campaign_preflight(args: argparse.Namespace) -> int:
    try:
        contract = campaign.load(args.campaign, args.workspace)
    except campaign.CampaignError as exc:
        print(f"campaign preflight failed: {exc}", file=sys.stderr)
        return EXIT_EVIDENCE
    try:
        spec = json.loads(Path(args.preflight).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        print(f"campaign preflight failed: {exc}", file=sys.stderr)
        return EXIT_EVIDENCE
    try:
        record = campaign.preflight(contract, spec, args.preflight)
    except campaign.CampaignError as exc:
        print(f"campaign preflight failed: {exc}", file=sys.stderr)
        return EXIT_EVIDENCE
    record["checked_at"] = datetime.datetime.now(
        datetime.timezone.utc).isoformat()
    if args.output:
        write_json(args.output, record)
    print(json.dumps({
        "campaign": args.campaign,
        "campaign_id": record["campaign_id"],
        "manifest_sha256": record["manifest_sha256"],
        "preflight": args.preflight,
        "passed": record["passed"],
        "problems": record["problems"],
    }, indent=2))
    return EXIT_OK if record["passed"] else EXIT_EVIDENCE


def cmd_campaign_freeze_check(args: argparse.Namespace) -> int:
    try:
        contract = campaign.load(args.campaign, args.workspace)
    except campaign.CampaignError as exc:
        print(f"campaign freeze check failed: {exc}", file=sys.stderr)
        return EXIT_EVIDENCE
    freeze_path = Path(args.freeze)
    try:
        freeze = json.loads(freeze_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        print(f"campaign freeze check failed: {exc}", file=sys.stderr)
        return EXIT_EVIDENCE
    problems = campaign.check_freeze(contract, freeze)
    checked_at = datetime.datetime.now(
        datetime.timezone.utc).isoformat()
    result = {
        "campaign": args.campaign,
        "campaign_id": contract["campaign_id"],
        "manifest_sha256": contract["manifest_sha256"],
        "freeze": args.freeze,
        "freeze_sha256": (hashlib.sha256(freeze_path.read_bytes()).hexdigest()
                          if freeze_path.is_file() else None),
        "checked_at": checked_at,
        "passed": not problems,
        "problems": problems,
    }
    if args.ledger is not None:
        if args.output is not None:
            print("campaign freeze check: --ledger cannot be combined with "
                  "--output; use --output-dir", file=sys.stderr)
            return EXIT_USAGE
        if not args.label or args.output_dir is None:
            print("campaign freeze check: --ledger requires --label and "
                  "--output-dir", file=sys.stderr)
            return EXIT_USAGE
        campaign_dir = Path(contract["manifest_path"]).resolve().parent
        output_dir = Path(args.output_dir).resolve()
        if not output_dir.is_relative_to(campaign_dir):
            print("campaign freeze check: --output-dir must be inside the "
                  "campaign directory", file=sys.stderr)
            return EXIT_USAGE
        try:
            _, entries = campaign_evidence.freeze_check_entries(args.ledger)
        except campaign_evidence.EvidenceError as exc:
            print(f"campaign freeze check failed: {exc}", file=sys.stderr)
            return EXIT_EVIDENCE
        seq = len(entries) + 1
        check_id = f"{args.label}.{seq:04d}"
        output = output_dir / f"{check_id}.json"
        result.update({"label": args.label, "seq": seq,
                       "check_id": check_id,
                       "output": str(output.relative_to(campaign_dir))})
        output_dir.mkdir(parents=True, exist_ok=True)
        write_json(output, result)
        entry = {
            "schema": "kda-freeze-check/1",
            "campaign_id": contract["campaign_id"],
            "manifest_sha256": contract["manifest_sha256"],
            "freeze_sha256": result["freeze_sha256"],
            "label": args.label,
            "check_id": check_id,
            "checked_at": checked_at,
            "passed": result["passed"],
            "output": str(output.relative_to(campaign_dir)),
            "output_sha256": hashlib.sha256(
                output.read_bytes()).hexdigest(),
            "kda_commit": contract.get("kda_commit"),
        }
        try:
            stored = campaign_evidence.append_freeze_check(
                args.ledger, entry)
        except OSError as exc:
            print(f"campaign freeze check ledger append failed: {exc}",
                  file=sys.stderr)
            return EXIT_EVIDENCE
        result.update({"ledger": str(Path(args.ledger).resolve()),
                       "ledger_seq": stored["seq"],
                       "ledger_previous_sha256": stored["previous_sha256"]})
    elif args.output:
        write_json(args.output, result)
    print(json.dumps(result, indent=2))
    return EXIT_OK if not problems else EXIT_EVIDENCE


def cmd_campaign_freeze(args: argparse.Namespace) -> int:
    try:
        contract = campaign.load(args.campaign, args.workspace)
    except campaign.CampaignError as exc:
        print(f"campaign freeze failed: {exc}", file=sys.stderr)
        return EXIT_EVIDENCE
    try:
        preflight = json.loads(Path(args.preflight).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        print(f"campaign freeze failed: {exc}", file=sys.stderr)
        return EXIT_EVIDENCE
    root = Path(args.kda_root).resolve() if args.kda_root else KDA_ROOT
    state = provenance.checkout_state(root)
    tool = provenance.tool_hashes(root)
    if state["errors"] or tool["errors"]:
        for problem in [*state["errors"], *tool["errors"]]:
            print(f"campaign freeze failed: {problem}", file=sys.stderr)
        return EXIT_EVIDENCE
    if state["dirty"] is not False:
        print("campaign freeze failed: the KDA checkout has modified tracked "
              "files; commit them before freezing", file=sys.stderr)
        return EXIT_ENV
    try:
        record = campaign.build_freeze(
            contract, args.preflight, preflight,
            kda_commit=state["commit"], wiki_commit=contract["wiki_commit"],
            tool_sha256=tool["sha256"], tool_files=tool["files"],
            dirty=state["dirty"])
    except campaign.CampaignError as exc:
        print(f"campaign freeze failed: {exc}", file=sys.stderr)
        return EXIT_EVIDENCE
    write_json(args.output, record)
    print(json.dumps({
        "campaign": args.campaign,
        "campaign_id": record["campaign_id"],
        "manifest_sha256": record["manifest_sha256"],
        "freeze": args.output,
        "freeze_sha256": hashlib.sha256(
            Path(args.output).read_bytes()).hexdigest(),
        "kda_commit": record["kda_commit"],
        "tool_sha256": record["tool_sha256"],
        "frozen_at": record["frozen_at"],
    }, indent=2))
    return EXIT_OK


def cmd_campaign_evidence(args: argparse.Namespace) -> int:
    try:
        contract = campaign.load(args.campaign, args.workspace)
    except campaign.CampaignError as exc:
        print(f"campaign evidence failed: {exc}", file=sys.stderr)
        return EXIT_EVIDENCE
    directory = Path(contract["manifest_path"]).resolve().parent
    collection = None
    if args.collect:
        try:
            collection = campaign_evidence.collect(directory)
        except campaign_evidence.EvidenceError as exc:
            print(f"campaign evidence failed: {exc}", file=sys.stderr)
            return EXIT_EVIDENCE
    tool = provenance.tool_hashes(KDA_ROOT)
    record = campaign_evidence.check(
        contract, directory, tool_sha256=tool["sha256"],
        tool_files=tool["files"])
    record["checked_at"] = datetime.datetime.now(
        datetime.timezone.utc).isoformat()
    record["collection"] = collection
    if args.output:
        write_json(args.output, record)
    print(json.dumps({
        "campaign": args.campaign,
        "campaign_id": record["campaign_id"],
        "campaign_dir": record["campaign_dir"],
        "passed": record["passed"],
        "problems": record["problems"],
    }, indent=2))
    return EXIT_OK if record["passed"] else EXIT_EVIDENCE


def cmd_campaign_lineage(args: argparse.Namespace) -> int:
    try:
        contract = campaign.load(args.campaign, args.workspace)
    except campaign.CampaignError as exc:
        print(f"campaign lineage failed: {exc}", file=sys.stderr)
        return EXIT_EVIDENCE
    try:
        spec = json.loads(Path(args.evidence).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        print(f"campaign lineage failed: {exc}", file=sys.stderr)
        return EXIT_EVIDENCE
    try:
        record = campaign.check_lineage_evidence(
            contract, spec, args.evidence)
    except campaign.CampaignError as exc:
        print(f"campaign lineage failed: {exc}", file=sys.stderr)
        return EXIT_EVIDENCE
    record["checked_at"] = datetime.datetime.now(
        datetime.timezone.utc).isoformat()
    if args.output:
        write_json(args.output, record)
    print(json.dumps({
        "campaign": args.campaign,
        "campaign_id": record["campaign_id"],
        "manifest_sha256": record["manifest_sha256"],
        "lineage_sha256": record["lineage_sha256"],
        "evidence": args.evidence,
        "passed": record["passed"],
        "problems": record["problems"],
    }, indent=2))
    return EXIT_OK if record["passed"] else EXIT_EVIDENCE


def cmd_campaign_log(args: argparse.Namespace) -> int:
    try:
        record = json.loads(Path(args.record).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        print(f"campaign log failed: {exc}", file=sys.stderr)
        return EXIT_EVIDENCE
    if args.campaign:
        try:
            contract = campaign.load(args.campaign)
        except campaign.CampaignError as exc:
            print(f"campaign log failed: {exc}", file=sys.stderr)
            return EXIT_EVIDENCE
        if args.kind in ("decision", "experience"):
            if record.get("campaign_id") != contract["campaign_id"]:
                print("campaign log failed: campaign_id does not match",
                      file=sys.stderr)
                return EXIT_EVIDENCE
    try:
        if args.kind == "issue":
            path = campaign.append_issue(args.ledger, record)
        elif args.kind == "decision":
            path = campaign.append_decision(args.ledger, record)
        else:
            path = campaign.append_experience(args.ledger, record)
    except campaign.CampaignError as exc:
        print(f"campaign log failed: {exc}", file=sys.stderr)
        return EXIT_EVIDENCE
    print(json.dumps({"kind": args.kind, "ledger": str(path),
                      "record": record}, indent=2))
    return EXIT_OK


def cmd_paired_stats(args: argparse.Namespace) -> int:
    families = list(args.family or [])
    if len(families) == 1:
        families *= len(args.benchmark)
    elif not families:
        families = ["pooled"] * len(args.benchmark)
    if len(families) != len(args.benchmark):
        print("--family must be repeated once per --benchmark or once total",
              file=sys.stderr)
        return EXIT_USAGE
    rows = []
    for benchmark_path, family in zip(args.benchmark, families):
        try:
            payload = json.loads(Path(benchmark_path).read_text(
                encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            print(f"paired stats failed: {exc}", file=sys.stderr)
            return EXIT_EVIDENCE
        workloads = payload.get("workloads") if isinstance(payload, dict) else None
        if not isinstance(workloads, list):
            print(f"paired stats failed: {benchmark_path} has no workloads",
                  file=sys.stderr)
            return EXIT_EVIDENCE
        for workload in workloads:
            if not isinstance(workload, dict):
                continue
            baseline = workload.get("baseline_median_ms")
            candidate = workload.get("median_ms",
                                     workload.get("candidate_median_ms"))
            aa = workload.get("aa_measured_pct")
            if baseline is None or candidate is None or aa is None:
                continue
            rows.append({
                "name": workload.get("name"),
                "family": family,
                "baseline_median_ms": baseline,
                "candidate_median_ms": candidate,
                "aa_measured_pct": aa,
            })
    try:
        result = paired_stats.paired_log_speedup_ci(
            rows, mde_pct=args.mde_pct)
    except paired_stats.PairedStatsError as exc:
        print(f"paired stats failed: {exc}", file=sys.stderr)
        return EXIT_EVIDENCE
    if args.output:
        write_json(args.output, result)
    print(json.dumps(result, indent=2))
    return EXIT_OK


def cmd_check_experiments(args: argparse.Namespace) -> int:
    diagnosis = None
    if args.diagnosis:
        try:
            diagnosis = json.loads(
                Path(args.diagnosis).read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            print(f"diagnosis unreadable: {exc}", file=sys.stderr)
            return EXIT_EVIDENCE
        if not isinstance(diagnosis, dict):
            print("diagnosis failed: expected an object", file=sys.stderr)
            return EXIT_EVIDENCE
    try:
        records, problems = experiment_ledger.load(
            args.experiments, args.base_dir, diagnosis)
    except experiment_ledger.ExperimentError as exc:
        print(f"experiment check failed: {exc}", file=sys.stderr)
        return EXIT_EVIDENCE
    result = {
        "schema": "kda.experiment_ledger_check/1",
        "experiments": str(Path(args.experiments).resolve()),
        "diagnosis": (str(Path(args.diagnosis).resolve())
                      if args.diagnosis else None),
        "outcomes": experiment_ledger.outcomes(records),
        "check": (str(Path(args.output).resolve()) if args.output else None),
        "passed": not problems,
        "problems": problems,
    }
    if args.output:
        write_json(args.output, result)
    print(json.dumps(result, indent=2))
    return EXIT_OK if not problems else EXIT_EVIDENCE


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    subparsers = parser.add_subparsers(dest="action", required=True)

    run = subparsers.add_parser("run", help="execute a campaign stage command")
    kda.add_run_arguments(run)
    run.add_argument("--check-campaign-duel", action="store_true",
                     help="validate a declared duel.json against the frozen "
                          "campaign duel pair (requires --stage duel, "
                          "--campaign and --campaign-role validation)")
    run.add_argument("--tokens", type=_nonnegative_int, default=None,
                     help="measured agent token count for this stage; recorded "
                          "in the campaign experience ledger")
    run.add_argument("--campaign", default=None, metavar="FILE",
                     help="frozen campaign manifest outside the workspace")
    run.add_argument("--campaign-role", default=None,
                     choices=["probe", "validation", "test"],
                     help="role of this stage in the campaign split")
    run.add_argument("--selection", default=None, metavar="JSON",
                     help="selection decision required by a test-role stage")
    run.add_argument("--experience", default=None, metavar="JSON",
                     help="experience record appended to the campaign ledger")
    run.add_argument("--campaign-ledger", default=None, metavar="PATH",
                     help="append-only experience ledger outside the workspace")
    run.set_defaults(func=cmd_run_campaign)

    check = subparsers.add_parser(
        "check-benchmark",
        help="validate a benchmark evidence JSON against a campaign")
    check.add_argument("--benchmark", required=True)
    check.add_argument("--window-floor-ms", type=window_floor, default=None,
                       help="frozen task window floor (default: schema 0.2 ms)")
    check.add_argument("--device", type=int, default=None)
    check.add_argument("--task-package", default=None, metavar="DIR")
    check.add_argument("--campaign", required=True, metavar="FILE",
                       help="frozen campaign manifest; uses its pre-registered "
                            "A/A estimator")
    check.set_defaults(func=cmd_check_benchmark_campaign)

    determinism = subparsers.add_parser(
        "build-determinism",
        help="probe a declared source+build command twice and classify the "
             "toolchain")
    determinism.add_argument("--platform", default="metax", choices=["metax"])
    determinism.add_argument("--device", type=int, default=None,
                             help="pin the visibility filter for the probe")
    determinism.add_argument("--workspace", default=None,
                             help="build workspace (default: cwd)")
    determinism.add_argument("--manifest", required=True,
                             help="build manifest the command must produce")
    determinism.add_argument("--build-dir", required=True,
                             help="build directory cleaned between builds")
    determinism.add_argument("--artifact", action="append", default=[],
                             metavar="PATH",
                             help="produced artifact to observe (repeatable)")
    determinism.add_argument("--mode", default="clean", choices=["clean", "idle"],
                             help="clean the build directory or rerun in place")
    determinism.add_argument("--compiler", default="cucc",
                             help="compiler driver to identify")
    determinism.add_argument("--retry-max-attempts", type=_nonnegative_int,
                             default=None,
                             help="declare the retry policy for a "
                                  "nondeterministic toolchain")
    determinism.add_argument("--pairs", type=int,
                             default=build_determinism.DEFAULT_PAIRS,
                             help="build pairs to sample (default 4)")
    determinism.add_argument("--min-pairs", type=int,
                             default=build_determinism.MIN_PAIRS,
                             help="equal pairs required for a deterministic "
                                  "claim (default 4)")
    determinism.add_argument("--timeout", type=float, default=None)
    determinism.add_argument("--log-dir", default=None,
                             help="raw build logs and the restored snapshot")
    determinism.add_argument("--output", required=True)
    determinism.add_argument("command", nargs=argparse.REMAINDER)
    determinism.set_defaults(func=cmd_build_determinism)

    campaign_duel = subparsers.add_parser(
        "campaign-duel-check",
        help="validate a duel document against a frozen campaign pair")
    campaign_duel.add_argument("--duel", required=True)
    campaign_duel.add_argument("--campaign", required=True)
    campaign_duel.add_argument("--task-package", required=True, metavar="DIR")
    campaign_duel.add_argument("--workspace", default=None, metavar="DIR",
                               help="task workspace; defaults to the duel's "
                                    "parent directory")
    campaign_duel.add_argument("--device", type=int, default=None,
                               help="require device.visibility to name this "
                                    "device; does not execute anything")
    campaign_duel.add_argument("--output", default=None)
    campaign_duel.set_defaults(func=cmd_campaign_duel_check)

    campaign_preflight = subparsers.add_parser(
        "campaign-preflight",
        help="check development pretest artifacts before a campaign freeze")
    campaign_preflight.add_argument("--campaign", required=True)
    campaign_preflight.add_argument("--preflight", required=True,
                                    metavar="SPEC.json")
    campaign_preflight.add_argument("--workspace", default=None)
    campaign_preflight.add_argument("--output", default=None)
    campaign_preflight.set_defaults(func=cmd_campaign_preflight)

    campaign_freeze_check = subparsers.add_parser(
        "campaign-freeze-check",
        help="validate a campaign manifest against its freeze record")
    campaign_freeze_check.add_argument("--campaign", required=True)
    campaign_freeze_check.add_argument("--freeze", required=True)
    campaign_freeze_check.add_argument("--workspace", default=None)
    campaign_freeze_check.add_argument("--output", default=None)
    campaign_freeze_check.add_argument(
        "--ledger", default=None,
        help="append one entry to this append-only freeze-check ledger")
    campaign_freeze_check.add_argument(
        "--label", default=None,
        help="stage label with --ledger (repeats are allowed per attempt)")
    campaign_freeze_check.add_argument(
        "--output-dir", default=None,
        help="per-attempt record directory with --ledger")
    campaign_freeze_check.set_defaults(func=cmd_campaign_freeze_check)

    campaign_freeze = subparsers.add_parser(
        "campaign-freeze",
        help="write the freeze record for a final manifest and checked "
             "preflight; requires a clean checkout")
    campaign_freeze.add_argument("--campaign", required=True)
    campaign_freeze.add_argument("--preflight", required=True, metavar="JSON")
    campaign_freeze.add_argument("--output", required=True)
    campaign_freeze.add_argument("--workspace", default=None)
    campaign_freeze.add_argument(
        "--kda-root", default=None,
        help="KDA checkout to freeze (default: this checkout)")
    campaign_freeze.set_defaults(func=cmd_campaign_freeze)

    campaign_evidence_parser = subparsers.add_parser(
        "campaign-evidence", aliases=["check-evidence"],
        help="collect the stage log and check the live campaign records")
    campaign_evidence_parser.add_argument("--campaign", required=True)
    campaign_evidence_parser.add_argument("--workspace", default=None)
    campaign_evidence_parser.add_argument(
        "--collect", action="store_true",
        help="write stage-log.jsonl from the live ledgers before checking")
    campaign_evidence_parser.add_argument("--output", default=None)
    campaign_evidence_parser.set_defaults(func=cmd_campaign_evidence)

    campaign_lineage = subparsers.add_parser(
        "campaign-lineage",
        help="check declared candidate lineage against formal build manifests")
    campaign_lineage.add_argument("--campaign", required=True)
    campaign_lineage.add_argument("--evidence", required=True,
                                  help="lineage evidence spec (JSON)")
    campaign_lineage.add_argument("--workspace", default=None)
    campaign_lineage.add_argument("--output", default=None)
    campaign_lineage.set_defaults(func=cmd_campaign_lineage)

    campaign_check = subparsers.add_parser(
        "campaign-check", help="validate a campaign manifest and split role")
    campaign_check.add_argument("--campaign", required=True)
    campaign_check.add_argument("--workspace", default=None)
    campaign_check.add_argument("--role", default=None,
                                choices=["probe", "validation", "test"])
    campaign_check.add_argument("--json", default=None,
                                help="benchmark/correctness JSON to bind to "
                                     "the role")
    campaign_check.add_argument("--package-id", default=None,
                                help="disambiguate a package workload name")
    campaign_check.add_argument("--allow-extras", action="store_true",
                                help="allow same-family correctness extras "
                                     "in a test role")
    campaign_check.add_argument("--selection", default=None,
                                help="selection decision record for a test role")
    campaign_check.add_argument("--output", default=None)
    campaign_check.set_defaults(func=cmd_campaign_check)

    campaign_log = subparsers.add_parser(
        "campaign-log", help="append an issue/decision/experience record")
    campaign_log.add_argument("--kind", required=True,
                              choices=["issue", "decision", "experience"])
    campaign_log.add_argument("--ledger", required=True)
    campaign_log.add_argument("--record", required=True)
    campaign_log.add_argument("--campaign", default=None)
    campaign_log.set_defaults(func=cmd_campaign_log)

    paired = subparsers.add_parser(
        "paired-stats", help="A/A-adjusted paired log-speedup CI")
    paired.add_argument("--benchmark", action="append", default=[],
                        required=True)
    paired.add_argument("--family", action="append", default=[],
                        help="family label; repeat once per benchmark or once")
    paired.add_argument("--mde-pct", type=float, default=None)
    paired.add_argument("--output", default=None)
    paired.set_defaults(func=cmd_paired_stats)

    check_experiments = subparsers.add_parser(
        "check-experiments",
        help="validate a diagnosis experiment ledger and its evidence")
    check_experiments.add_argument("--experiments", required=True,
                                   help="JSONL experiment ledger")
    check_experiments.add_argument("--diagnosis", default=None,
                                   help="diagnosis JSON to bind the ledger to")
    check_experiments.add_argument("--base-dir", default=None,
                                   help="base for relative evidence paths "
                                        "(default: the ledger directory)")
    check_experiments.add_argument("--output", default=None)
    check_experiments.set_defaults(func=cmd_check_experiments)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.action == "run" and not args.command:
        parser.print_usage(sys.stderr)
        return EXIT_USAGE
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
