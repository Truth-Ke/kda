"""Tests for the formal incumbent-duel evidence schema and CLI."""

from __future__ import annotations

import copy
import hashlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from statistics import median
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import duel_evidence  # noqa: E402
import kda  # noqa: E402
import stage_runner  # noqa: E402
import task_package  # noqa: E402


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def promotion() -> dict:
    return {
        "lambda": 1.0,
        "tie_pct": 0.5,
        "broken_fraction_max": 0.34,
        "min_official_workloads": 3,
        "guard_weights": {
            "main": 1.0, "guard": 0.5, "guard2": 0.5, "held": 0.0},
    }


def write_package(root: Path) -> dict:
    package = root / "package"
    workspace = root / "work"
    (package / "eval").mkdir(parents=True)
    workspace.mkdir()
    task = package / "task.yaml"
    task.write_text(
        "kernel:\n"
        "  workloads:\n"
        "    - name: main\n"
        "    - name: guard\n"
        "    - name: guard2\n"
        "benchmark:\n"
        "  ab_frozen:\n"
        "    aa_thresholds_pct: {main: 3.0, guard: 3.0, guard2: 3.0}\n"
        "    abba_groups: 8\n"
        "    burst_target_ms: 2.5\n"
        "    window_floor_ms: 2.0\n"
        "promotion:\n"
        "  lambda: 1.0\n"
        "  tie_pct: 0.5\n"
        "  broken_fraction_max: 0.34\n"
        "  min_official_workloads: 3\n"
        "  guard_weights: {main: 1.0, guard: 0.5, guard2: 0.5, held: 0.0}\n",
        encoding="utf-8")
    evaluator = package / "eval" / "reference.py"
    evaluator.write_text("pass\n", encoding="utf-8")
    held = package / "held_out.json"
    held.write_text(
        json.dumps({"workloads": [
            {"name": "held", "aa_threshold_pct": 3.0}]}),
        encoding="utf-8")
    manifest = {
        "package_id": "pkg-duel",
        "task_yaml": "task.yaml",
        "task_yaml_sha256": sha(task),
        "evaluator_files": {"eval/reference.py": sha(evaluator)},
        "held_out": "held_out.json",
        "held_out_sha256": sha(held),
        "allowlist": ["src/", "scripts/build.sh", "runs/", "docs/",
                      "STATUS.md", "KDA_ISSUES.md"],
    }
    (package / "package.json").write_text(json.dumps(manifest), encoding="utf-8")
    (workspace / "task.yaml").write_text("read-only\n", encoding="utf-8")
    (workspace / "scripts").mkdir()
    (workspace / "scripts" / "build.sh").write_text("old\n", encoding="utf-8")
    return {"package": package, "workspace": workspace, "manifest": manifest}


def write_v27_package(root: Path) -> dict:
    package = root / "package"
    workspace = root / "work"
    (package / "eval").mkdir(parents=True)
    workspace.mkdir()
    task = package / "task.yaml"
    task.write_text(
        "kernel:\n"
        "  workloads:\n"
        "    - name: main\n"
        "    - name: guard\n"
        "    - name: guard2\n"
        "benchmark:\n"
        "  ab_frozen:\n"
        "    aa_thresholds_pct: {main: 3.0, guard: 3.0, guard2: 3.0}\n"
        "    abba_groups: 8\n"
        "    burst_target_ms: 2.5\n"
        "    window_floor_ms: 2.0\n"
        "promotion:\n"
        "  rule: per_shape_floor/1\n"
        "  regression_floor_pct: -0.5\n"
        "  win_floor_pct: 0.5\n"
        "  aa_validity_pct: 1.0\n",
        encoding="utf-8")
    evaluator = package / "eval" / "reference.py"
    evaluator.write_text("pass\n", encoding="utf-8")
    held = package / "held_out.json"
    held.write_text(
        json.dumps({"workloads": [
            {"name": "held", "aa_threshold_pct": 3.0}]}),
        encoding="utf-8")
    manifest = {
        "package_id": "pkg-duel-v27",
        "task_yaml": "task.yaml",
        "task_yaml_sha256": sha(task),
        "evaluator_files": {"eval/reference.py": sha(evaluator)},
        "held_out": "held_out.json",
        "held_out_sha256": sha(held),
        "allowlist": ["src/", "scripts/build.sh", "runs/", "docs/",
                      "STATUS.md", "KDA_ISSUES.md"],
    }
    (package / "package.json").write_text(json.dumps(manifest), encoding="utf-8")
    (workspace / "task.yaml").write_text("read-only\n", encoding="utf-8")
    (workspace / "scripts").mkdir()
    (workspace / "scripts" / "build.sh").write_text("old\n", encoding="utf-8")
    return {"package": package, "workspace": workspace, "manifest": manifest}


