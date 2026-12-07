"""Tests for the campaign manifest, split enforcement and ledger."""

from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from rsi import campaign  # noqa: E402
import kda  # noqa: E402
import stage_runner  # noqa: E402
from rsi import kda_rsi as rsi_cli  # noqa: E402


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_package(root: Path, package_id: str, family: str,
                  workloads: list[str], role: str,
                  duel: bool = False) -> dict:
    package = root / "packages" / package_id
    (package / "eval").mkdir(parents=True)
    task = package / "task.yaml"
    lines = ["kernel:", "  workloads:"]
    lines.extend(f"    - name: {name}" for name in workloads)
    lines.extend([
        "benchmark:",
        "  ab_frozen:",
        "    aa_thresholds_pct: {" + ", ".join(
            f"{name}: 3.0" for name in workloads) + "}",
        "    abba_groups: 8",
        "    burst_target_ms: 2.5",
        "    window_floor_ms: 2.0",
    ])
    if duel:
        lines.extend(["commands:", "  duel: \"echo duel\""])
    task.write_text("\n".join(lines) + "\n", encoding="utf-8")
    evaluator = package / "eval" / "evaluator.py"
    evaluator.write_text("pass\n", encoding="utf-8")
    manifest = {
        "package_id": package_id,
        "task_yaml": "task.yaml",
        "task_yaml_sha256": sha(task),
        "evaluator_files": {"eval/evaluator.py": sha(evaluator)},
        "allowlist": ["src/", "scripts/build.sh", "runs/", "docs/"],
    }
    (package / "package.json").write_text(json.dumps(manifest),
                                         encoding="utf-8")
    return {
        "package_id": package_id,
        "path": str(package),
        "operator_family": family,
        "role": role,
        "manifest_sha256": sha(package / "package.json"),
        "task_yaml_sha256": sha(task),
        "evaluator_hashes": dict(manifest["evaluator_files"]),
        "held_out_sha256": None,
    }


def default_layout(root: Path, *, include_test: bool = True,
                   k_repeats: int = 1, arms: int = 2,
                   paired_items: int | None = None,
                   mde_pct: float = 3.0,
                   duel_pairs: bool = False,
                   variance_pilot: bool = False,
                   aa_estimator: str = "arm-median-half-split") -> dict:
    measured_a = write_package(root, "pkg-alpha", "alpha",
                               ["main", "g0", "g1", "g2", "g3"], "measured",
                               duel=duel_pairs)
    measured_b = write_package(root, "pkg-beta", "beta",
                               ["main", "g0", "g1", "g2", "g3"], "measured",
                               duel=duel_pairs)
    packages = [measured_a, measured_b]
    workloads = []
    for package, prefix in ((measured_a, "alpha"), (measured_b, "beta")):
        for name in ("main", "g0", "g1", "g2", "g3"):
            workloads.append({
                "name": f"{prefix}_{name}",
                "package_id": package["package_id"],
                "workload": name,
                "operator_family": package["operator_family"],
                "library": f"lib-{prefix}",
                "chip": "C500",
                "sdk": "3.8.2.6",
                "dtype": "bf16",
                "shape": f"{prefix}-{name}",
                "role": "validation",
            })
    if include_test:
        test_pkg = write_package(root, "pkg-gamma", "gamma",
                                 ["main", "g0", "g1"], "test")
        packages.append(test_pkg)
        for name in ("main", "g0", "g1"):
            workloads.append({
                "name": f"gamma_{name}",
                "package_id": test_pkg["package_id"],
                "workload": name,
                "operator_family": "gamma",
                "library": "lib-gamma",
                "chip": "C550",
                "sdk": "3.8.2.6",
                "dtype": "fp32",
                "shape": f"gamma-{name}",
                "role": "test",
            })
    expected = len([w for w in workloads if w["role"] != "test"]) * arms * k_repeats
    manifest = {
        "campaign_id": "campaign-test",
        "kda_commit": "a" * 40,
        "wiki_commit": None,
        "evaluator_packages": packages,
        "workloads": workloads,
        "split_sha256": campaign.split_sha256(workloads),
        "budget": {
            "wall_min": 60,
            "gpu_minutes": 60,
            "tokens": "not_instrumented",
            "attempts": 20,
            "k_repeats": k_repeats,
            "measured_arms": [f"candidate_{i:03d}" for i in range(arms)],
            "paired_items": expected if paired_items is None else paired_items,
            "mde_pct": mde_pct,
        },
        "policy": {
            "promotion": "package task.yaml",
            "aa_estimator": aa_estimator,
            "tie_pct": 3.0,
            "lambda": 2.0,
            "broken_fraction_max": 0.34,
            "guard_weights": {"main": 1.0},
        },
        "selection": {
            "decision_ledger": str(root / "decisions.jsonl"),
            "required_for_test": True,
        },
    }
    if duel_pairs:
        manifest["duel_pairs"] = [
            {
                "package_id": "pkg-alpha",
                "operator_family": "alpha",
                "incumbent_run": "run_001",
                "incumbent_id": "candidate_000",
                "candidate_run": "run_002",
                "candidate_id": "candidate_001",
                "duel_run": "run_004",
                "duel_build_run": "run_004",
            },
            {
                "package_id": "pkg-beta",
                "operator_family": "beta",
                "incumbent_run": "run_001",
                "incumbent_id": "candidate_000",
                "candidate_run": "run_002",
                "candidate_id": "candidate_001",
                "duel_run": "run_005",
                "duel_build_run": "run_002",
            },
        ]
    if variance_pilot:
        pilot = root / "variance-pilot.json"
        pilot.write_text(json.dumps({
            "chosen_estimator": aa_estimator,
            "workloads": [],
        }), encoding="utf-8")
        manifest["variance_pilot"] = {
            "path": str(pilot),
            "sha256": sha(pilot),
            "chosen_estimator": aa_estimator,
        }
    path = root / "campaign.yaml"
    path.write_text(yaml.safe_dump(manifest, sort_keys=False), encoding="utf-8")
    return {"path": path, "manifest": manifest, "packages": packages,
            "workloads": workloads}


class CampaignTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def _campaign(self, **kwargs):
        layout = default_layout(self.root, **kwargs)
        return layout, campaign.load(layout["path"])

    def test_valid_manifest(self):
        layout, contract = self._campaign()
        self.assertEqual(contract["campaign_id"], "campaign-test")
        self.assertEqual(contract["measured_families"], ["alpha", "beta"])
        self.assertEqual(contract["test_families"], ["gamma"])
        self.assertEqual(contract["split_sha256"], layout["manifest"]["split_sha256"])
        self.assertEqual(len(contract["manifest_sha256"]), 64)

    def test_v27_policy_does_not_require_legacy_keys(self):
        layout = default_layout(self.root)
        manifest = layout["manifest"]
        manifest["policy"] = {
            "rule": "per_shape_floor/1",
            "aa_estimator": "arm-median-half-split",
        }
        layout["path"].write_text(
            yaml.safe_dump(manifest, sort_keys=False), encoding="utf-8")
        contract = campaign.load(layout["path"])
        self.assertEqual(contract["policy"]["rule"], "per_shape_floor/1")

    def test_v27_policy_still_requires_aa_estimator(self):
        layout = default_layout(self.root)
        manifest = layout["manifest"]
        manifest["policy"] = {"rule": "per_shape_floor/1"}
        layout["path"].write_text(
            yaml.safe_dump(manifest, sort_keys=False), encoding="utf-8")
        with self.assertRaises(campaign.CampaignError):
            campaign.load(layout["path"])

    def test_package_hash_mismatch(self):
        layout, _ = self._campaign()
        evaluator = Path(layout["packages"][0]["path"]) / "eval" / "evaluator.py"
        evaluator.write_text("changed\n", encoding="utf-8")
        with self.assertRaises(campaign.CampaignError):
            campaign.load(layout["path"])

    def test_split_hash_mismatch(self):
        layout = default_layout(self.root)
        manifest = layout["manifest"]
        manifest["workloads"][0]["shape"] = "changed"
        layout["path"].write_text(yaml.safe_dump(manifest, sort_keys=False),
                                  encoding="utf-8")
        with self.assertRaises(campaign.CampaignError):
            campaign.load(layout["path"])

    def test_check_validation_stage(self):
        _, contract = self._campaign()
        self.assertEqual(campaign.check_stage(
            contract, "validation", ["main", "g0"], package_id="pkg-alpha"), [])
        self.assertEqual(campaign.check_stage(
            contract, "validation", ["main", "g0"], package_id="pkg-beta"), [])

    def test_check_probe_stage_rejects_validation(self):
        _, contract = self._campaign()
        problems = campaign.check_stage(
            contract, "probe", ["g0"], package_id="pkg-alpha")
        self.assertTrue(any("not allowed" in p for p in problems))

    def test_check_test_stage_requires_selection(self):
        _, contract = self._campaign()
        problems = campaign.check_stage(
            contract, "test", ["main", "g0", "g1"], package_id="pkg-gamma")
        self.assertTrue(any("selection" in p for p in problems))
        selection = {
            "campaign_id": "campaign-test",
            "phase": "selection",
            "selected": [{"candidate_id": "candidate_001"}],
        }
        self.assertEqual(campaign.check_stage(
            contract, "test", ["main", "g0", "g1"], selection,
            package_id="pkg-gamma"), [])

    def test_test_workload_in_validation_is_rejected(self):
        _, contract = self._campaign()
        problems = campaign.check_stage(
            contract, "validation", ["main"], package_id="pkg-gamma")
        self.assertTrue(any("test workload" in p for p in problems))

    def test_test_correctness_extras_are_allowed_but_benchmark_is_strict(self):
        _, contract = self._campaign()
        selection = {
            "campaign_id": "campaign-test",
            "phase": "selection",
            "selected": [{"candidate_id": "candidate_001"}],
        }
        names = ["main", "g0", "g1", "edge_correctness_only"]
        self.assertEqual(campaign.check_stage(
            contract, "test", names, selection,
            package_id="pkg-gamma", strict=False), [])
        problems = campaign.check_stage(
            contract, "test", names, selection,
            package_id="pkg-gamma", strict=True)
        self.assertTrue(any("non-test workloads" in p for p in problems))

    def test_ambiguous_name_needs_package_id(self):
        _, contract = self._campaign()
        problems = campaign.check_stage(contract, "validation", ["main"])
        self.assertTrue(any("ambiguous" in p for p in problems))

    def test_unknown_workload_is_rejected(self):
        _, contract = self._campaign()
        problems = campaign.check_stage(
            contract, "validation", ["nope"], package_id="pkg-alpha")
        self.assertTrue(any("not in the campaign" in p for p in problems))

    def test_validation_extras_are_package_scoped(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            layout = default_layout(root)
            manifest = layout["manifest"]
            for entry in manifest["evaluator_packages"]:
                if entry["package_id"] == "pkg-alpha":
                    entry["validation_extras"] = ["edge"]
            layout["path"].write_text(yaml.safe_dump(manifest, sort_keys=False),
                                      encoding="utf-8")
            contract = campaign.load(layout["path"])
            self.assertEqual(campaign.check_stage(
                contract, "validation", ["main", "edge"],
                package_id="pkg-alpha"), [])
            problems = campaign.check_stage(
                contract, "validation", ["edge"], package_id="pkg-beta")
            self.assertTrue(any("not in the campaign" in p for p in problems))

    def test_one_measured_family_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Build a layout, then remove the second measured package and its workloads.
            layout = default_layout(root)
            manifest = layout["manifest"]
            manifest["evaluator_packages"] = [
                p for p in manifest["evaluator_packages"]
                if p["package_id"] != "pkg-beta"]
            manifest["workloads"] = [
                w for w in manifest["workloads"]
                if w["package_id"] != "pkg-beta"]
            manifest["split_sha256"] = campaign.split_sha256(manifest["workloads"])
            # paired_items is wrong now, but the family check comes first.
            layout["path"].write_text(yaml.safe_dump(manifest, sort_keys=False),
                                      encoding="utf-8")
            with self.assertRaises(campaign.CampaignError) as caught:
                campaign.load(layout["path"])
            self.assertIn("two measured", str(caught.exception))

    def test_missing_test_family_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            layout = default_layout(root, include_test=False)
            with self.assertRaises(campaign.CampaignError) as caught:
                campaign.load(layout["path"])
            self.assertIn("test family", str(caught.exception))

    def test_paired_items_below_twenty_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            layout = default_layout(root, paired_items=10)
            with self.assertRaises(campaign.CampaignError) as caught:
                campaign.load(layout["path"])
            self.assertIn("paired_items", str(caught.exception))

    def test_k_repeats_three_accepts_smaller_items(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            layout = default_layout(root, k_repeats=3)
            contract = campaign.load(layout["path"])
            self.assertEqual(contract["budget"]["k_repeats"], 3)
            self.assertEqual(contract["budget"]["paired_items"], 60)

    def test_missing_mde_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            layout = default_layout(root)
            manifest = layout["manifest"]
            del manifest["budget"]["mde_pct"]
            layout["path"].write_text(yaml.safe_dump(manifest, sort_keys=False),
                                      encoding="utf-8")
            with self.assertRaises(campaign.CampaignError):
                campaign.load(layout["path"])

    def test_append_ledgers(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            issue = {
                "issue_id": "i1", "title": "t", "root_cause": "r",
                "first_seen": "2026-12-06", "frequency": 1,
                "impact": "high", "evidence_refs": ["x"],
                "linked_task": "task", "status": "open",
                "owner": "harness", "updated_at": "2026-12-06",
            }
            decision = {
                "decision_id": "d1", "campaign_id": "campaign-test",
                "phase": "selection", "selected": [{"candidate_id": "c1"}],
                "reason": "r", "falsifier": "f", "evidence_refs": ["x"],
                "commit": "a" * 40, "created_at": "2026-12-06",
            }
            experience = {
                "campaign_id": "campaign-test", "run_id": "run_001",
                "stage": "benchmark", "wiki_query": [], "pages_hit": [],
                "used": [], "miss": [], "wrong": [],
                "target_kernel_executed": None, "wall_s": 1.0,
                "tokens": "not_instrumented", "manual_patch": False,
                "retries": 0, "evidence_gaps": [],
            }
            for path, writer, record in (
                    (root / "issues.jsonl", campaign.append_issue, issue),
                    (root / "decisions.jsonl", campaign.append_decision, decision),
                    (root / "experience.jsonl", campaign.append_experience,
                     experience)):
                writer(path, record)
                writer(path, record)
                self.assertEqual(len(path.read_text().splitlines()), 2)
            with self.assertRaises(campaign.CampaignError):
                campaign.append_issue(root / "issues.jsonl",
                                      {"issue_id": "i2"})

    def test_experience_retrieval_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "experience.jsonl"
            base = {
                "campaign_id": "campaign-test", "run_id": "run_001",
                "stage": "campaign", "wiki_query": ["operator query"],
                "pages_hit": [], "used": [], "miss": [], "wrong": [],
                "target_kernel_executed": None, "wall_s": None,
                "tokens": "not_instrumented", "manual_patch": False,
                "retries": 0, "evidence_gaps": [],
            }

            def record(**overrides):
                return {**base, **overrides}

            campaign.append_experience(
                ledger, record(pages_hit=["page-a"], used=["page-a"]))
            campaign.append_experience(ledger, record(miss=["page-b"]))
            campaign.append_experience(ledger, record(wrong=["page-c"]))
            campaign.append_experience(ledger, record(wiki_query=[]))
            with self.assertRaisesRegex(campaign.CampaignError,
                                        "needs retrieval evidence"):
                campaign.append_experience(ledger, record())
            with self.assertRaisesRegex(campaign.CampaignError,
                                        "not in pages_hit"):
                campaign.append_experience(
                    ledger, record(pages_hit=["page-a"], used=["page-z"]))
            self.assertEqual(len(ledger.read_text().splitlines()), 4)

    def test_campaign_log_experience_rejects_empty_retrieval(self):
        layout = default_layout(self.root)
        ledger = self.root / "experience.jsonl"
        record = {
            "campaign_id": "campaign-test", "run_id": "run_001",
            "stage": "campaign", "wiki_query": ["bsparse"], "pages_hit": [],
            "used": [], "miss": [], "wrong": [],
            "target_kernel_executed": None, "wall_s": None,
            "tokens": "not_instrumented", "manual_patch": False,
            "retries": 0, "evidence_gaps": [],
        }
        path = self.root / "experience.json"
        path.write_text(json.dumps(record), encoding="utf-8")
        argv = ["campaign-log", "--kind", "experience", "--ledger",
                str(ledger), "--record", str(path), "--campaign",
                str(layout["path"])]
        self.assertEqual(rsi_cli.main(argv), kda.EXIT_EVIDENCE)
        record["pages_hit"] = ["template-mcoplib-moe-gate", "kernel-moe"]
        record["used"] = ["template-mcoplib-moe-gate"]
        path.write_text(json.dumps(record), encoding="utf-8")
        self.assertEqual(rsi_cli.main(argv), 0)
        self.assertEqual(len(ledger.read_text().splitlines()), 1)

    def test_campaign_check_cli(self):
        layout = default_layout(self.root)
        benchmark = self.root / "benchmark.json"
        benchmark.write_text(json.dumps({"workloads": [
            {"name": "main"}, {"name": "g0"}]}), encoding="utf-8")
        output = self.root / "check.json"
        code = rsi_cli.main([
            "campaign-check", "--campaign", str(layout["path"]),
            "--role", "validation", "--json", str(benchmark),
            "--package-id", "pkg-alpha", "--output", str(output)])
        self.assertEqual(code, 0)
        self.assertTrue(json.loads(output.read_text())["passed"])
        test_json = self.root / "test.json"
        test_json.write_text(json.dumps({"workloads": [
            {"name": "main"}, {"name": "g0"}, {"name": "g1"}]}),
            encoding="utf-8")
        code = rsi_cli.main([
            "campaign-check", "--campaign", str(layout["path"]),
            "--role", "test", "--json", str(test_json),
            "--package-id", "pkg-gamma"])
        self.assertEqual(code, 5)

    def test_campaign_log_cli(self):
        layout = default_layout(self.root)
        record = {
            "issue_id": "i1", "title": "t", "root_cause": "r",
            "first_seen": "2026-12-06", "frequency": 1, "impact": "high",
            "evidence_refs": ["x"], "linked_task": "task", "status": "open",
            "owner": "harness", "updated_at": "2026-12-06",
        }
        record_path = self.root / "issue.json"
        record_path.write_text(json.dumps(record), encoding="utf-8")
        ledger = self.root / "issues.jsonl"
        code = rsi_cli.main([
            "campaign-log", "--kind", "issue", "--ledger", str(ledger),
            "--record", str(record_path), "--campaign", str(layout["path"])])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(ledger.read_text())["issue_id"], "i1")

    def test_run_campaign_records_identity_and_experience(self):
        layout = default_layout(self.root)
        package = Path(layout["packages"][0]["path"])
        workspace = self.root / "work"
        (workspace / "runs" / "run_001").mkdir(parents=True)
        ledger = self.root / "campaign-experience.jsonl"
        output = workspace / "runs" / "run_001" / "correctness.json"
        command = (
            f"printf '%s' '{json.dumps({'workloads': [{'name': 'main'}, {'name': 'g0'}]})}' "
            f"> {output}")
        backend = MagicMock()
        backend.prepare_env.return_value = dict(os.environ)
        argv = [
            "run", "--stage", "validate", "--cwd", str(workspace),
            "--log-dir", str(workspace / "runs" / "run_001" / "validate"),
            "--campaign", str(layout["path"]), "--campaign-role", "validation",
            "--task-package", str(package), "--campaign-ledger", str(ledger),
            "--expect-json", "runs/run_001/correctness.json",
            "--", "bash", "-c", command,
        ]
        with patch.object(stage_runner, "get_backend", return_value=backend):
            code = rsi_cli.main(argv)
        self.assertEqual(code, 0)
        entry = json.loads((workspace / "runs" / "run_001" / "validate" /
                            "attempts.jsonl").read_text().splitlines()[-1])
        self.assertEqual(entry["campaign"]["campaign_id"], "campaign-test")
        self.assertEqual(entry["campaign"]["role"], "validation")
        self.assertTrue(entry["campaign_check"]["passed"])
        self.assertEqual(entry["experience"]["tokens"], "not_instrumented")
        self.assertEqual(len(ledger.read_text().splitlines()), 1)

    def test_run_campaign_leak_fails(self):
        layout = default_layout(self.root)
        package = Path([p for p in layout["packages"]
                        if p["package_id"] == "pkg-gamma"][0]["path"])
        workspace = self.root / "work-leak"
        (workspace / "runs" / "run_001").mkdir(parents=True)
        output = workspace / "runs" / "run_001" / "correctness.json"
        command = (
            f"printf '%s' '{json.dumps({'workloads': [{'name': 'main'}, {'name': 'g0'}]})}' "
            f"> {output}")
        backend = MagicMock()
        backend.prepare_env.return_value = dict(os.environ)
        argv = [
            "run", "--stage", "validate", "--cwd", str(workspace),
            "--log-dir", str(workspace / "runs" / "run_001" / "validate"),
            "--campaign", str(layout["path"]), "--campaign-role", "validation",
            "--task-package", str(package),
            "--expect-json", "runs/run_001/correctness.json",
            "--", "bash", "-c", command,
        ]
        with patch.object(stage_runner, "get_backend", return_value=backend):
            code = rsi_cli.main(argv)
        self.assertEqual(code, 5)
        check = json.loads((workspace / "runs" / "run_001" / "validate" /
                            "campaign_check.json").read_text())
        self.assertFalse(check["passed"])

    def test_generic_modules_have_no_operator_names(self):
        rsi = Path(__file__).resolve().parents[1]
        text = ((rsi / "campaign.py").read_text(encoding="utf-8")
                + (rsi / "paired_stats.py").read_text(encoding="utf-8")).lower()
        for name in ("mctlass", "mcoplib", "softmax", "fused_moe", "dense_gemm"):
            self.assertNotIn(name, text)

    def test_duel_pairs_require_one_per_measured_family(self):
        layout = default_layout(self.root, duel_pairs=True)
        contract = campaign.load(layout["path"])
        self.assertEqual([pair["package_id"]
                          for pair in contract["duel_pairs"]],
                         ["pkg-alpha", "pkg-beta"])
        manifest = layout["manifest"]
        manifest["duel_pairs"] = manifest["duel_pairs"][:1]
        layout["path"].write_text(
            yaml.safe_dump(manifest, sort_keys=False), encoding="utf-8")
        with self.assertRaises(campaign.CampaignError) as caught:
            campaign.load(layout["path"])
        self.assertIn("missing measured families", str(caught.exception))

    def test_duel_pair_requires_a_measured_package_and_duel_command(self):
        layout = default_layout(self.root)
        manifest = layout["manifest"]
        manifest["duel_pairs"] = [{
            "package_id": "pkg-gamma", "operator_family": "gamma",
            "incumbent_run": "run_001", "incumbent_id": "candidate_000",
            "candidate_run": "run_002", "candidate_id": "candidate_001",
            "duel_run": "run_004", "duel_build_run": "run_004",
        }]
        layout["path"].write_text(
            yaml.safe_dump(manifest, sort_keys=False), encoding="utf-8")
        with self.assertRaises(campaign.CampaignError) as caught:
            campaign.load(layout["path"])
        self.assertIn("measured package", str(caught.exception))

        layout2 = default_layout(self.root / "second")
        manifest2 = layout2["manifest"]
        manifest2["duel_pairs"] = [{
            "package_id": "pkg-alpha", "operator_family": "alpha",
            "incumbent_run": "run_001", "incumbent_id": "candidate_000",
            "candidate_run": "run_002", "candidate_id": "candidate_001",
            "duel_run": "run_004", "duel_build_run": "run_004",
        }]
        layout2["path"].write_text(
            yaml.safe_dump(manifest2, sort_keys=False), encoding="utf-8")
        with self.assertRaises(campaign.CampaignError) as caught:
            campaign.load(layout2["path"])
        self.assertIn("commands.duel", str(caught.exception))

    def test_check_duel_pair_matches_the_frozen_pair(self):
        layout = default_layout(self.root, duel_pairs=True)
        contract = campaign.load(layout["path"])
        document = {
            "run_id": "run_004",
            "incumbent_id": "candidate_000",
            "candidate_id": "candidate_001",
            "incumbent_run": "run_001",
            "candidate_run": "run_002",
            "duel_build_run": "run_004",
            "task_package": {
                "package_id": "pkg-alpha",
                "task_yaml_sha256": contract["packages"]["pkg-alpha"][
                    "task_yaml_sha256"],
            },
            "workloads": [{"name": "main"}, {"name": "g0"}],
        }
        self.assertEqual(campaign.check_duel_pair(
            contract, "pkg-alpha", document), [])
        document["candidate_run"] = "run_003"
        problems = campaign.check_duel_pair(contract, "pkg-alpha", document)
        self.assertTrue(any("candidate_run" in problem for problem in problems))
        document["candidate_run"] = "run_002"
        document["workloads"].append({"name": "gamma_main"})
        problems = campaign.check_duel_pair(contract, "pkg-alpha", document)
        self.assertTrue(any("not declared by the measured package" in problem
                            for problem in problems))
        self.assertTrue(campaign.check_duel_pair(
            contract, "pkg-gamma", document))

    def test_variance_pilot_is_hash_bound_to_the_policy(self):
        layout = default_layout(self.root, variance_pilot=True)
        contract = campaign.load(layout["path"])
        self.assertEqual(contract["variance_pilot"]["chosen_estimator"],
                         "arm-median-half-split")
        pilot = Path(contract["variance_pilot"]["path"])
        pilot.write_text(json.dumps({"chosen_estimator":
                                     "arm-median-half-split",
                                     "workloads": [1]}), encoding="utf-8")
        with self.assertRaises(campaign.CampaignError) as caught:
            campaign.load(layout["path"])
        self.assertIn("sha256", str(caught.exception))

        layout2 = default_layout(self.root / "second", variance_pilot=True)
        manifest2 = layout2["manifest"]
        manifest2["policy"]["aa_estimator"] = "legacy-window-pair"
        layout2["path"].write_text(
            yaml.safe_dump(manifest2, sort_keys=False), encoding="utf-8")
        with self.assertRaises(campaign.CampaignError) as caught:
            campaign.load(layout2["path"])
        self.assertIn("policy.aa_estimator", str(caught.exception))

    def test_unknown_aa_estimator_is_rejected(self):
        layout = default_layout(self.root, aa_estimator="unknown")
        with self.assertRaises(campaign.CampaignError) as caught:
            campaign.load(layout["path"])
        self.assertIn("policy.aa_estimator", str(caught.exception))

    def test_run_campaign_tokens_and_absolute_paths(self):
        layout = default_layout(self.root)
        package = Path(layout["packages"][0]["path"])
        workspace = self.root / "work-tokens"
        (workspace / "runs" / "run_001").mkdir(parents=True)
        output = workspace / "runs" / "run_001" / "correctness.json"
        command = (
            f"printf '%s' '{json.dumps({'workloads': [{'name': 'main'}]})}' "
            f"> {output}")
        backend = MagicMock()
        backend.prepare_env.return_value = dict(os.environ)
        argv = [
            "run", "--stage", "validate", "--cwd", str(workspace),
            "--log-dir", str(workspace / "runs" / "run_001" / "validate"),
            "--campaign", str(layout["path"]), "--campaign-role", "validation",
            "--task-package", str(package), "--tokens", "1234",
            "--expect-json", "runs/run_001/correctness.json",
            "--", "bash", "-c", command,
        ]
        with patch.object(stage_runner, "get_backend", return_value=backend):
            code = rsi_cli.main(argv)
        self.assertEqual(code, 0)
        entry = json.loads((workspace / "runs" / "run_001" / "validate" /
                            "attempts.jsonl").read_text().splitlines()[-1])
        self.assertEqual(entry["tokens"], 1234)
        self.assertEqual(entry["experience"]["tokens"], 1234)
        self.assertTrue(Path(entry["attempt_dir"]).is_absolute())
        self.assertTrue(Path(entry["log_dir"]).is_absolute())
        self.assertTrue(Path(entry["declared"][0]["path"]).is_absolute())

    def test_tokens_without_campaign_is_a_usage_error(self):
        code = rsi_cli.main(["run", "--stage", "validate", "--log-dir",
                         str(self.root / "logs"), "--tokens", "12",
                         "--", "true"])
        self.assertEqual(code, 2)

    def test_campaign_freeze_check_and_mismatch(self):
        layout = default_layout(self.root)
        contract = campaign.load(layout["path"])
        freeze = {
            "campaign_id": contract["campaign_id"],
            "manifest_sha256": contract["manifest_sha256"],
            "kda_commit": contract["kda_commit"],
            "wiki_commit": contract["wiki_commit"],
            "frozen_at": "2026-12-06T00:00:00Z",
            "packages": {
                package_id: {
                    "manifest_sha256": package["manifest_sha256"],
                    "task_yaml_sha256": package["task_yaml_sha256"],
                    "evaluator_hashes": package["evaluator_hashes"],
                }
                for package_id, package in contract["packages"].items()
            },
        }
        preflight_path = self.root / "campaign-preflight.json"
        preflight_path.write_text(json.dumps({
            "campaign_id": contract["campaign_id"],
            "manifest_sha256": contract["manifest_sha256"],
            "split_sha256": contract["split_sha256"],
            "passed": True,
            "packages": {package_id: {"passed": True}
                         for package_id in contract["packages"]},
        }), encoding="utf-8")
        freeze["preflight"] = {
            "path": str(preflight_path),
            "sha256": sha(preflight_path),
            "campaign_id": contract["campaign_id"],
            "manifest_sha256": contract["manifest_sha256"],
            "passed": True,
        }
        path = self.root / "campaign-freeze.json"
        path.write_text(json.dumps(freeze), encoding="utf-8")
        output = self.root / "freeze-check.json"
        code = rsi_cli.main([
            "campaign-freeze-check", "--campaign", str(layout["path"]),
            "--freeze", str(path), "--output", str(output)])
        self.assertEqual(code, 0)
        self.assertTrue(json.loads(output.read_text())["passed"])
        freeze["manifest_sha256"] = "0" * 64
        path.write_text(json.dumps(freeze), encoding="utf-8")
        self.assertTrue(any("manifest_sha256" in problem
                            for problem in campaign.check_freeze(
                                contract, freeze)))
        code = rsi_cli.main([
            "campaign-freeze-check", "--campaign", str(layout["path"]),
            "--freeze", str(path)])
        self.assertEqual(code, 5)

    def test_campaign_duel_check_cli_reports_pair_and_schema_problems(self):
        layout = default_layout(self.root, duel_pairs=True)
        workspace = self.root / "work-duel-check"
        workspace.mkdir()
        package = Path(layout["packages"][0]["path"])
        duel = self.root / "duel.json"
        duel.write_text(json.dumps({
            "run_id": "run_004",
            "incumbent_id": "candidate_000",
            "candidate_id": "candidate_001",
            "incumbent_run": "run_001",
            "candidate_run": "run_002",
            "duel_build_run": "run_004",
            "task_package": {
                "package_id": "pkg-alpha",
                "task_yaml_sha256": layout["manifest"]["evaluator_packages"][0][
                    "task_yaml_sha256"],
            },
            "workloads": [{"name": "main"}],
        }), encoding="utf-8")
        output = self.root / "campaign-duel-check.json"
        code = rsi_cli.main([
            "campaign-duel-check", "--duel", str(duel),
            "--campaign", str(layout["path"]), "--task-package", str(package),
            "--workspace", str(workspace), "--output", str(output)])
        self.assertEqual(code, 5)
        result = json.loads(output.read_text())
        self.assertFalse(result["passed"])
        self.assertEqual(result["campaign_id"], "campaign-test")
        self.assertEqual(result["task_package"], "pkg-alpha")
        self.assertFalse(result["same_binary_required"])


class FreezeWriterTest(unittest.TestCase):
    """The freeze names a clean commit and the actual tool content."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        layout = default_layout(self.root)
        self.contract = campaign.load(layout["path"])
        self.preflight_path = self.root / "campaign-preflight.json"
        self.preflight = {
            "campaign_id": self.contract["campaign_id"],
            "manifest_sha256": self.contract["manifest_sha256"],
            "split_sha256": self.contract["split_sha256"],
            "passed": True,
            "packages": {package_id: {"passed": True}
                         for package_id in self.contract["packages"]},
        }
        self.preflight_path.write_text(json.dumps(self.preflight),
                                       encoding="utf-8")
        self.tool = {"sha256": "b" * 64,
                     "files": {"scripts/kda.py": "c" * 64}}

    def tearDown(self):
        self.temp.cleanup()

    def build(self, **overrides):
        kwargs = {
            "kda_commit": self.contract["kda_commit"],
            "wiki_commit": self.contract["wiki_commit"],
            "tool_sha256": self.tool["sha256"],
            "tool_files": self.tool["files"],
            "dirty": False,
        }
        kwargs.update(overrides)
        return campaign.build_freeze(
            self.contract, self.preflight_path, self.preflight, **kwargs)

    def test_clean_freeze_binds_the_preflight_and_tool_content(self):
        freeze = self.build()
        self.assertEqual(freeze["schema"], "kda-campaign-freeze/2")
        self.assertEqual(freeze["preflight"]["sha256"],
                         sha(self.preflight_path))
        self.assertFalse(campaign.check_freeze(
            self.contract, freeze, tool_sha256=self.tool["sha256"],
            tool_files=self.tool["files"]))

    def test_dirty_checkout_is_recorded_not_refused(self):
        freeze = self.build(dirty=True)
        self.assertTrue(freeze["dirty"])
        self.assertFalse(campaign.check_freeze(
            self.contract, freeze, tool_sha256=self.tool["sha256"],
            tool_files=self.tool["files"]))

    def test_post_freeze_tool_edit_is_a_mismatch(self):
        freeze = self.build()
        problems = campaign.check_freeze(
            self.contract, freeze, tool_sha256="d" * 64,
            tool_files=self.tool["files"])
        self.assertTrue(any("tool_sha256" in problem for problem in problems))
        changed = dict(self.tool["files"])
        changed["scripts/kda.py"] = "e" * 64
        problems = campaign.check_freeze(
            self.contract, freeze, tool_sha256=self.tool["sha256"],
            tool_files=changed)
        self.assertTrue(any("tool_files" in problem for problem in problems))

    def test_a_preflight_that_did_not_pass_is_refused(self):
        self.preflight["passed"] = False
        self.preflight_path.write_text(json.dumps(self.preflight),
                                       encoding="utf-8")
        with self.assertRaises(campaign.CampaignError):
            self.build()

    def test_a_freeze_without_tool_content_fails_a_tool_check(self):
        freeze = self.build()
        freeze.pop("tool_sha256")
        freeze.pop("tool_files")
        problems = campaign.check_freeze(
            self.contract, freeze, tool_sha256=self.tool["sha256"])
        self.assertTrue(any("tool_sha256" in problem for problem in problems))


class TransferDiagnosisTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.data = default_layout(self.root)
        self.contract = campaign.load(self.data["path"])

    def tearDown(self):
        self.temp.cleanup()

    def diagnosis(self) -> dict:
        rows = []
        for index, name in enumerate(("main", "g0", "g1")):
            baseline = 1.0 + index * 0.25
            candidate = baseline * (1.0 - 0.1 * (index + 1))
            rows.append({
                "name": name,
                "baseline_ms": baseline,
                "candidate_ms": candidate,
                "delta_pct": (baseline - candidate) / baseline * 100.0,
            })
        return {
            "family": "gamma",
            "candidate": "candidate_001",
            "baseline": "pinned_baseline",
            "workloads": rows,
            "likely_cause": "the mapping is bandwidth-bound at this size",
            "missing_technique": "a vector-width memory mapping is absent",
            "evidence_refs": [
                {"kind": "raw_benchmark",
                 "ref": str(self.root / "benchmark.json")},
                {"kind": "wiki_page", "ref": "technique-vectorized-loads"},
            ],
            "next_experiment": {
                "candidate_cause": "scalar load overhead",
                "change": "process four elements per thread",
                "distinguishing_result": "a lower median with equal output",
            },
        }

    def decision(self, diagnosis=None) -> dict:
        record = {
            "campaign_id": self.contract["campaign_id"], "phase": "test",
            "selected": [{"candidate_id": "candidate_001"}],
        }
        if diagnosis is not None:
            record["transfer_diagnosis"] = diagnosis
        return record

    def test_complete_diagnosis_passes(self):
        self.assertEqual(campaign.transfer_diagnosis_problems(
            self.contract, self.decision(self.diagnosis())), [])

    def test_missing_diagnosis_fails(self):
        problems = campaign.transfer_diagnosis_problems(
            self.contract, self.decision())
        self.assertTrue(any("required object is missing" in problem
                            for problem in problems))
        self.assertTrue(campaign.check_test_decision(
            self.contract, self.decision()))

    def test_empty_evidence_refs_fail(self):
        diagnosis = self.diagnosis()
        diagnosis["evidence_refs"] = []
        problems = campaign.transfer_diagnosis_problems(
            self.contract, self.decision(diagnosis))
        self.assertTrue(any("non-empty list" in problem for problem in problems))

    def test_missing_evidence_refs_fail(self):
        diagnosis = self.diagnosis()
        del diagnosis["evidence_refs"]
        problems = campaign.transfer_diagnosis_problems(
            self.contract, self.decision(diagnosis))
        self.assertTrue(any("non-empty list" in problem for problem in problems))

    def test_a_wiki_only_diagnosis_has_no_raw_benchmark(self):
        diagnosis = self.diagnosis()
        diagnosis["evidence_refs"] = [
            {"kind": "wiki_page", "ref": "technique-vectorized-loads"}]
        problems = campaign.transfer_diagnosis_problems(
            self.contract, self.decision(diagnosis))
        self.assertTrue(any("raw_benchmark" in problem for problem in problems))

    def test_an_unknown_evidence_kind_fails(self):
        diagnosis = self.diagnosis()
        diagnosis["evidence_refs"].append(
            {"kind": "invented_roofline", "ref": "x"})
        problems = campaign.transfer_diagnosis_problems(
            self.contract, self.decision(diagnosis))
        self.assertTrue(any("kind must be one of" in problem
                            for problem in problems))

    def test_a_delta_that_its_medians_do_not_produce_fails(self):
        diagnosis = self.diagnosis()
        diagnosis["workloads"][0]["delta_pct"] = 42.0
        problems = campaign.transfer_diagnosis_problems(
            self.contract, self.decision(diagnosis))
        self.assertTrue(any("delta_pct" in problem for problem in problems))

    def test_a_diagnosis_without_a_next_experiment_fails(self):
        diagnosis = self.diagnosis()
        del diagnosis["next_experiment"]
        problems = campaign.transfer_diagnosis_problems(
            self.contract, self.decision(diagnosis))
        self.assertTrue(any("next_experiment" in problem
                            for problem in problems))
        diagnosis = self.diagnosis()
        diagnosis["next_experiment"].pop("distinguishing_result")
        problems = campaign.transfer_diagnosis_problems(
            self.contract, self.decision(diagnosis))
        self.assertTrue(any("distinguishing_result" in problem
                            for problem in problems))

    def test_the_v23_test_decision_is_the_negative_case(self):
        path = (Path(__file__).resolve().parents[1] / "evidence"
                / "rsi-v23" / "test-decision.json")
        decision = json.loads(path.read_text(encoding="utf-8"))
        contract = {
            "campaign_id": decision["campaign_id"],
            "test_families": ["gpubenchmark-cross"],
            "workloads": [
                {"workload": name, "operator_family": "gpubenchmark-cross",
                 "role": "test"}
                for name in ("main", "large", "wide", "tall", "odd")
            ],
        }
        problems = campaign.transfer_diagnosis_problems(contract, decision)
        self.assertTrue(any("required object is missing" in problem
                            for problem in problems))


if __name__ == "__main__":
    unittest.main()
