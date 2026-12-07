"""Tests for the package/family candidate lineage gate."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from rsi import campaign  # noqa: E402
import kda  # noqa: E402
from rsi import kda_rsi as rsi_cli  # noqa: E402

HASH_A = "a" * 64
HASH_B = "b" * 64
HASH_C = "c" * 64
HASH_D = "d" * 64


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_package(root: Path, package_id: str, family: str,
                  workloads: list[str], role: str) -> dict:
    package = root / "packages" / package_id
    (package / "eval").mkdir(parents=True)
    task = package / "task.yaml"
    env = "$KDA $RUN_ID $DEVICE $TASK_PACKAGE $WORKSPACE_MANIFEST " \
          "$LEDGER $CAMPAIGN $CAMPAIGN_LEDGER"
    lines = ["kernel:", "  workloads:"]
    lines.extend(f"    - name: {name}" for name in workloads)
    lines.extend([
        "commands:",
        f"  build: \"true {env}\"",
        f"  validate: \"true {env}\"",
        f"  benchmark: \"true {env}\"",
        f"  duel: \"true {env}\"",
    ])
    task.write_text("\n".join(lines) + "\n", encoding="utf-8")
    evaluator = package / "eval" / "evaluator.py"
    evaluator.write_text("pass\n", encoding="utf-8")
    manifest = {
        "package_id": package_id,
        "task_yaml": "task.yaml",
        "task_yaml_sha256": sha(task),
        "evaluator_files": {"eval/evaluator.py": sha(evaluator)},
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


def lineage_entry(package_id: str, family: str, candidate_id: str,
                  lineage_id: str, incumbent_id: str, run_id: str,
                  source: str = HASH_A, binary: str = HASH_B) -> dict:
    return {
        "package_id": package_id,
        "operator_family": family,
        "candidate_id": candidate_id,
        "lineage_id": lineage_id,
        "incumbent_id": incumbent_id,
        "run_id": run_id,
        "source_sha256": source,
        "binary_sha256": binary,
    }


def transfer_diagnosis(family: str = "gamma") -> dict:
    """A complete predicate-valid diagnosis for the gamma test family."""
    rows = []
    for index, name in enumerate(("main", "g0")):
        baseline = 1.0 + index * 0.1
        candidate = baseline * 0.9
        rows.append({
            "name": name,
            "baseline_ms": baseline,
            "candidate_ms": candidate,
            "delta_pct": (baseline - candidate) / baseline * 100.0,
        })
    return {
        "family": family,
        "candidate": "candidate_001",
        "baseline": "pinned_baseline",
        "workloads": rows,
        "likely_cause": "the candidate mapping is not the observed bottleneck",
        "missing_technique": "a wider memory mapping is absent",
        "evidence_refs": [{"kind": "raw_benchmark",
                           "ref": "/tmp/run_001/benchmark.json"}],
        "next_experiment": {
            "candidate_cause": "instruction overhead",
            "change": "widen the per-thread mapping",
            "distinguishing_result": "a faster benchmark with equal output",
        },
    }


def layout(root: Path, lineage: list[dict] | None = None) -> dict:
    alpha = write_package(root, "pkg-alpha", "alpha", ["main", "g0", "g1"],
                          "measured")
    beta = write_package(root, "pkg-beta", "beta", ["main", "g0"],
                         "measured")
    gamma = write_package(root, "pkg-gamma", "gamma", ["main", "g0"], "test")
    packages = [alpha, beta, gamma]
    workloads = []
    for package, names in ((alpha, ["main", "g0", "g1"]),
                           (beta, ["main", "g0"]),
                           (gamma, ["main", "g0"])):
        for name in names:
            workloads.append({
                "name": f"{package['operator_family']}_{name}",
                "package_id": package["package_id"],
                "workload": name,
                "operator_family": package["operator_family"],
                "library": "lib",
                "chip": "C500",
                "sdk": "3.8.2.6",
                "dtype": "bf16",
                "shape": "s",
                "role": ("validation" if package["role"] == "measured"
                         else "test"),
            })
    if lineage is None:
        lineage = [
            lineage_entry("pkg-alpha", "alpha", "candidate_000",
                          "candidate_000", "pinned_baseline", "run_001",
                          HASH_A, HASH_B),
            lineage_entry("pkg-alpha", "alpha", "candidate_001",
                          "candidate_001", "candidate_000", "run_002",
                          HASH_C, HASH_D),
            lineage_entry("pkg-beta", "beta", "candidate_002",
                          "candidate_003", "candidate_001", "run_002",
                          HASH_A, HASH_C),
            lineage_entry("pkg-beta", "beta", "candidate_001",
                          "candidate_002", "pinned_baseline", "run_001",
                          HASH_B, HASH_D),
        ]
    duel_pairs = [
        {
            "package_id": "pkg-alpha",
            "operator_family": "alpha",
            "incumbent_run": "run_001",
            "incumbent_id": "candidate_000",
            "candidate_run": "run_002",
            "candidate_id": "candidate_001",
            "duel_run": "run_003",
            "duel_build_run": "run_002",
            "incumbent_lineage_id": "candidate_000",
            "candidate_lineage_id": "candidate_001",
        },
        {
            "package_id": "pkg-beta",
            "operator_family": "beta",
            "incumbent_run": "run_001",
            "incumbent_id": "candidate_001",
            "candidate_run": "run_002",
            "candidate_id": "candidate_002",
            "duel_run": "run_004",
            "duel_build_run": "run_002",
            "incumbent_lineage_id": "candidate_002",
            "candidate_lineage_id": "candidate_003",
        },
    ]
    manifest = {
        "campaign_id": "campaign-lineage-test",
        "kda_commit": "a" * 40,
        "wiki_commit": None,
        "evaluator_packages": packages,
        "workloads": workloads,
        "split_sha256": campaign.split_sha256(workloads),
        "duel_pairs": duel_pairs,
        "candidate_lineage": lineage,
        "budget": {
            "wall_min": 60,
            "gpu_minutes": 60,
            "tokens": "not_instrumented",
            "attempts": 20,
            "k_repeats": 3,
            "measured_arms": ["a", "b"],
            "paired_items": 30,
            "mde_pct": 3.0,
        },
        "policy": {
            "promotion": "package task.yaml",
            "aa_estimator": "arm-median-half-split",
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
    path = root / "campaign.yaml"
    path.write_text(yaml.safe_dump(manifest, sort_keys=False),
                    encoding="utf-8")
    return {"path": path, "manifest": manifest}


def write_campaign(root: Path, manifest: dict) -> Path:
    path = root / "campaign.yaml"
    path.write_text(yaml.safe_dump(manifest, sort_keys=False),
                    encoding="utf-8")
    return path


def selection(manifest: dict) -> dict:
    return {
        "campaign_id": manifest["campaign_id"],
        "phase": "selection",
        "selected": [
            {"package_id": "pkg-alpha", "candidate_id": "candidate_001",
             "lineage_id": "candidate_001", "run_id": "run_002"},
            {"package_id": "pkg-beta", "candidate_id": "candidate_002",
             "lineage_id": "candidate_003", "run_id": "run_002"},
        ],
    }


def duel_document(package_id: str, pair: dict) -> dict:
    return {
        "run_id": pair["duel_run"],
        "incumbent_id": pair["incumbent_id"],
        "candidate_id": pair["candidate_id"],
        "incumbent_run": pair["incumbent_run"],
        "candidate_run": pair["candidate_run"],
        "duel_build_run": pair["duel_build_run"],
        "task_package": {"package_id": package_id,
                         "task_yaml_sha256": "0" * 64},
        "arms": {
            "incumbent": {"source_sha256": HASH_B, "binary_sha256": HASH_D},
            "candidate": {"source_sha256": HASH_A, "binary_sha256": HASH_C},
        },
        "workloads": [],
    }


class LineageTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_valid_lineage_loads(self):
        data = layout(self.root)
        contract = campaign.load(data["path"])
        self.assertEqual(len(contract["candidate_lineage"]), 4)
        self.assertIsNotNone(contract["candidate_lineage_sha256"])
        self.assertEqual(contract["duel_pairs"][1]["candidate_lineage_id"],
                         "candidate_003")

    def test_package_family_mismatch_is_rejected(self):
        lineage = [
            lineage_entry("pkg-alpha", "alpha", "candidate_000",
                          "candidate_000", "pinned_baseline", "run_001"),
            lineage_entry("pkg-alpha", "beta", "candidate_001",
                          "candidate_001", "candidate_000", "run_002"),
            lineage_entry("pkg-beta", "beta", "candidate_001",
                          "candidate_001", "pinned_baseline", "run_001"),
        ]
        path = write_campaign(self.root, layout(self.root)["manifest"])
        manifest = yaml.safe_load(path.read_text())
        manifest["candidate_lineage"] = lineage
        write_campaign(self.root, manifest)
        with self.assertRaises(campaign.CampaignError) as raised:
            campaign.load(path)
        self.assertIn("family differs", str(raised.exception))

    def test_missing_incumbent_is_rejected(self):
        manifest = layout(self.root)["manifest"]
        manifest["candidate_lineage"][1]["incumbent_id"] = "candidate_999"
        path = write_campaign(self.root, manifest)
        with self.assertRaises(campaign.CampaignError) as raised:
            campaign.load(path)
        self.assertIn("incumbent", str(raised.exception))

    def test_duplicate_candidate_id_is_rejected(self):
        manifest = layout(self.root)["manifest"]
        duplicate = dict(manifest["candidate_lineage"][0])
        duplicate["lineage_id"] = "candidate_009"
        duplicate["run_id"] = "run_009"
        manifest["candidate_lineage"].append(duplicate)
        path = write_campaign(self.root, manifest)
        with self.assertRaises(campaign.CampaignError) as raised:
            campaign.load(path)
        self.assertIn("duplicate candidate_id", str(raised.exception))

    def test_duplicate_lineage_id_is_rejected(self):
        manifest = layout(self.root)["manifest"]
        record = manifest["candidate_lineage"][1]
        record["lineage_id"] = "candidate_000"
        path = write_campaign(self.root, manifest)
        with self.assertRaises(campaign.CampaignError) as raised:
            campaign.load(path)
        self.assertIn("duplicate lineage_id", str(raised.exception))

    def test_duel_run_mismatch_is_rejected(self):
        manifest = layout(self.root)["manifest"]
        manifest["duel_pairs"][1]["candidate_run"] = "run_009"
        path = write_campaign(self.root, manifest)
        with self.assertRaises(campaign.CampaignError) as raised:
            campaign.load(path)
        self.assertIn("candidate run", str(raised.exception))

    def test_duel_hash_mismatch_is_rejected(self):
        data = layout(self.root)
        contract = campaign.load(data["path"])
        pair = contract["duel_pairs"][1]
        document = duel_document("pkg-beta", pair)
        package = next(
            package for package in yaml.safe_load(
                data["path"].read_text())["evaluator_packages"]
            if package["package_id"] == "pkg-beta")
        document["task_package"]["task_yaml_sha256"] = (
            package["task_yaml_sha256"])
        self.assertEqual(campaign.check_duel_pair(
            contract, "pkg-beta", document), [])
        document["arms"]["candidate"]["source_sha256"] = HASH_B
        problems = campaign.check_duel_pair(contract, "pkg-beta", document)
        self.assertTrue(any("candidate_lineage hash" in problem
                            for problem in problems))

    def test_selection_mismatch_is_rejected(self):
        data = layout(self.root)
        contract = campaign.load(data["path"])
        record = selection(data["manifest"])
        self.assertEqual(campaign.check_selection_lineage(contract, record), [])
        record["selected"][1]["lineage_id"] = "candidate_002"
        problems = campaign.check_selection_lineage(contract, record)
        self.assertTrue(any("lineage_id" in problem for problem in problems))
        record = selection(data["manifest"])
        record["selected"][1]["run_id"] = "run_001"
        problems = campaign.check_selection_lineage(contract, record)
        self.assertTrue(any("run_id" in problem for problem in problems))

    def test_v17_style_package_and_family_ids(self):
        data = layout(self.root)
        contract = campaign.load(data["path"])
        record = selection(data["manifest"])
        beta = record["selected"][1]
        self.assertEqual(beta["candidate_id"], "candidate_002")
        self.assertEqual(beta["lineage_id"], "candidate_003")
        # Swapping the package id for the family id must fail.
        swapped = selection(data["manifest"])
        swapped["selected"][1]["candidate_id"] = "candidate_003"
        problems = campaign.check_selection_lineage(contract, swapped)
        self.assertTrue(any("not declared" in problem for problem in problems))
        # The test decision names the same measured ids and passes.
        decision = {
            "campaign_id": data["manifest"]["campaign_id"],
            "phase": "test",
            "selected": [dict(beta, note="test interpretation")],
            "transfer_diagnosis": transfer_diagnosis(),
        }
        self.assertEqual(campaign.check_test_decision(
            contract, decision, record), [])
        decision["selected"][0]["lineage_id"] = "candidate_002"
        problems = campaign.check_test_decision(contract, decision, record)
        self.assertTrue(any("lineage_id" in problem for problem in problems))

    def test_evidence_run_and_hash_mismatch(self):
        data = layout(self.root)
        contract = campaign.load(data["path"])
        manifests = {}
        for record in contract["candidate_lineage"]:
            path = self.root / f"{record['run_id']}-{record['candidate_id']}.json"
            path.write_text(json.dumps({
                "run_id": record["run_id"],
                "candidate_id": record["candidate_id"],
                "source_sha256": record["source_sha256"],
                "binary_sha256": record["binary_sha256"],
            }), encoding="utf-8")
            manifests[(record["package_id"], record["run_id"])] = path
        spec_path = self.root / "lineage-inputs.json"

        def write_spec():
            spec = {
                "campaign_id": contract["campaign_id"],
                "runs": [
                    {"package_id": package_id, "run_id": run_id,
                     "manifest": {"path": str(path), "sha256": sha(path)}}
                    for (package_id, run_id), path in manifests.items()
                ],
            }
            spec_path.write_text(json.dumps(spec), encoding="utf-8")
            return spec

        record = campaign.check_lineage_evidence(
            contract, write_spec(), spec_path)
        self.assertTrue(record["passed"], record["problems"])
        # A wrong binary hash in the formal manifest is rejected.
        key = ("pkg-beta", "run_002")
        payload = json.loads(manifests[key].read_text())
        payload["binary_sha256"] = HASH_A
        manifests[key].write_text(json.dumps(payload), encoding="utf-8")
        record = campaign.check_lineage_evidence(
            contract, write_spec(), spec_path)
        self.assertFalse(record["passed"])
        self.assertTrue(any("binary_sha256" in problem
                            for problem in record["problems"]))
        # A missing run is rejected too.
        payload["binary_sha256"] = HASH_C
        manifests[key].write_text(json.dumps(payload), encoding="utf-8")
        spec = write_spec()
        spec["runs"] = [run for run in spec["runs"]
                        if not (run["package_id"] == "pkg-beta"
                                and run["run_id"] == "run_002")]
        spec_path.write_text(json.dumps(spec), encoding="utf-8")
        record = campaign.check_lineage_evidence(contract, spec, spec_path)
        self.assertFalse(record["passed"])
        self.assertTrue(any("no build manifest" in problem
                            for problem in record["problems"]))

    def test_build_guard_binding(self):
        manifest = layout(self.root)["manifest"]
        manifest["policy"]["build_guard"] = {
            "required": True, "idle_rebuild": "required"}
        campaign_path = write_campaign(self.root, manifest)
        contract = campaign.load(campaign_path)
        self.assertEqual(contract["build_guard"],
                         {"required": True, "idle_rebuild": "required"})
        runs = []
        for record in contract["candidate_lineage"]:
            manifest_path = self.root / (
                f"guard-{record['run_id']}-{record['candidate_id']}.json")
            manifest_path.write_text(json.dumps({
                "run_id": record["run_id"],
                "candidate_id": record["candidate_id"],
                "source_sha256": record["source_sha256"],
                "binary_sha256": record["binary_sha256"],
            }), encoding="utf-8")
            guard_path = self.root / (
                f"guard-{record['run_id']}-{record['candidate_id']}-guard.json")
            guard_path.write_text(json.dumps({
                "schema": "kda-build-guard/1",
                "workspace": str(self.root),
                "command": ["bash", "build.sh"],
                "phases": {
                    "pre": {"phase": "pre", "clear": True, "passed": True,
                            "toolchain": [], "workspace_builds": []},
                    "post": {
                        "phase": "post", "passed": True,
                        "manifest": str(manifest_path),
                        "manifest_sha256": sha(manifest_path),
                        "source_sha256": record["source_sha256"],
                        "binary_sha256": record["binary_sha256"],
                        "problems": [],
                    },
                    "rebuild": {
                        "phase": "rebuild", "matched": True, "passed": True,
                        "rebuilt_source_sha256": record["source_sha256"],
                        "rebuilt_binary_sha256": record["binary_sha256"],
                        "problems": [],
                    },
                },
                "passed": True,
                "problems": [],
            }), encoding="utf-8")
            runs.append({
                "package_id": record["package_id"],
                "run_id": record["run_id"],
                "manifest": {"path": str(manifest_path),
                             "sha256": sha(manifest_path)},
                "build_guard": {"path": str(guard_path),
                                "sha256": sha(guard_path)},
            })
        spec_path = self.root / "lineage-guard-inputs.json"
        spec_path.write_text(json.dumps({
            "campaign_id": contract["campaign_id"], "runs": runs}),
            encoding="utf-8")
        record = campaign.check_lineage_evidence(contract, json.loads(
            spec_path.read_text()), spec_path)
        self.assertTrue(record["passed"], record["problems"])
        # A guard that did not pass is rejected.
        guard = json.loads(Path(runs[0]["build_guard"]["path"]).read_text())
        guard["passed"] = False
        Path(runs[0]["build_guard"]["path"]).write_text(
            json.dumps(guard), encoding="utf-8")
        runs[0]["build_guard"]["sha256"] = sha(
            Path(runs[0]["build_guard"]["path"]))
        spec_path.write_text(json.dumps({
            "campaign_id": contract["campaign_id"], "runs": runs}),
            encoding="utf-8")
        record = campaign.check_lineage_evidence(contract, json.loads(
            spec_path.read_text()), spec_path)
        self.assertFalse(record["passed"])
        self.assertTrue(any("did not pass" in problem
                            for problem in record["problems"]))
        # A missing guard is rejected when the policy requires it.
        guard["passed"] = True
        Path(runs[0]["build_guard"]["path"]).write_text(
            json.dumps(guard), encoding="utf-8")
        runs[0]["build_guard"]["sha256"] = sha(
            Path(runs[0]["build_guard"]["path"]))
        runs[1].pop("build_guard")
        spec_path.write_text(json.dumps({
            "campaign_id": contract["campaign_id"], "runs": runs}),
            encoding="utf-8")
        record = campaign.check_lineage_evidence(contract, json.loads(
            spec_path.read_text()), spec_path)
        self.assertFalse(record["passed"])
        self.assertTrue(any("no build guard record" in problem
                            for problem in record["problems"]))
        # A guard with a mismatched build manifest hash is rejected.
        guard = json.loads(Path(runs[0]["build_guard"]["path"]).read_text())
        guard["phases"]["post"]["manifest_sha256"] = "0" * 64
        Path(runs[0]["build_guard"]["path"]).write_text(
            json.dumps(guard), encoding="utf-8")
        runs[0]["build_guard"]["sha256"] = sha(
            Path(runs[0]["build_guard"]["path"]))
        spec_path.write_text(json.dumps({
            "campaign_id": contract["campaign_id"], "runs": runs}),
            encoding="utf-8")
        record = campaign.check_lineage_evidence(contract, json.loads(
            spec_path.read_text()), spec_path)
        self.assertFalse(record["passed"])
        self.assertTrue(any("manifest sha256" in problem
                            for problem in record["problems"]))

    def test_build_guard_policy_is_validated(self):
        manifest = layout(self.root)["manifest"]
        manifest["policy"]["build_guard"] = {
            "required": True, "idle_rebuild": "sometimes"}
        path = write_campaign(self.root, manifest)
        with self.assertRaises(campaign.CampaignError) as raised:
            campaign.load(path)
        self.assertIn("idle_rebuild", str(raised.exception))

    def test_freeze_binds_the_lineage_hash(self):
        data = layout(self.root)
        contract = campaign.load(data["path"])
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
            "preflight": {"path": "/missing", "sha256": "0" * 64,
                          "campaign_id": contract["campaign_id"],
                          "manifest_sha256": contract["manifest_sha256"],
                          "passed": True},
            "candidate_lineage_sha256": contract["candidate_lineage_sha256"],
        }
        problems = campaign.check_freeze(contract, freeze)
        self.assertFalse(any("candidate_lineage_sha256" in problem
                             for problem in problems))
        freeze["candidate_lineage_sha256"] = "0" * 64
        problems = campaign.check_freeze(contract, freeze)
        self.assertTrue(any("candidate_lineage_sha256" in problem
                            for problem in problems))

    def test_cli_exit_codes(self):
        data = layout(self.root)
        contract = campaign.load(data["path"])
        runs = []
        for record in contract["candidate_lineage"]:
            path = self.root / f"cli-{record['run_id']}-{record['candidate_id']}.json"
            path.write_text(json.dumps({
                "run_id": record["run_id"],
                "candidate_id": record["candidate_id"],
                "source_sha256": record["source_sha256"],
                "binary_sha256": record["binary_sha256"],
            }), encoding="utf-8")
            runs.append({"package_id": record["package_id"],
                         "run_id": record["run_id"],
                         "manifest": {"path": str(path)}})
        spec_path = self.root / "evidence.json"
        spec_path.write_text(json.dumps({
            "campaign_id": contract["campaign_id"], "runs": runs}),
            encoding="utf-8")
        args = argparse.Namespace(campaign=str(data["path"]),
                                  evidence=str(spec_path),
                                  workspace=None, output=None)
        self.assertEqual(rsi_cli.cmd_campaign_lineage(args), kda.EXIT_OK)
        manifest = json.loads(Path(runs[1]["manifest"]["path"]).read_text())
        manifest["binary_sha256"] = HASH_A
        Path(runs[1]["manifest"]["path"]).write_text(
            json.dumps(manifest), encoding="utf-8")
        self.assertEqual(rsi_cli.cmd_campaign_lineage(args), kda.EXIT_EVIDENCE)
        self.assertEqual(rsi_cli.cmd_campaign_lineage(argparse.Namespace(
            campaign=str(data["path"]), evidence=str(self.root / "missing.json"),
            workspace=None, output=None)), kda.EXIT_EVIDENCE)


if __name__ == "__main__":
    unittest.main()