def contract_for(package: Path, workspace: Path) -> dict:
    return task_package.load(package, workspace)


def workload(name: str, incumbent: float, candidate: float, deltas: list[float],
             weight: float, official: bool) -> dict:
    delta = (incumbent - candidate) / incumbent * 100.0
    paired = median(deltas)
    if paired > 0.5:
        winner = "candidate"
    elif paired < -0.5:
        winner = "incumbent"
    else:
        winner = "tie"
    return {
        "name": name,
        "incumbent_median_ms": incumbent,
        "candidate_median_ms": candidate,
        "delta_pct": delta,
        "group_delta_pct": deltas,
        "paired_delta_pct": paired,
        "winner": winner,
        "aa_measured_pct": 0.5,
        "aa_method": "arm-median-half-split",
        "guard_weight": weight,
        "official": official,
    }


def document(contract: dict, *, same_process: bool = True,
             decision: str = "candidate") -> dict:
    workloads = [
        workload("main", 10.0, 9.5, [5.0] * 8, 1.0, True),
        workload("guard", 10.0, 9.8, [2.0] * 8, 0.5, True),
        workload("guard2", 10.0, 10.2, [-2.0] * 8, 0.5, True),
        workload("held", 10.0, 9.9, [1.0] * 8, 0.0, False),
    ]
    return {
        "run_id": "run_004",
        "unit": "ms",
        "same_process": same_process,
        "same_binary": True,
        "candidate_id": "candidate_001",
        "incumbent_id": "baseline",
        "task_package": {
            "package_id": contract["package_id"],
            "task_yaml_sha256": contract["task_yaml_sha256"],
        },
        "duel_binary_sha256": "b" * 64,
        "duel_source_sha256": "c" * 64,
        "arms": {
            "candidate": {
                "id": "candidate_001",
                "source_sha256": "d" * 64,
                "binary_sha256": "1" * 64,
            },
            "incumbent": {
                "id": "baseline",
                "source_sha256": "e" * 64,
                "binary_sha256": "0" * 64,
            },
        },
        "device": {
            "visibility": "CUDA_VISIBLE_DEVICES=2",
            "pci_bus_id": "0000:0a:00.0",
        },
        "clock_before_mhz": 1125.0,
        "clock_after_mhz": 1125.0,
        "policy": copy.deepcopy(contract["promotion"]),
        "workloads": workloads,
        "summary": {
            "wins": 2,
            "regressions": 1,
            "broken_fraction": 1.0 / 3.0,
            "weighted_delta_pct": 2.5,
            "decision": decision,
        },
    }


class DuelEvidenceTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        paths = write_package(self.root)
        self.package = paths["package"]
        self.workspace = paths["workspace"]
        self.contract = contract_for(self.package, self.workspace)

    def tearDown(self):
        self.temp.cleanup()

    def test_valid_document(self):
        self.assertEqual(
            duel_evidence.check_duel(document(self.contract), self.contract,
                                     expected_device=2), [])

    def test_same_process_false_is_rejected(self):
        problems = duel_evidence.check_duel(
            document(self.contract, same_process=False), self.contract)
        self.assertTrue(any("same_process" in p for p in problems))

    def test_invalid_document_is_rejected(self):
        doc = document(self.contract)
        doc["valid"] = False
        problems = duel_evidence.check_duel(doc, self.contract)
        self.assertTrue(any("valid" in problem for problem in problems))
        doc["valid"] = True
        doc["problems"] = ["clock not warm"]
        problems = duel_evidence.check_duel(doc, self.contract)
        self.assertTrue(any("declares problems" in problem
                            for problem in problems))

    def test_two_binaries_are_strictly_rejected_but_campaign_checked(self):
        doc = document(self.contract)
        doc["same_binary"] = False
        strict = duel_evidence.check_duel(doc, self.contract)
        self.assertTrue(any("same_binary" in p for p in strict))
        campaign = duel_evidence.check_duel(
            doc, self.contract, require_same_binary=False)
        self.assertEqual(campaign, [])
        doc["same_binary"] = "yes"
        campaign = duel_evidence.check_duel(
            doc, self.contract, require_same_binary=False)
        self.assertTrue(any("same_binary" in p for p in campaign))

    def test_broken_fraction_cap_rejects_candidate_decision(self):
        doc = document(self.contract)
        doc["workloads"][1]["group_delta_pct"] = [-2.0] * 8
        doc["workloads"][1]["paired_delta_pct"] = -2.0
        doc["workloads"][1]["winner"] = "incumbent"
        # main wins; guard and guard2 regress: 2/3 > 0.34.
        problems = duel_evidence.check_duel(doc, self.contract)
        self.assertTrue(any("summary.decision" in p for p in problems))

    def test_min_official_workloads_is_enforced(self):
        doc = document(self.contract)
        doc["workloads"][1]["guard_weight"] = 0.0
        doc["workloads"][1]["official"] = False
        problems = duel_evidence.check_duel(doc, self.contract)
        self.assertTrue(any("official < policy minimum" in p for p in problems))

    def test_missing_guard_weight_is_rejected(self):
        doc = document(self.contract)
        del doc["workloads"][0]["guard_weight"]
        problems = duel_evidence.check_duel(doc, self.contract)
        self.assertTrue(any("guard_weight" in p for p in problems))

    def test_aa_above_frozen_threshold_is_rejected(self):
        doc = document(self.contract)
        doc["workloads"][0]["aa_measured_pct"] = 4.0
        problems = duel_evidence.check_duel(doc, self.contract)
        self.assertTrue(any("aa_measured_pct" in p for p in problems))

    def test_policy_mismatch_is_rejected(self):
        doc = document(self.contract)
        doc["policy"]["lambda"] = 0.5
        problems = duel_evidence.check_duel(doc, self.contract)
        self.assertTrue(any("policy.lambda" in p for p in problems))

    def test_device_mismatch_is_rejected(self):
        problems = duel_evidence.check_duel(
            document(self.contract), self.contract, expected_device=1)
        self.assertTrue(any("device.visibility" in p for p in problems))

    def test_paired_delta_must_match_group_median(self):
        doc = document(self.contract)
        doc["workloads"][0]["paired_delta_pct"] = 4.0
        problems = duel_evidence.check_duel(doc, self.contract)
        self.assertTrue(any("paired_delta_pct" in p for p in problems))

    def test_check_duel_cli(self):
        duel = self.root / "duel.json"
        duel.write_text(json.dumps(document(self.contract)), encoding="utf-8")
        code = kda.main([
            "check-duel", "--duel", str(duel),
            "--task-package", str(self.package),
            "--workspace", str(self.workspace), "--device", "2"])
        self.assertEqual(code, 0)
        doc = document(self.contract, same_process=False)
        duel.write_text(json.dumps(doc), encoding="utf-8")
        code = kda.main([
            "check-duel", "--duel", str(duel),
            "--task-package", str(self.package),
            "--workspace", str(self.workspace), "--device", "2"])
        self.assertEqual(code, 5)

    def test_check_duel_requires_duel_stage(self):
        code = kda.main([
            "run", "--stage", "benchmark", "--log-dir", str(self.root / "logs"),
            "--check-duel", "--task-package", str(self.package),
            "--expect-json", "duel.json", "--", "bash", "-c", "true"])
        self.assertEqual(code, 2)

    def test_failed_duel_attempt_is_preserved(self):
        backend = MagicMock()
        backend.prepare_env.return_value = dict(os.environ)
        runs = self.workspace / "runs" / "run_004"
        runs.mkdir(parents=True)
        bad = self.root / "bad.json"
        bad.write_text(json.dumps(document(self.contract, same_process=False)),
                       encoding="utf-8")
        good = self.root / "good.json"
        good.write_text(json.dumps(document(self.contract)), encoding="utf-8")
        log_dir = runs / "duel"
        ledger = self.root / "external" / "attempts.jsonl"
        baseline = self.root / "baseline.json"
        baseline.write_text(json.dumps({"files": {
            "task.yaml": sha(self.workspace / "task.yaml"),
            "scripts/build.sh": sha(self.workspace / "scripts" / "build.sh"),
        }}), encoding="utf-8")

        def run(fixture: Path) -> int:
            argv = [
                "run", "--stage", "duel", "--run-id", "run_004", "--formal",
                "--cwd", str(self.workspace), "--log-dir", str(log_dir),
                "--task-package", str(self.package),
                "--workspace-manifest", str(baseline),
                "--ledger", str(ledger),
                "--expect-json", "runs/run_004/duel.json",
                "--check-duel", "--device", "2", "--",
                "bash", "-c",
                'cp "$1" runs/run_004/duel.json', "_", str(fixture),
            ]
            with patch.object(stage_runner, "get_backend", return_value=backend):
                return kda.main(argv)

        self.assertEqual(run(bad), 5)
        self.assertTrue((log_dir / "attempts.jsonl").is_file())
        self.assertTrue((log_dir / "attempts" / "attempt_001").is_dir())
        self.assertEqual(run(good), 0)
        entries = [json.loads(line) for line in
                   ledger.read_text().splitlines() if line.strip()]
        self.assertEqual([entry["attempt"] for entry in entries], [1, 2])
        self.assertFalse(entries[0]["duel_check"]["passed"])
        self.assertTrue(entries[1]["duel_check"]["passed"])
        self.assertTrue(all(entry["run_id"] == "run_004" for entry in entries))
        self.assertTrue(all(entry["formal"] for entry in entries))
        self.assertIn("evaluator_hashes",
                      entries[1]["task_package"])
        self.assertEqual(entries[1]["task_package"]["held_out_sha256"],
                         sha(self.package / "held_out.json"))


