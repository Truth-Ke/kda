"""Campaign integration for the operator run service.

The operator core (`scripts/kda.py`) exposes an optional hooks interface
(`scripts/run_hooks.py`). This module implements it with campaign semantics:
manifest/freeze/selection checks, campaign duel pairs, and the experience
ledger. All of this knowledge stays in the RSI harness; the core never imports
it.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

from . import _core  # noqa: F401  (adds scripts/ to sys.path)

import duel_evidence
import run_hooks

from . import campaign


def _resolve(base_dir: Path, raw: str) -> Path:
    path = Path(raw)
    if not path.is_absolute():
        path = base_dir / path
    return path.resolve()


class CampaignHooks(run_hooks.RunHooks):
    """Implements the campaign half of `kda.py run` for the RSI CLI."""

    def __init__(self) -> None:
        self.contract = None
        self.selection_record = None
        self.selection_path = None
        self.experience_record = None
        self.ledger_path = None

    def prepare(self, args, base_dir: Path) -> None:
        if args.check_campaign_duel:
            if args.stage != "duel":
                raise run_hooks.HookError(
                    "--check-campaign-duel requires --stage duel")
            if not args.task_package:
                raise run_hooks.HookError(
                    "--check-campaign-duel requires --task-package")
            if not any(Path(p).name == "duel.json" for p in args.expect_json):
                raise run_hooks.HookError(
                    "--check-campaign-duel requires --expect-json "
                    ".../duel.json")
            if not args.campaign:
                raise run_hooks.HookError(
                    "--check-campaign-duel requires --campaign")
            if args.campaign_role != "validation":
                raise run_hooks.HookError(
                    "--check-campaign-duel requires --campaign-role "
                    "validation")
        if args.check_duel and args.check_campaign_duel:
            raise run_hooks.HookError(
                "--check-duel and --check-campaign-duel are exclusive")
        if not args.campaign:
            if (args.campaign_role or args.selection or args.experience
                    or args.campaign_ledger):
                raise run_hooks.HookError(
                    "--campaign-role/--selection/--experience/"
                    "--campaign-ledger require --campaign")
            if args.tokens is not None:
                raise run_hooks.HookError("--tokens requires --campaign")
            return
        if not args.campaign_role:
            raise run_hooks.HookError("--campaign requires --campaign-role")
        if not args.task_package:
            raise run_hooks.HookError("--campaign requires --task-package")
        campaign_path = _resolve(base_dir, args.campaign)
        if campaign_path.is_relative_to(base_dir):
            raise run_hooks.HookError(
                "--campaign must be outside the task workspace")
        try:
            self.contract = campaign.load(campaign_path, base_dir)
        except campaign.CampaignError as exc:
            raise run_hooks.HookError(f"campaign failed: {exc}") from exc
        if args.campaign_role == "test" and not args.selection:
            raise run_hooks.HookError(
                "--campaign-role test requires --selection")
        if args.selection:
            self.selection_path = _resolve(base_dir, args.selection)
            try:
                self.selection_record = json.loads(
                    self.selection_path.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise run_hooks.HookError(
                    f"selection record failed: {exc}", 5) from exc
            if not isinstance(self.selection_record, dict):
                raise run_hooks.HookError(
                    "selection record failed: expected an object", 5)
        if args.experience:
            experience_path = _resolve(base_dir, args.experience)
            try:
                self.experience_record = json.loads(
                    experience_path.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise run_hooks.HookError(
                    f"experience record failed: {exc}", 5) from exc
            if not isinstance(self.experience_record, dict):
                raise run_hooks.HookError(
                    "experience record failed: expected an object", 5)
        if args.campaign_ledger:
            ledger = _resolve(base_dir, args.campaign_ledger)
            if ledger.is_relative_to(base_dir):
                raise run_hooks.HookError(
                    "--campaign-ledger must be outside the task workspace")
            self.ledger_path = ledger

    def validate_task_contract(self, task_contract) -> list[str]:
        if self.contract is None:
            return []
        package_id = task_contract["package_id"]
        if package_id not in self.contract["packages"]:
            return [f"task package {package_id} is not in the campaign "
                    f"evaluator_packages"]
        return []

    def aa_estimator(self) -> str | None:
        if self.contract is None:
            return None
        return self.contract["policy"]["aa_estimator"]

    def inspect(self, result, args, task_contract, attempt, ledger_entry):
        if self.contract is None:
            return {"ok": True, "ledger": {}, "summary": {}}
        ledger: dict = {}
        summary: dict = {}
        ok = True

        if args.check_campaign_duel:
            duel_ok, duel_check = self._campaign_duel_check(
                args, task_contract, result.log_dir)
            ok = ok and duel_ok
            ledger["campaign_duel_check"] = duel_check
            summary["campaign_duel_check"] = {
                "passed": duel_check["passed"],
                "duel": duel_check["duel"],
                "decision": (duel_check["summary"] or {}).get("decision"),
                "same_binary_required": False,
            }

        campaign_ok, campaign_check = self._campaign_stage_check(
            args, task_contract, result.log_dir)
        ok = ok and campaign_ok
        ledger["campaign_check"] = campaign_check
        summary["campaign_check"] = {
            "campaign_id": campaign_check["campaign_id"],
            "role": campaign_check["role"],
            "passed": campaign_check["passed"],
            "workloads": campaign_check["workloads"],
        }

        ledger["campaign"] = {
            "campaign_id": self.contract["campaign_id"],
            "manifest_sha256": self.contract["manifest_sha256"],
            "split_sha256": self.contract["split_sha256"],
            "role": args.campaign_role,
            "kda_commit": self.contract["kda_commit"],
            "wiki_commit": self.contract["wiki_commit"],
            "selection": (
                str(self.selection_path) if self.selection_path else None),
            "selection_sha256": (
                hashlib.sha256(self.selection_path.read_bytes()).hexdigest()
                if self.selection_path else None),
            "package_id": (task_contract["package_id"]
                           if task_contract is not None else None),
        }

        if (self.experience_record is not None or self.ledger_path is not None
                or args.tokens is not None):
            experience = dict(self.experience_record or {})
            experience["campaign_id"] = self.contract["campaign_id"]
            experience["run_id"] = ledger_entry["run_id"]
            experience["stage"] = result.stage
            experience.setdefault("wiki_query", [])
            experience.setdefault("pages_hit", [])
            experience.setdefault("used", [])
            experience.setdefault("miss", [])
            experience.setdefault("wrong", [])
            experience.setdefault("target_kernel_executed", None)
            experience.setdefault("wall_s", result.duration_s)
            experience.setdefault("tokens", "not_instrumented")
            if args.tokens is not None:
                experience["tokens"] = args.tokens
                experience["token_source"] = "rsi.kda_rsi run --tokens"
            experience.setdefault("manual_patch", False)
            experience.setdefault("retries", max(attempt.number - 1, 0))
            experience.setdefault(
                "evidence_gaps",
                [] if ledger_entry.get("artifacts_ok", True) and campaign_ok
                else ["stage evidence or campaign check failed"])
            ledger["experience"] = experience
            if args.tokens is not None:
                ledger["tokens"] = args.tokens
                summary["tokens"] = args.tokens
        return {"ok": ok, "ledger": ledger, "summary": summary}

    def finalize(self, ledger_entry) -> bool:
        experience = ledger_entry.get("experience")
        if self.ledger_path is None or experience is None:
            return True
        try:
            campaign.append_experience(self.ledger_path, experience)
        except campaign.CampaignError as exc:
            print(f"campaign experience failed: {exc}", file=sys.stderr)
            return False
        return True

    def _campaign_duel_check(self, args, task_contract, log_dir):
        duel_json = [p for p in args.expect_json
                     if Path(p).name == "duel.json"]
        try:
            duel_path = Path(duel_json[0])
            if not duel_path.is_absolute():
                duel_path = Path(args.cwd or ".") / duel_path
            duel_path = duel_path.resolve()
            payload = json.loads(duel_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            print(f"campaign duel check failed: {type(exc).__name__}: {exc}",
                  file=sys.stderr)
            return False, {
                "passed": False, "duel": None, "summary": None,
                "problems": [str(exc)]}
        problems = duel_evidence.check_duel(
            payload, task_contract, expected_device=args.device,
            require_same_binary=False)
        problems.extend(campaign.check_duel_pair(
            self.contract, task_contract["package_id"], payload))
        passed = not problems
        for problem in problems:
            print(f"campaign duel check: {problem}", file=sys.stderr)
        record = {
            "duel": str(duel_path),
            "passed": passed,
            "problems": problems,
            "task_package": task_contract["package_id"],
            "package_id": task_contract["package_id"],
            "expected_device": args.device,
            "same_binary_required": False,
            "summary": (payload.get("summary")
                        if isinstance(payload, dict) else None),
        }
        (Path(log_dir) / "campaign_duel_check.json").write_text(
            json.dumps(record, indent=2) + "\n", encoding="utf-8")
        return passed, {
            "passed": passed,
            "problems": problems,
            "duel": str(duel_path),
            "summary": record["summary"],
            "same_binary_required": False,
        }

    def _campaign_stage_check(self, args, task_contract, log_dir):
        workload_names: list[str] = []
        for raw in args.expect_json:
            if Path(raw).name not in ("benchmark.json", "correctness.json"):
                continue
            json_path = Path(raw)
            if not json_path.is_absolute():
                json_path = Path(args.cwd or ".") / json_path
            try:
                payload = json.loads(json_path.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                continue
            entries = (payload.get("workloads")
                       if isinstance(payload, dict) else None)
            if isinstance(entries, list):
                for entry in entries:
                    name = entry.get("name") if isinstance(entry, dict) else None
                    if isinstance(name, str) and name:
                        workload_names.append(name)
        if (args.campaign_role == "test"
                and args.stage in ("validate", "benchmark")
                and not workload_names):
            problems = ["test role requires a benchmark/correctness workload "
                        "document"]
        elif workload_names:
            problems = campaign.check_stage(
                self.contract, args.campaign_role, workload_names,
                self.selection_record,
                package_id=(task_contract["package_id"]
                            if task_contract is not None else None),
                strict=(args.stage == "benchmark"))
        else:
            problems = []
        passed = not problems
        for problem in problems:
            print(f"campaign check: {problem}", file=sys.stderr)
        record = {
            "campaign_id": self.contract["campaign_id"],
            "manifest_sha256": self.contract["manifest_sha256"],
            "split_sha256": self.contract["split_sha256"],
            "role": args.campaign_role,
            "workloads": sorted(set(workload_names)),
            "passed": passed,
            "aa_estimator": self.contract["policy"]["aa_estimator"],
            "variance_pilot": self.contract.get("variance_pilot"),
            "problems": problems,
            "selection": (str(self.selection_path)
                          if self.selection_path else None),
        }
        (Path(log_dir) / "campaign_check.json").write_text(
            json.dumps(record, indent=2) + "\n", encoding="utf-8")
        return passed, record