def v27_document(contract: dict, deltas: list[float], aas: list[float],
                 summary: dict) -> dict:
    names = ["main", "guard", "guard2", "held"]
    weights = [1.0, 0.5, 0.5, 0.0]
    official = [True, True, True, False]
    workloads = []
    for name, delta, aa, weight, is_official in zip(
            names, deltas, aas, weights, official):
        candidate = 10.0 * (1.0 - delta / 100.0)
        row = workload(name, 10.0, candidate, [delta] * 8,
                       weight, is_official)
        row["aa_measured_pct"] = aa
        workloads.append(row)
    doc = document(contract)
    doc["task_package"] = {
        "package_id": contract["package_id"],
        "task_yaml_sha256": contract["task_yaml_sha256"],
    }
    doc["policy"] = copy.deepcopy(contract["promotion"])
    doc["workloads"] = workloads
    doc["summary"] = summary
    return doc


class PerShapeFloorDuelTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        paths = write_v27_package(self.root)
        self.package = paths["package"]
        self.workspace = paths["workspace"]
        self.contract = contract_for(self.package, self.workspace)

    def tearDown(self):
        self.temp.cleanup()

    def test_accepts_one_win_and_no_regression(self):
        doc = v27_document(
            self.contract,
            [2.0, 0.1, -0.49, 0.0],
            [0.2, 0.3, 0.4, 0.5],
            {"wins": 1, "regressions": 0, "decision": "candidate"})
        self.assertEqual(
            duel_evidence.check_duel(doc, self.contract, expected_device=2),
            [])

    def test_minus_0_5_is_allowed(self):
        doc = v27_document(
            self.contract,
            [2.0, 0.0, -0.5, 0.0],
            [0.2, 0.3, 0.4, 0.5],
            {"wins": 1, "regressions": 0, "decision": "candidate"})
        self.assertEqual(duel_evidence.check_duel(doc, self.contract), [])

    def test_incumbent_with_regression_is_valid(self):
        doc = v27_document(
            self.contract,
            [2.0, 0.0, -0.51, 0.0],
            [0.2, 0.3, 0.4, 0.5],
            {"wins": 1, "regressions": 1, "decision": "incumbent"})
        self.assertEqual(duel_evidence.check_duel(doc, self.contract), [])

    def test_minus_0_51_is_a_regression(self):
        doc = v27_document(
            self.contract,
            [2.0, 0.1, -0.51, 0.0],
            [0.2, 0.3, 0.4, 0.5],
            {"decision": "candidate"})
        problems = duel_evidence.check_duel(doc, self.contract)
        self.assertTrue(any("guard2" in p for p in problems))

    def test_win_threshold_uses_aa(self):
        doc = v27_document(
            self.contract,
            [0.7, 0.0, 0.0, 0.0],
            [0.9, 0.2, 0.2, 0.2],
            {"decision": "candidate"})
        problems = duel_evidence.check_duel(doc, self.contract)
        self.assertTrue(problems)

    def test_aa_above_validity_is_rejected(self):
        doc = v27_document(
            self.contract,
            [2.0, 0.0, 0.0, 0.0],
            [0.2, 1.1, 0.2, 0.2],
            {"decision": "candidate"})
        problems = duel_evidence.check_duel(doc, self.contract)
        self.assertTrue(problems)

    def test_weighted_and_broken_fraction_are_report_only(self):
        doc = v27_document(
            self.contract,
            [2.0, -0.4, -0.4, 0.0],
            [0.2, 0.3, 0.3, 0.5],
            {"wins": 1, "regressions": 0, "decision": "candidate",
             "weighted_delta_pct": -100.0, "broken_fraction": 1.0})
        self.assertEqual(duel_evidence.check_duel(doc, self.contract), [])

    def test_held_out_weight_zero_is_still_guarded(self):
        doc = v27_document(
            self.contract,
            [2.0, 0.0, 0.0, -0.6],
            [0.2, 0.3, 0.3, 0.5],
            {"wins": 1, "regressions": 0, "decision": "candidate"})
        problems = duel_evidence.check_duel(doc, self.contract)
        self.assertTrue(any("held" in p for p in problems))


if __name__ == "__main__":
    unittest.main()
